# -*- coding: utf-8 -*-
"""Pilotage de l'extracteur EPES intégré (téléchargement des données sur ZIP + périmètre)."""
import os
import shutil

from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.core import (
    QgsProcessingAlgRunnerTask, QgsProcessingContext, QgsProcessingFeedback, QgsProject, QgsTask,
)

from .extracteur.epes_data_extractor import AutoDataPrepAlgorithm, _sorted_sources
from .extracteur.sources import DEFAULT_CONFIG

GROUPES = [("Communs", "GROUP_COMMUNS", "LAYERS_COMMUNS"), ("Paysage", "GROUP_PAYSAGE", "LAYERS_PAYSAGE"),
           ("EIE", "GROUP_EIE", "LAYERS_EIE"), ("MNB", "GROUP_MNB", "LAYERS_MNB")]
DISTANCE_MIN_KM = 0.5   # minimum accepté par l'extracteur
TABLES = []             # tables PostgreSQL sans géométrie déclarées par le modèle (extraction.json)


def ajouter_tables(tables):
    for t in tables or []:
        if t.get("id") and not any(x["id"] == t["id"] for x in TABLES):
            TABLES.append(dict(t))


def ajouter_sources(supplementaires):
    """Ajoute à la configuration de l'extracteur (en mémoire) les sources propres au modèle.
    Le fichier sources.py n'est pas modifié. Sans effet si l'identifiant existe déjà."""
    ajoutees = []
    for e in supplementaires or []:
        g, src = e.get("groupe"), e.get("source", {})
        if g not in DEFAULT_CONFIG["groups"] or not src.get("id"):
            continue
        lst = DEFAULT_CONFIG["groups"][g]["sources"]
        if not any(s["id"] == src["id"] for s in lst):
            lst.append(dict(src))
            ajoutees.append(src.get("name", src["id"]))
    return ajoutees


# 0.6.13 : producteur affiché dans l'onglet Données (« Source – Nom ») ; la colonne « Source » du Listing données
# (onglet Plugin transcription) prime ; à défaut (sources ajoutées par un modèle, publication antérieure), déduit
# du début de la nomenclature, puis du serveur ou du schéma PostgreSQL.
SOURCE_PAR_PREFIXE = (
    ("adp_", "Atlas des patrimoines"), ("dt_", "DATAtourisme"), ("on3v_", "ON3V"), ("bdtopage_", "Sandre"),
    ("bdcarthage", "Sandre"), ("sncf_", "SNCF"), ("ffr_", "FFRandonnée"), ("georisques_", "Géorisques"),
    ("atlasante_", "Atlasanté"), ("enedis_", "Enedis"), ("grdf_", "GRDF"), ("ign_prescription_", "Géoportail de l'urbanisme"),
    ("ign_zonages_urbanisme", "Géoportail de l'urbanisme"), ("inra_", "INRAE"), ("fh_", "lafibre.info"), ("onf_", "ONF"), ("rte_", "RTE"),
    ("brgm_", "BRGM"), ("sage_", "Sandre"), ("inpn_", "INPN"), ("insee_", "INSEE"), ("ign_", "IGN"), ("bdtopo_", "IGN"),
    ("bdforet_", "IGN"), ("itineraires_randonnees", "IGN"), ("zones_necessitant_avis_gestionnaire", "IGN"),
)
SOURCE_PAR_SERVEUR = (("geopf.fr", "IGN"), ("georisques.gouv.fr", "Géorisques"), ("sandre.eaufrance.fr", "Sandre"),
                      ("patrimoines.culture.fr", "Atlas des patrimoines"), ("geo-ide", "Géo-IDE"))


def source_affichee(s):
    """Producteur de la donnée pour l'affichage (« IGN », « Géorisques »…), jamais vide."""
    v = s.get("source")
    if isinstance(v, str) and v.strip():
        return v.strip()
    n = (s.get("nomenclature") or "").lower()
    for p, lib in SOURCE_PAR_PREFIXE:
        if n.startswith(p):
            return lib
    conn = s.get("conn") or {}
    url = str(conn.get("base_url") or conn.get("url") or conn.get("wms_url") or "")
    for m, lib in SOURCE_PAR_SERVEUR:
        if m in url:
            return lib
    if conn.get("schema"):
        return str(conn["schema"]).upper()
    return "Autre"


def sources_disponibles():
    """Sources de l'extracteur, dans l'ordre (et avec l'indice) attendu par ses paramètres."""
    res = []
    for g, _, _ in GROUPES:
        if g not in DEFAULT_CONFIG["groups"]:
            continue
        for i, s in enumerate(_sorted_sources(g)):
            res.append({"groupe": g, "index": i, "nom": s.get("name", s["id"]),
                        "nomenclature": s.get("nomenclature", s["id"]), "type": s.get("type", ""),
                        "dossier": s.get("target", {}).get("folder", ""),
                        "source": source_affichee(dict(s, nomenclature=s.get("nomenclature", s["id"])))})
    for t in TABLES:
        res.append({"groupe": "Tables", "index": None, "nom": t.get("name", t["id"]),
                    "nomenclature": t["nomenclature"], "type": "table_postgres",
                    "dossier": t["dossier"], "def": t, "source": source_affichee(t)})
    return res


def identifiants_manquants():
    """Mêmes contrôles que le plugin PluginsInddigoDG au démarrage (variables globales QGIS)."""
    from .extracteur.connectors import check_required_credentials
    try:
        return check_required_credentials()
    except Exception as e:
        return ["Vérification des identifiants impossible : %s" % e]


def plafonds_tampon(dossier_modeles):
    """{nomenclature: périmètre maximal (km)} pour les données utilisées UNIQUEMENT par des modèles à périmètre
    plafonné (extraction.json › tampon_max_km, ex. EIE : 1 km, cartes à 500 m + marge). Une donnée aussi utilisée
    par un modèle sans plafond (ex. routes, communes, bâti du Paysage) garde le périmètre saisi dans l'outil."""
    import json
    usage = {}
    for d in sorted(os.listdir(dossier_modeles)) if os.path.isdir(dossier_modeles) else []:
        ch = os.path.join(dossier_modeles, d)
        if not os.path.exists(os.path.join(ch, "couches.json")):
            continue

        def lire(n, defaut):
            p = os.path.join(ch, n)
            return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else defaut
        plafond = lire("extraction.json", {}).get("tampon_max_km")
        for n in nomenclatures_du_modele(lire("couches.json", []), lire("derivations.json", {}).get("derivations", [])):
            usage.setdefault(n, []).append(plafond)
    return {n: max(p) for n, p in usage.items() if p and all(x is not None for x in p)}


def nomenclatures_du_modele(couches, derivations=None):
    """Sources de l'extracteur dont le modèle a besoin (directement ou via une couche dérivée)."""
    res = {c["origine"].split(":", 1)[1] for c in couches if c["origine"].startswith("extracteur:")}
    res |= {d["nomenclature_extracteur"] for d in (derivations or []) if d.get("nomenclature_extracteur")}
    return res


def champs_a_garder(conn):
    """Champs à garder au téléchargement (Listing données › colonne « champs », plugin 0.6.8) : liste de noms, vide =
    tous les champs. La géométrie et l'identifiant interne (fid) sont toujours gardés."""
    v = (conn or {}).get("champs") or []
    if isinstance(v, str):
        v = [x.strip() for x in v.split("|")]
    return [x for x in v if x]


def garder_champs(chemin, couche, garder):
    """Ne garde que les champs « garder » dans la couche d'un GeoPackage téléchargé (couche recopiée dans le même
    fichier, puis fichier compacté). Retour (retirés, absents) ; ne fait rien s'il n'y a rien à retirer.
    Exemple mesuré : BD TOPO tronçons de route, 86 → 5 champs, 45 → 6,7 Mo, 0,6 s."""
    import tempfile
    from osgeo import gdal, ogr
    gdal.UseExceptions()
    ogr.UseExceptions()
    ds = ogr.Open(chemin)
    lyr = ds.GetLayerByName(couche) if couche else None
    if lyr is None:
        if ds.GetLayerCount() != 1:
            return [], []
        lyr = ds.GetLayer(0)
    nom = lyr.GetName()
    d = lyr.GetLayerDefn()
    noms = [d.GetFieldDefn(i).GetName() for i in range(d.GetFieldCount())]
    ds = None
    bas = {n.lower(): n for n in noms}
    gardes = [bas[x.lower()] for x in garder if x.lower() in bas]
    absents = [x for x in garder if x.lower() not in bas]
    retires = [n for n in noms if n not in gardes]
    if not retires:
        return [], absents
    tmp = os.path.join(tempfile.mkdtemp(prefix="epes_champs_"), "c.gpkg")
    gdal.VectorTranslate(tmp, chemin, layers=[nom], selectFields=gardes)
    gdal.VectorTranslate(chemin, tmp, accessMode="overwrite", layerName=nom)
    shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    try:
        ds = ogr.Open(chemin, 1)
        ds.ExecuteSQL("VACUUM")
    except Exception:
        pass                       # fichier ouvert ailleurs : compactage au prochain passage, sans conséquence
    finally:
        ds = None
    return retires, absents


def fichier_cible(racine, s):
    ext = ".tif" if s["type"].startswith("raster") else ".gpkg"
    return os.path.join(racine, s["dossier"], s["nomenclature"] + ext)


def etat_dernier_lancement(racine):
    """Lit les journaux de l'extracteur : {nom de source: 'ok' | 'echec' | 'ignore'} (dernier état connu)."""
    etat = {}
    for dossier in ("4-DATA VECTEUR", "3-DATA RASTER", "2-DATA TABLEUR"):
        chemin = os.path.join(racine, dossier, "EpesDataExtractorLogs.log")
        if not os.path.exists(chemin):
            continue
        try:
            with open(chemin, encoding="utf-8") as f:
                blocs = f.read().split("=== EpesDataExtractor")
        except Exception:
            continue
        for ligne in "\n".join(blocs[1:]).splitlines():   # tous les lancements : le plus récent l'emporte
            ligne = ligne.strip()
            if ligne.startswith("✓ "):
                etat[ligne[2:].split(" : ")[0].strip()] = "ok"
            elif ligne.startswith("✗ "):
                etat[ligne[2:].split(" — ")[0].strip()] = "echec"
            elif ligne.startswith("— ") and ligne.endswith("(ignoré)"):
                etat[ligne[2:-len("(ignoré)")].strip()] = "ignore"
    return etat


def fichier_douteux(chemin):
    """Fichier présent mais illisible ou sans aucune entité (téléchargement probablement raté)."""
    from qgis.core import QgsRasterLayer, QgsVectorLayer
    if chemin.lower().endswith(".tif"):
        return not QgsRasterLayer(chemin, "t", "gdal").isValid()
    lyr = QgsVectorLayer(chemin, "t", "ogr")
    return (not lyr.isValid()) or lyr.featureCount() == 0


def mettre_de_cote(chemin):
    """Renomme un fichier douteux (jamais supprimé ni écrasé) pour permettre un nouveau téléchargement."""
    import datetime
    dest = "%s.ancien_%s" % (chemin, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.rename(chemin, dest)
    return dest


def parametres(zip_source, km, racine, selection, forcer=()):
    # garde-fou : une donnée déjà présente n'est jamais confiée à l'extracteur (il écraserait le fichier),
    # sauf demande explicite (mode test) : l'extracteur remplace alors la couche À L'INTÉRIEUR du GeoPackage
    selection = [s for s in selection
                 if s["nomenclature"] in forcer or not os.path.exists(fichier_cible(racine, s))]
    p = {"INPUT_POLYGON": zip_source, "BUFFER_DISTANCE": km, "OUTPUT_FOLDER": racine,
         "VERBOSE_LOGS": True, "WRITE_LOGS": True}   # détail complet : on voit pourquoi une source est « ignorée »
    for g, pg, pl in GROUPES:
        idx = sorted(s["index"] for s in selection if s["groupe"] == g)
        p[pg] = bool(idx)
        p[pl] = idx
    return p


class Relais(QObject):
    """Transmet les messages du fil de l'extraction vers l'interface."""
    message = pyqtSignal(str)


class RetourExtraction(QgsProcessingFeedback):
    def __init__(self, relais):
        super().__init__()
        self.relais = relais

    def pushInfo(self, m):  # noqa: N802
        self.relais.message.emit(m)

    def pushWarning(self, m):  # noqa: N802
        self.relais.message.emit("ATTENTION : " + m)

    def reportError(self, m, fatalError=False):  # noqa: N802
        self.relais.message.emit("ERREUR : " + m)

    def pushCommandInfo(self, m):  # noqa: N802
        pass

    def pushDebugInfo(self, m):  # noqa: N802
        pass

    def pushConsoleInfo(self, m):  # noqa: N802
        pass


class Extraction:
    """Lance l'extracteur en tâche de fond ; `fin(ok)` est appelé à la fin (fil principal)."""

    def __init__(self, params, journal, fin):
        self.relais = Relais()
        self.relais.message.connect(journal)
        self.feedback = RetourExtraction(self.relais)
        self.context = QgsProcessingContext()
        self.context.setProject(QgsProject.instance())
        self.alg = AutoDataPrepAlgorithm().create({})
        self.tache = QgsProcessingAlgRunnerTask(self.alg, params, self.context, self.feedback)
        self.tache.executed.connect(lambda ok, res: fin(ok))

    def lancer(self):
        from qgis.core import QgsApplication
        # le cache de l'Atlas des patrimoines est global au module : un échec ne doit pas être réutilisé
        from .extracteur import connectors
        connectors._adp_rss_cache.clear()
        QgsApplication.taskManager().addTask(self.tache)

    def annuler(self):
        self.feedback.cancel()


# ---------------------------------------------------------------- robustesse
DELAI_RESEAU_MS = 300000   # 5 min par requête pendant l'extraction (WFS Géoplateforme lents)


def est_wfs_geoplateforme(s):
    src = source_config(s)
    return src.get("type") == "wfs" and "data.geopf.fr" in src.get("conn", {}).get("base_url", "")


def est_wfs_decoupe(s):
    """WFS sans pagination, à télécharger par découpage de l'emprise (wfs_pages, conn « decoupage » : Géorisques)."""
    src = source_config(s)
    return src.get("type") == "wfs" and bool(src.get("conn", {}).get("decoupage"))


def source_config(s):
    """Définition complète (sources.py ou supplémentaire) d'une entrée de la liste."""
    for g, d in DEFAULT_CONFIG["groups"].items():
        if g == s.get("groupe"):
            for x in d["sources"]:
                if x.get("nomenclature", x["id"]) == s["nomenclature"]:
                    return x
    return {}


def lots(sources):
    """Les WFS de la Géoplateforme (BD TOPO…) passent un par un : en parallèle, le service coupe
    des pages et les couches arrivent tronquées. Le reste part en un seul lot."""
    seuls = [s for s in sources if est_wfs_geoplateforme(s)]
    autres = [s for s in sources if not est_wfs_geoplateforme(s)]
    return ([autres] if autres else []) + [[s] for s in seuls]


def emprise_extraction(zip_couche_source, zip_prov, km):
    """Même emprise que l'extracteur : rectangle englobant le tampon de la ZIP (L93)."""
    from qgis.core import QgsGeometry, QgsVectorLayer
    from .extracteur.epes_data_extractor import make_buffer_lambert
    z = QgsVectorLayer(zip_couche_source, "zip", zip_prov)
    geoms = [f.geometry() for f in z.getFeatures() if f.hasGeometry()]
    if not geoms:
        return None
    return make_buffer_lambert(QgsGeometry.unaryUnion(geoms), z.crs(), km * 1000.0).boundingBox()


def resoudre_noms_wfs(sources, journal=print):
    """Sources WFS déclarées avec un nom de couche sans espace de noms (« *:nom_couche ») : le nom complet
    (ex. « prefixe:nom_couche ») est lu dans le GetCapabilities du service, une fois, puis mémorisé dans les
    réglages QGIS. Retourne la liste des sources non résolues (à retirer du téléchargement)."""
    import re
    from qgis.core import QgsBlockingNetworkRequest, QgsSettings
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest
    caps, echecs = {}, []
    for s in sources:
        conn = source_config(s).get("conn", {})
        tn = conn.get("typename", "")
        if not tn.startswith("*:"):
            continue
        nom, base = tn[2:], conn["base_url"].split("?")[0]
        cle = "epes/wfs_noms/%s/%s" % (base, nom)
        connu = QgsSettings().value(cle, "")
        if not connu:
            if base not in caps:
                journal("Recherche du nom complet de la couche WFS %s (GetCapabilities %s)…" % (nom, base))
                req = QgsBlockingNetworkRequest()
                url = base + "?SERVICE=WFS&REQUEST=GetCapabilities&VERSION=2.0.0"
                if req.get(QNetworkRequest(QUrl(url))) != QgsBlockingNetworkRequest.NoError:
                    caps[base] = None
                    journal("   GetCapabilities en échec : %s" % req.errorMessage())
                else:
                    caps[base] = bytes(req.reply().content()).decode("utf-8", "replace")
            txt = caps.get(base) or ""
            noms = re.findall(r"<(?:\w+:)?Name>\s*([^<\s]*:%s)\s*</(?:\w+:)?Name>" % re.escape(nom), txt)
            if len(set(noms)) == 1:
                connu = noms[0]
                QgsSettings().setValue(cle, connu)
            else:
                echecs.append(s)
                journal("   %s : %s" % (nom, "plusieurs couches trouvées : %s" % sorted(set(noms)) if noms
                                     else "couche introuvable dans le service"))
                continue
        conn["typename"] = connu
        journal("   %s → %s" % (nom, connu))
    return echecs


def nombre_attendu_wfs(s, bbox_2154):
    """Nombre d'entités annoncé par le serveur (RESULTTYPE=hits) sur l'emprise de l'extracteur."""
    from qgis.core import (QgsBlockingNetworkRequest, QgsCoordinateReferenceSystem,
                           QgsCoordinateTransform)
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest
    import re
    import urllib.parse
    conn = source_config(s).get("conn", {})
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"),
                                QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
    bb = tr.transformBoundingBox(bbox_2154)
    url = ("%s?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=%s&RESULTTYPE=hits"
           "&BBOX=%.7f,%.7f,%.7f,%.7f,urn:ogc:def:crs:EPSG::4326"
           % (conn["base_url"].split("?")[0], urllib.parse.quote(conn["typename"]),
              bb.yMinimum(), bb.xMinimum(), bb.yMaximum(), bb.xMaximum()))
    req = QgsBlockingNetworkRequest()
    if req.get(QNetworkRequest(QUrl(url))) != QgsBlockingNetworkRequest.NoError:
        raise IOError(req.errorMessage())
    txt = bytes(req.reply().content()).decode("utf-8", "replace")
    m = re.search(r'numberMatched="(\d+)"', txt)
    if not m:
        raise ValueError("réponse sans numberMatched")
    return int(m.group(1))


def compter(chemin):
    from qgis.core import QgsVectorLayer
    lyr = QgsVectorLayer(chemin, "c", "ogr")
    return lyr.featureCount() if lyr.isValid() else -1


def journaliser_controle(racine, lignes):
    import datetime
    chemin = os.path.join(racine, "4-DATA VECTEUR", "EpesDataExtractorLogs.log")
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "a", encoding="utf-8") as f:
        f.write("=== EpesDataExtractor — %s ===\nContrôle d'exhaustivité (plugin EPES) :\n%s\n\n"
                % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "\n".join(lignes)))


def supprimer(chemin, essais=5):
    """Mode test (rasters) : supprime un fichier et ses annexes. Retourne False s'il reste verrouillé
    (fichier encore ouvert par QGIS ou en cours de synchronisation OneDrive)."""
    import time
    from qgis.core import QgsApplication
    for i in range(essais):
        try:
            for f in (chemin, chemin + "-wal", chemin + "-shm", chemin + ".aux.xml"):
                if os.path.exists(f):
                    os.remove(f)
            return True
        except PermissionError:
            QgsApplication.processEvents()
            time.sleep(1)
    return False


def regler_delai_reseau():
    """Allonge le délai réseau de QGIS pendant l'extraction ; retourne l'ancienne valeur."""
    from qgis.core import QgsNetworkAccessManager
    ancien = QgsNetworkAccessManager.timeout()
    if ancien < DELAI_RESEAU_MS:
        QgsNetworkAccessManager.setTimeout(DELAI_RESEAU_MS)
    return ancien


def retablir_delai_reseau(ancien):
    from qgis.core import QgsNetworkAccessManager
    QgsNetworkAccessManager.setTimeout(ancien)


# ---------------------------------------------------------------- MNT IGN par tuiles (secours)
NODATA_MNT = -99999.0


def est_mnt_ign(s):
    return source_config(s).get("type") == "raster_ign"


def tuiles_mnt(bbox_2154, resolution=5.0, max_px=2000):
    """Découpage de l'emprise (L93) en tuiles WMS EPSG:4326 alignées sur la même grille de pixels que la
    requête en une pièce de l'extracteur. Retourne (largeur, hauteur, [(lat0, lon0, lat1, lon1, px_w, px_h, i, j)])."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform
    w = max(1, int(round(bbox_2154.width() / resolution)))
    h = max(1, int(round(bbox_2154.height() / resolution)))
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"), QgsCoordinateReferenceSystem("EPSG:4326"),
                                QgsProject.instance())
    bb = tr.transformBoundingBox(bbox_2154)
    dlon, dlat = bb.width() / w, bb.height() / h
    res = []
    for j, y0 in enumerate(range(0, h, max_px)):          # j : rangée depuis le nord
        for i, x0 in enumerate(range(0, w, max_px)):
            pw, ph = min(max_px, w - x0), min(max_px, h - y0)
            lon0 = bb.xMinimum() + x0 * dlon
            lat1 = bb.yMaximum() - y0 * dlat
            res.append((lat1 - ph * dlat, lon0, lat1, lon0 + pw * dlon, pw, ph, i, j))
    return w, h, res


class TelechargementMnt(QgsTask):
    """MNT RGE ALTI par tuiles de 2 000 px au plus, 3 essais par tuile, assemblage GDAL avec la valeur
    « pas de donnée » déclarée (-99999). Utilisé quand le téléchargement en une pièce de l'extracteur échoue
    (HTTP 504 du service IGN sur les grandes emprises)."""

    def __init__(self, s, bbox_2154, cible, relais):
        super().__init__("EPES – MNT par tuiles", QgsTask.CanCancel)
        self.conn = source_config(s).get("conn", {})
        self.bbox, self.cible, self.relais = bbox_2154, cible, relais
        self.erreur = None

    def _msg(self, m):
        self.relais.message.emit(m)

    def run(self):
        import tempfile
        import time
        from osgeo import gdal
        from qgis.core import QgsBlockingNetworkRequest
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtNetwork import QNetworkRequest
        try:
            url0 = self.conn.get("wms_url", "https://data.geopf.fr/wms-r")
            couche = self.conn.get("layer", "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES")
            w, h, tuiles = tuiles_mnt(self.bbox, float(self.conn.get("resolution", 5)))
            self._msg("MNT : nouvel essai par tuiles (%d tuiles, %d × %d px)…" % (len(tuiles), w, h))
            dossier = tempfile.mkdtemp(prefix="epes_mnt_")
            chemins = []
            for k, (la0, lo0, la1, lo1, pw, ph, i, j) in enumerate(tuiles, 1):
                url = ("%s?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=%s&STYLES=&FORMAT=image/geotiff"
                       "&CRS=EPSG:4326&BBOX=%.10f,%.10f,%.10f,%.10f&WIDTH=%d&HEIGHT=%d&EXCEPTIONS=text/xml"
                       % (url0, couche, la0, lo0, la1, lo1, pw, ph))
                for essai in range(1, 4):
                    if self.isCanceled():
                        return False
                    req = QgsBlockingNetworkRequest()
                    err = req.get(QNetworkRequest(QUrl(url)), forceRefresh=True)
                    data = bytes(req.reply().content()) if err == QgsBlockingNetworkRequest.NoError else b""
                    if data[:2] in (b"II", b"MM"):
                        break
                    corps = data.decode("utf-8", "replace") if data else bytes(req.reply().content()).decode("utf-8", "replace")
                    secours = self.conn.get("layer_secours")
                    if k == 1 and secours and secours != couche and "LayerNotDefined" in corps:
                        self._msg("   couche %s inconnue du service : couche de secours %s, même résolution" % (couche, secours))
                        url = url.replace("LAYERS=%s&" % couche, "LAYERS=%s&" % secours)
                        couche = secours
                        continue
                    self._msg("   tuile %d/%d, essai %d en échec : %s" % (k, len(tuiles), essai,
                              req.errorMessage() or data[:120].decode("utf-8", "replace")))
                    time.sleep(10 * essai)
                else:
                    raise IOError("tuile %d/%d impossible à télécharger après 3 essais" % (k, len(tuiles)))
                p = os.path.join(dossier, "t_%d_%d.tif" % (j, i))
                with open(p, "wb") as f:
                    f.write(data)
                chemins.append(p)
                self._msg("   tuile %d/%d reçue" % (k, len(tuiles)))
                self.setProgress(100.0 * k / len(tuiles))
            vrt = gdal.BuildVRT(os.path.join(dossier, "mnt.vrt"), chemins, srcNodata=NODATA_MNT, VRTNodata=NODATA_MNT)
            vrt = None
            os.makedirs(os.path.dirname(self.cible), exist_ok=True)
            tmp = self.cible + ".part"
            ds = gdal.Translate(tmp, os.path.join(dossier, "mnt.vrt"), format="GTiff", noData=NODATA_MNT, outputSRS="EPSG:4326",
                                creationOptions=["COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER"])
            if ds is None:
                raise IOError("assemblage GDAL impossible")
            ds = None
            os.replace(tmp, self.cible)
            return True
        except Exception as e:
            self.erreur = str(e)
            return False
