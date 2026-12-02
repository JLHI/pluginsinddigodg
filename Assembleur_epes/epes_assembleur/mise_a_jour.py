# -*- coding: utf-8 -*-
"""Mises à jour du projet de mission ouvert :
  - « Recalculer avec les aires d'étude » (mettre_a_jour_calculs) : relief, points haut et bas, villes-carrefours
    et temps d'accès, étiquettes de routes, statistiques par aire (tableaux 2-3-06 et 2-3-07), étiquettes
    limitées aux aires (etiquettes.py) ; chaque partie dont la couche manque est signalée et sautée ;
  - « Actualiser le tableau des labels des communes » (2-3-05) ;
  - mettre_a_jour_statistiques : statistiques seules (conservée pour compatibilité, plus de bouton dédié).

Ne réécrit aucun fichier : les résultats sont écrits dans un NOUVEAU fichier daté et la
couche y est rebranchée (identifiant et style conservés, donc mises en page et jointures intactes) ;
l'ancien fichier reste dans le dossier.
"""
import datetime
import json
import os

from qgis.core import (
    QgsExpressionContextUtils, QgsGeometry, QgsLayoutItemAttributeTable, QgsPrintLayout, QgsProject,
    QgsReadWriteContext, QgsVectorLayer,
)
from qgis.PyQt.QtXml import QDomDocument

from . import calculs as ca
from . import modeles_source as ms


def _couches_par_cle(p, dc):
    """Couches du projet par clé du modèle. Projets générés : propriété epes_cle. Modèle de conception ou
    projet sans cette propriété : repli sur le nom de couche déclaré dans couches.json (s'il est unique)."""
    couches = {l.customProperty("epes_cle"): l for l in p.mapLayers().values() if l.customProperty("epes_cle")}
    try:
        with open(os.path.join(dc, "couches.json"), encoding="utf-8") as f:
            decl = json.load(f)
    except OSError:
        return couches
    par_nom = {}
    for l in p.mapLayers().values():
        par_nom.setdefault(l.name(), []).append(l)
    for c in decl:
        if c["cle"] not in couches and len(par_nom.get(c["nom"], [])) == 1:
            couches[c["cle"]] = par_nom[c["nom"]][0]
    return couches


def _points_haut_bas(p, cfg, racine, couches, vmin, vmax, pmin, pmax):
    msgs = []
    c = cfg.get("points_haut_bas")
    phb = couches.get(c["cle"]) if c else None
    if c and phb is not None:
        base = os.path.splitext(os.path.normpath(os.path.join(racine, c["vers"])))[0]
        nouveau = "%s_%s.gpkg" % (base, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        ca.ecrire_points_haut_bas(nouveau, vmin, vmax, pmin, pmax, p)
        phb.setDataSource(nouveau, phb.name(), "ogr")
        ca.etiqueter_points_haut_bas(phb)
        msgs.append("Points haut (%d m) et bas (%d m) : nouveau fichier %s (l'ancien est conservé)"
                    % (round(vmax), round(vmin), os.path.basename(nouveau)))
    elif c:
        msgs.append("Couche « points haut et bas » absente du projet : « Compléter le projet » pour l'ajouter.")
    return msgs


def mettre_a_jour_calculs(projet=None):
    """Recalcule tout ce qui dépend des aires d'étude ; une partie impossible (couche absente) est signalée
    et n'empêche pas les autres."""
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return False, [c]
    dc, cfg, conf, racine, couches = c
    sc = QgsExpressionContextUtils.projectScope(p)
    msgs = []
    zipl = couches.get("zip")
    zip_geom = QgsGeometry.unaryUnion([f.geometry() for f in zipl.getFeatures()]) if zipl else None
    try:
        tampon = float(str(sc.variable("epes_tampon_km") or "20").replace(",", "."))
    except ValueError:
        tampon = 20.0
    e = cfg.get("emprise", {})
    geom, lib, prov = ca.emprise_etude(p, couches.get(e.get("cle_aires")), zip_geom,
                                       zipl.crs() if zipl else None, tampon, e.get("champ", "ae"), e.get("valeur", "AEPE"))
    if geom is None:
        return False, ["Emprise d'étude introuvable (ni AEPE ni ZIP)."]
    msgs.append("Emprise des calculs : %s" % lib)
    if prov:
        msgs.append("ATTENTION : l'AEPE n'est pas dessinée, l'emprise reste provisoire.")

    rel = couches.get(cfg.get("relief", {}).get("cle"))
    if rel is None:
        if cfg.get("relief"):
            msgs.append("Relief (MNT) absent du projet : relief et points haut / bas non recalculés "
                        "(téléchargez la donnée puis « Compléter le projet »).")
    else:
        from qgis.core import QgsRasterLayer
        for l in p.mapLayers().values():
            if isinstance(l, QgsRasterLayer) and l.source() == rel.source():
                ca.masquer_nodata_couche(l)
        vmin, vmax, pmin, pmax = ca.extremes_raster(
            rel.source(), ca.sur_terre(geom, couches.get(cfg.get("relief", {}).get("masque_terre")), p))
        if ca.appliquer_bornes_relief(rel, vmin, vmax):
            msgs.append("Relief recalé : %d à %d m" % (round(vmin), round(vmax)))
        msgs += _points_haut_bas(p, cfg, racine, couches, vmin, vmax, pmin, pmax)

    # villes-carrefours et temps d'accès à la ZIP, étiquettes de routes (dépendent de l'emprise d'étude)
    rcfg = cfg.get("reseau", {})
    nd = couches.get(rcfg.get("noeuds", {}).get("cle"))
    routes = couches.get(rcfg.get("routes"))
    if rcfg and nd is not None and routes is not None and zip_geom is not None:
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform
        from . import reseau as rs
        z = QgsGeometry(zip_geom)
        z.transform(QgsCoordinateTransform(zipl.crs(), QgsCoordinateReferenceSystem("EPSG:2154"), p))
        base = os.path.splitext(os.path.normpath(os.path.join(racine, rcfg["noeuds"]["vers"])))[0]
        nouveau = "%s_%s.gpkg" % (base, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        n = rcfg["noeuds"]
        ce = rcfg.get("etiquettes")
        etl = couches.get(ce["cle"]) if ce else None
        nouveau_e = None
        if etl is not None:
            base_e = os.path.splitext(os.path.normpath(os.path.join(racine, ce["vers"])))[0]
            nouveau_e = "%s_%s.gpkg" % (base_e, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            eti, villes, troncons = rs.calcul_complet(routes, couches.get(n.get("chefs_lieux")),
                                                      couches.get(n.get("communes")), geom, z, racine, rcfg, p,
                                                      msgs.append, nouveau, nouveau_e)
        except Exception as ex:          # n'empêche pas les statistiques
            msgs.append("Analyse du réseau routier en échec (villes-carrefours, étiquettes de routes) : %s" % ex)
            rcfg = None
    if rcfg and nd is not None and routes is not None and zip_geom is not None:
        nd.setDataSource(nouveau, nd.name(), "ogr")
        QgsExpressionContextUtils.setProjectVariable(p, "epes_routes_eti", "|" + "|".join(eti) + "|")
        msgs.append("Villes-carrefours et temps d'accès : nouveau fichier %s (l'ancien est conservé)" % os.path.basename(nouveau))
        if etl is not None:
            etl.setDataSource(nouveau_e, etl.name(), "ogr")
            msgs.append("Étiquettes de routes : nouveau fichier %s (l'ancien, et les « afficher » modifiés à la main, "
                        "sont conservés dans l'ancien fichier)" % os.path.basename(nouveau_e))
        elif ce:
            msgs.append("Couche « Étiquettes de routes » absente (projet créé avant la 0.5.5) : les étiquettes restent "
                        "portées par les routes (champ ETI), mises à jour.")
    elif rcfg and nd is None:
        msgs.append("Couche des villes (nœuds routiers) absente du projet : « Compléter le projet » pour l'ajouter.")
    elif rcfg and (routes is None or zip_geom is None):
        msgs.append("Routes ou ZIP absentes du projet : villes-carrefours et étiquettes de routes non recalculées.")

    # statistiques par aire d'étude (ZVI, monuments historiques, sites) : nouveau fichier daté
    if cfg.get("stats_aires"):
        msgs += _statistiques(p, dc, cfg, racine, couches)[1]
        msgs.append("Tableaux des mises en page rafraîchis : %d." % _rafraichir_mises_en_page(p))
    else:
        _rafraichir_mises_en_page(p)

    QgsExpressionContextUtils.setProjectVariable(p, "epes_emprise_calculs", lib)
    QgsExpressionContextUtils.setProjectVariable(p, "epes_emprise_provisoire", "1" if prov else "0")
    msgs.append(_limiter_etiquettes(p, cfg, couches))
    p.setDirty(True)
    msgs.append("Pensez à enregistrer le projet. Les emprises des cartes suivent l'AEPE automatiquement.")
    return True, msgs


# ====================================================================== fonctions partagées
def _contexte(p):
    """(dossier du modèle, calculs.json, projet.json, racine de la mission, couches par clé) ou message d'erreur."""
    sc = QgsExpressionContextUtils.projectScope(p)
    modele = sc.variable("epes_modele")
    if not modele:
        return "Ce projet n'a pas été créé par le plugin EPES (variable @epes_modele absente)."
    dc = os.path.join(ms.dossier_modeles(), str(modele))
    if not os.path.exists(os.path.join(dc, "calculs.json")):
        return "Pas de calculs déclarés pour le modèle %s." % modele
    if not p.fileName():
        return "Enregistrez d'abord le projet."
    with open(os.path.join(dc, "calculs.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(dc, "projet.json"), encoding="utf-8") as f:
        conf = json.load(f)
    racine = _racine_mission(p, conf)
    return dc, cfg, conf, racine, _couches_par_cle(p, dc)


def _racine_mission(p, conf):
    """Dossier de mission : premier dossier parent du projet qui contient « 4-DATA VECTEUR » (un projet
    « À la carte » peut être enregistré ailleurs que dans le dossier du modèle) ; sinon, règle du modèle."""
    d = os.path.dirname(p.absoluteFilePath())
    for _ in range(6):
        if os.path.isdir(os.path.join(d, "4-DATA VECTEUR")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    racine = os.path.dirname(p.absoluteFilePath())
    for _ in conf.get("dossier_projet", "").strip("/").split("/"):
        racine = os.path.dirname(racine)
    return racine


def _limiter_etiquettes(p, cfg, couches):
    from . import etiquettes as et
    aires = couches.get(cfg.get("emprise", {}).get("cle_aires"))
    return et.activer(p, aires, cfg.get("etiquettes_aires") or {})[1]


def _date():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _rafraichir_mises_en_page(p):
    n = 0
    for lay in p.layoutManager().printLayouts():
        for mf in lay.multiFrames():
            if isinstance(mf, QgsLayoutItemAttributeTable):
                mf.refreshAttributes()
                n += 1
        lay.refresh()
    return n


def _rebrancher_absente(p, cle, lyr):
    """Projets créés quand la couche manquait : les mises en page pointent vers « absente_<cle> ».
    On remplace cette référence par l'identifiant de la couche ajoutée (mise en page relue à l'identique)."""
    jeton, n = "absente_" + cle, 0
    gest = p.layoutManager()
    for lay in list(gest.printLayouts()):
        d = QDomDocument()
        ctx = QgsReadWriteContext()
        ctx.setPathResolver(p.pathResolver())
        d.appendChild(lay.writeXml(d, ctx))
        xml = d.toString()
        if jeton not in xml:
            continue
        d2 = QDomDocument()
        d2.setContent(xml.replace(jeton, lyr.id()))
        nouvelle = QgsPrintLayout(p)
        nouvelle.readXml(d2.documentElement(), d2, ctx)
        gest.removeLayout(lay)
        gest.addLayout(nouvelle)
        n += 1
    return n


def _ajouter_couche(p, dc, cle, source):
    """Ajoute au projet une couche du modèle absente (style et groupe du modèle)."""
    with open(os.path.join(dc, "couches.json"), encoding="utf-8") as f:
        c = next((x for x in json.load(f) if x["cle"] == cle), None)
    if c is None:
        return None, 0
    lyr = QgsVectorLayer(source, c["nom"], "ogr")
    if not lyr.isValid():
        return None, 0
    if c.get("style") and os.path.exists(os.path.join(dc, c["style"])):
        lyr.loadNamedStyle(os.path.join(dc, c["style"]))
    lyr.setCustomProperty("epes_cle", cle)
    p.addMapLayer(lyr, False)
    grp = p.layerTreeRoot()
    for nom in [x.strip() for x in c.get("groupe", "").split("›") if x.strip()]:
        grp = grp.findGroup(nom) or grp.addGroup(nom)
    grp.addLayer(lyr)
    return lyr, _rebrancher_absente(p, cle, lyr) + _rebrancher_tables(p, lyr)


def _rebrancher_tables(p, lyr):
    """Tableaux restés sans couche (QGIS oublie la référence d'une couche absente à l'enregistrement) :
    rebranchés sur `lyr` si tous les champs cités par leur filtre et leurs colonnes existent dans `lyr`."""
    import re
    noms, n = set(lyr.fields().names()), 0
    for lay in p.layoutManager().printLayouts():
        for mf in lay.multiFrames():
            if not isinstance(mf, QgsLayoutItemAttributeTable) or mf.vectorLayer() is not None \
                    or mf.source() != QgsLayoutItemAttributeTable.LayerAttributes:
                continue
            cols = list(mf.columns())
            texte = (mf.featureFilter() or "") + " " + " ".join(c.attribute() for c in cols)
            champs = set(re.findall(r'"([^"]+)"', texte)) | {c.attribute() for c in cols if re.fullmatch(r"\w+", c.attribute())}
            if champs and champs <= noms:
                mf.setVectorLayer(lyr)
                mf.setColumns(cols)        # setVectorLayer réinitialise les colonnes
                n += 1
    return n


def _statistiques(p, dc, cfg, racine, couches):
    from . import statistiques as st
    scfg = cfg["stats_aires"]
    e = cfg.get("emprise", {})
    aires = couches.get(e.get("cle_aires"))
    A = st.aires_l93(aires, e.get("champ", "ae"), p) if aires is not None else {}
    if not A:
        return False, ["Statistiques par aire non calculées : aires d'étude non dessinées "
                       "(couche « %s », champ « %s »)." % (aires.name() if aires else e.get("cle_aires"), e.get("champ", "ae"))]
    L = st.calculer(A, zvi=couches.get((scfg.get("zvi") or {}).get("cle")), mh=couches.get((scfg.get("mh") or {}).get("cle")),
                    sites=couches.get((scfg.get("sites") or {}).get("cle")), cfg=scfg, projet=p)
    base = os.path.splitext(os.path.normpath(os.path.join(racine, scfg["vers"])))[0]
    nouveau = "%s_%s.gpkg" % (base, _date())
    st.ecrire(L, nouveau, "AEPE", p)
    src = nouveau + "|layername=stats_aires"
    msgs = []
    stl = couches.get(scfg["cle"])
    if stl is not None:
        stl.setDataSource(src, stl.name(), "ogr")
    else:
        stl, n = _ajouter_couche(p, dc, scfg["cle"], src)
        if stl is None:
            return False, ["Statistiques calculées (%s) mais couche impossible à ajouter au projet." % os.path.basename(nouveau)]
        msgs.append("Couche « %s » ajoutée au projet (%d mise(s) en page rebranchée(s))." % (stl.name(), n))
    stl.reload()
    msgs.insert(0, "Statistiques par aire : %s (nouveau fichier %s, l'ancien est conservé)" % (
        st.resume(L) or "aucun indicateur (ZVI, monuments historiques et sites absents du projet)", os.path.basename(nouveau)))
    return True, msgs


# ====================================================================== boutons
def refaire_derivations(projet, nomenclatures):
    """Couches dérivées (MH en points, tampon du bâti…) dont la donnée source vient d'être remplacée : refaites dans
    leur fichier (couche remplacée à l'intérieur du GeoPackage), couches du projet rechargées. Retourne les messages."""
    import types
    from .assembleur import Assembleur
    from .completer import modeles_du_projet
    from .emprise_aepe import recharger
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return [c]
    dc, cfg, conf, racine, couches = c
    sc = QgsExpressionContextUtils.projectScope(p)
    zipl = couches.get("zip")
    try:
        tampon = float(str(sc.variable("epes_tampon_km") or "20").replace(",", "."))
    except ValueError:
        tampon = 20.0
    msgs = []

    class _Rapport:
        alertes = msgs

        def info(self, m):
            msgs.append(m)
    obj = types.SimpleNamespace(
        racine=racine, recalculer=True, p=p, r=_Rapport(), tampon_km=tampon,
        zip_geom=QgsGeometry.unaryUnion([f.geometry() for f in zipl.getFeatures()]) if zipl else QgsGeometry(),
        zip_crs=zipl.crs() if zipl else None)
    vus = set()
    for d in modeles_du_projet(p, ms.dossier_modeles()) or [dc]:
        try:
            with open(os.path.join(d, "derivations.json"), encoding="utf-8") as f:
                derivs = json.load(f).get("derivations", [])
        except (OSError, ValueError):
            continue
        for x in derivs:
            stem = os.path.splitext(os.path.basename(x["depuis"].split("|")[0]))[0]
            if stem not in nomenclatures or x["vers"] in vus:
                continue
            if x["type"] == "tampon" and zipl is None:
                continue
            vus.add(x["vers"])
            vers = Assembleur._deriver(obj, x)
            if vers:
                recharger(p, vers)
    return msgs


def mettre_a_jour_statistiques(projet=None):
    """Recalcule les statistiques par aire d'étude et rafraîchit les tableaux des mises en page."""
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return False, [c]
    dc, cfg, conf, racine, couches = c
    if not cfg.get("stats_aires"):
        return False, ["Pas de statistiques par aire déclarées pour ce modèle."]
    ok, msgs = _statistiques(p, dc, cfg, racine, couches)
    if cfg.get("etiquettes_aires") is not None:
        msgs.append(_limiter_etiquettes(p, cfg, couches))
    if ok:
        msgs.append("Tableaux des mises en page rafraîchis : %d." % _rafraichir_mises_en_page(p))
        msgs.append("Pensez à enregistrer le projet.")
        p.setDirty(True)
    return ok, msgs


def actualiser_labels_communes(projet=None):
    """Recalcule la table des labels des communes (listes de référence du plugin + Atlas des patrimoines
    de la mission) dans un nouveau fichier daté et y rebranche la couche."""
    from . import patrimoine as pa
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return False, [c]
    dc, cfg, conf, racine, couches = c
    pc = cfg.get("patrimoine_communes")
    if not pc:
        return False, ["Pas de table des labels des communes déclarée pour ce modèle."]
    m = lambda x: os.path.normpath(os.path.join(racine, x.split("|")[0])) + (("|" + x.split("|", 1)[1]) if "|" in x else "")
    base = os.path.splitext(os.path.normpath(os.path.join(racine, pc["vers"])))[0]
    nouveau = "%s_%s.gpkg" % (base, _date())
    infos = []
    n, nl = pa.calculer(m(pc["communes"]), {k: m(v) for k, v in pc.get("atlas", {}).items()},
                        os.path.join(dc, pc["reference"]),
                        os.path.join(dc, pc["complements"]) if pc.get("complements") else None,
                        nouveau, pc.get("seuil_m2", 1000), p, infos.append)
    src = nouveau + "|layername=patrimoine_communes"
    msgs = ["Labels des communes : %d communes, dont %d avec au moins un label (nouveau fichier %s, l'ancien est conservé)"
            % (n, nl, os.path.basename(nouveau))] + infos
    lyr = couches.get(pc["cle"])
    if lyr is not None:
        lyr.setDataSource(src, lyr.name(), "ogr")
        lyr.reload()
    else:
        lyr, k = _ajouter_couche(p, dc, pc["cle"], src)
        if lyr is None:
            return False, msgs + ["Couche des labels impossible à ajouter au projet."]
        msgs.append("Couche « %s » ajoutée au projet (%d mise(s) en page rebranchée(s))." % (lyr.name(), k))
    # couches qui joignent cette table (ex. communes de la carte 2-3-05) : jointure relue
    for l in p.mapLayers().values():
        if isinstance(l, QgsVectorLayer) and any(j.joinLayerId() == lyr.id() for j in l.vectorJoins()):
            l.updateFields()
            l.triggerRepaint()
    _rafraichir_mises_en_page(p)
    msgs.append("Pensez à enregistrer le projet.")
    p.setDirty(True)
    return True, msgs


def completer_projet(projet=None):
    """Bouton « Compléter le projet » (voir completer.py)."""
    from .completer import completer_projet as completer
    return completer(projet)


def etat_projet(projet=None):
    """État du projet de mission ouvert pour l'onglet « Mettre à jour » : modèle, versions, dossier de mission,
    ZIP, emprise des calculs et situation de chaque couche du modèle. Retourne (dict, message d'erreur)."""
    from qgis.core import QgsProject
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return None, c
    dc, cfg, conf, racine, couches = c
    sc = QgsExpressionContextUtils.projectScope(p)
    e = {"projet": p.absoluteFilePath(), "racine": racine, "modele": sc.variable("epes_modele"),
         "dossier_modele": dc, "version_projet": sc.variable("epes_modele_version"),
         "version_plugin": conf.get("variables", {}).get("epes_modele_version"),
         "tampon_km": sc.variable("epes_tampon_km"), "emprise": sc.variable("epes_emprise_calculs") or "?",
         "provisoire": str(sc.variable("epes_emprise_provisoire") or "0") == "1"}
    zipl = couches.get("zip") or next((l for l in p.mapLayers().values()
                                        if l.source() == sc.variable("epes_zip_source")), None)
    e["zip"] = zipl
    aires = couches.get(cfg.get("emprise", {}).get("cle_aires"))
    e["aires"] = aires.featureCount() if aires is not None else None
    from .completer import Completeur, modeles_du_projet
    from .cartes import libelle_modele
    lignes = []
    modeles = modeles_du_projet(p, ms.dossier_modeles()) or [dc]
    for dm in (modeles if zipl is not None else []):
        try:
            tampon = float(str(e["tampon_km"] or "20").replace(",", "."))
        except ValueError:
            tampon = 20.0
        cp = Completeur(p, dm, racine, zipl, tampon)
        prefixe = "[%s] " % libelle_modele(dm) if len(modeles) > 1 else ""
        for ch in cp.couches:
            cle, nom = ch["cle"], ch["nom"]
            if ch["origine"].startswith("entrée") or ch.get("origine") == "gabarit":
                continue
            if cle in cp.deja:
                statut = "dans le projet"
            elif ch.get("hors_mission"):
                statut = "source hors du dossier de mission"
            else:
                src, existe = cp._chemin_mission(ch)
                for alt in cp.alternatives.get(cle, []):
                    if os.path.exists(os.path.normpath(os.path.join(racine, alt.split("|")[0]))):
                        existe = True
                if ch.get("fournisseur") in ("wms", "xyz", "wfs", "arcgismapserver", "wcs"):
                    statut = "flux web non chargé : à ajouter par Compléter"
                elif existe:
                    statut = "à ajouter (donnée présente) : Compléter"
                elif cle in cp.cles_calculees:
                    statut = "calculée par Compléter quand ses données sources sont présentes"
                elif cle in cp.derivations:
                    statut = "dérivée par Compléter quand sa donnée source est présente"
                else:
                    statut = "donnée absente du dossier (%s)" % ch["origine"].split(":")[0]
            lignes.append((prefixe + nom, statut))
    e["couches"] = lignes
    return e, None
