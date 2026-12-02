# -*- coding: utf-8 -*-
"""
Téléchargement des WFS de la Géoplateforme (BD TOPO, documents d'urbanisme…) par pages explicites, plusieurs
pages en parallèle (plugin 0.5.19).

Constats du 25/11/2026 (mesures sur data.geopf.fr, emprise ZIP + 20 km de la mission test) :
  - le serveur renvoie au plus 5 000 entités par requête ; une page de bâti prend environ 2 s ;
  - 4 pages demandées en même temps arrivent en environ 2 s (au lieu de 9 à 33 s l'une après l'autre),
    toutes complètes ; sans tri explicite, l'ordre des pages est stable (70 832 tronçons, 0 doublon) ;
  - par l'extracteur (fournisseur WFS de QGIS) : bâti 213 885 entités en environ 7 min ; PLU incomplets
    (prescriptions ponctuelles 2 584 / 3 247) ; une page de 5 000 prescriptions linéaires dépasse le délai du
    serveur (environ 60 s), une page de 1 000 passe en environ 17 s.

Principe : nombre total annoncé par le serveur (numberMatched, même filtre que les pages : BBOX en EPSG:2154,
rectangle de l'extracteur) ; pages STARTINDEX / COUNT demandées 4 par 4 ; une page doit contenir exactement le
nombre d'entités attendu, sinon elle est redemandée (3 essais), puis coupée en deux si elle échoue encore ;
identifiants dédoublonnés ; la donnée n'est écrite que si toutes les entités annoncées sont reçues (sinon :
erreur dans le journal, la donnée reste à télécharger). Champs créés d'après DescribeFeatureType, au même
format que l'extracteur (booléens et dates en texte, date-heure en DateTime), géométries en 2D, EPSG:2154.

Mode « découpage de l'emprise » (plugin 0.6.2, conn["decoupage"]) : pour les services qui plafonnent le nombre
d'entités par réponse SANS permettre la pagination (Géorisques, MapServer : 500 entités au plus, STARTINDEX
ignoré, constat du 27/11/2026). Nombre d'entités par emprise (RESULTTYPE=hits) ; une emprise qui dépasse le plafond
est coupée en quatre, récursivement ; chaque emprise est demandée en GML 3.2 (SRSNAME et BBOX en EPSG:2154 : sans
SRSNAME, Géorisques interprète l'emprise autrement) et doit contenir exactement le nombre annoncé ; entités
dédoublonnées par gml:id (bords communs des emprises) ; même contrôle final (nombre total annoncé).

Requêtes par QgsBlockingNetworkRequest (proxy, certificats et exceptions SSL de QGIS, comme l'extracteur), sans
cache réseau (un nouvel essai doit réinterroger le serveur), dans des fils Qt. Code de l'extracteur inchangé.

Plugin 0.6.12 (mesures du 02/12/2026 depuis le poste, navigateur : page de 5 000 tronçons en 1,7 s avec tous les
champs, 0,5 à 0,7 s avec les 5 champs gardés ; végétation entière (11 pages) en une dizaine de secondes, alors que le
plugin avait mis plus de 7 min le 01/12 ; 8 entités « avis du gestionnaire » en 3 min ≈ un délai de 180 s dépassé) :
  - seuls les champs gardés (Listing › colonne « champs ») sont demandés au serveur (PROPERTYNAME) ;
  - délai d'inactivité d'une requête ramené à 45 s (120 s pour les documents d'urbanisme), puis nouvel essai ;
  - plusieurs sources téléchargées en même temps (SOURCES_PARALLELE), au plus MAX_REQUETES requêtes simultanées
    vers les services, toutes sources confondues ;
  - trace de chaque requête (durée, volume, essai) dans 4-DATA VECTEUR/EpesTelechargementsDetail.log, résumé par
    source dans le journal (pages, durée médiane et maximale, nouveaux essais).
"""
import datetime
import json
import os
import shutil
import tempfile
import time
import urllib.parse
import queue
import threading

from qgis.core import QgsExpressionContextUtils, QgsTask
from qgis.PyQt.QtCore import QThread

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

PARALLELE = 4                 # pages d'une même source demandées en même temps
SOURCES_PARALLELE = 3         # sources téléchargées en même temps (0.6.12)
MAX_REQUETES = 8              # requêtes simultanées au plus, toutes sources confondues (0.6.12)
_REQUETES = threading.BoundedSemaphore(MAX_REQUETES)
_TRACE = threading.local()    # trace de la requête en cours (fil courant) : durée, octets
TAILLE_PAGE = 5000            # maximum servi par la Géoplateforme
TAILLE_PAGE_PAR_PREFIXE = {"wfs_du:": 1000}   # géométries lourdes : page de 5 000 > délai du serveur
TAILLE_MIN = 250              # en dessous, une page en échec n'est plus coupée
ESSAIS = 3
PAUSES = (5, 15)              # secondes entre deux essais d'une même page
DELAI_PAGE_MS = 45000         # inactivité (aucun octet reçu) avant abandon d'une requête ; 180 s jusqu'à la 0.6.11
DELAI_PAGE_PAR_PREFIXE = {"wfs_du:": 120000}   # urbanisme : le serveur calcule longtemps avant de répondre
DELAI_PREMIERE_PAGE_MS = 120000                # première page : comptage complet côté serveur

GEOM = {"Point": "wkbPoint", "MultiPoint": "wkbMultiPoint", "LineString": "wkbLineString",
        "MultiLineString": "wkbMultiLineString", "Polygon": "wkbPolygon", "MultiPolygon": "wkbMultiPolygon",
        "Curve": "wkbMultiLineString", "MultiCurve": "wkbMultiLineString", "Surface": "wkbMultiPolygon",
        "MultiSurface": "wkbMultiPolygon", "Geometry": "wkbUnknown", "GeometryPropertyType": "wkbUnknown"}


class Incomplet(Exception):
    pass


NS_GML = "{http://www.opengis.net/gml/3.2}"
PROFONDEUR_MAX = 10            # découpage : 4^10 emprises au plus (jamais atteint en pratique)


def champs_conn(conn):
    """Champs à garder (Listing › colonne « champs », 0.6.8) ; vide = tous. Même règle que extraction.champs_a_garder."""
    v = (conn or {}).get("champs") or []
    if isinstance(v, str):
        v = v.split("|")
    return [x.strip() for x in v if x and x.strip()]


def est_decoupage(conn):
    return bool(conn.get("decoupage"))


def _bool(v):
    return v is True or str(v).strip().lower() in ("1", "oui", "true", "vrai", "yes")


def url_decoupe(conn, bbox, hits=False):
    q = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": conn["typename"],
         "SRSNAME": "urn:ogc:def:crs:EPSG::2154",
         "BBOX": "%.3f,%.3f,%.3f,%.3f,urn:ogc:def:crs:EPSG::2154" % (bbox.xMinimum(), bbox.yMinimum(),
                                                                    bbox.xMaximum(), bbox.yMaximum())}
    if hits:
        q["RESULTTYPE"] = "hits"
    else:
        q["COUNT"] = str(int(conn.get("max_par_requete") or 500))
    return url_base(conn) + "?" + urllib.parse.urlencode(q, safe=":,")


def nombre_annonce(data):
    import re
    m = re.search(rb'numberMatched="(\d+)"', data[:3000])
    if not m:
        raise IOError("réponse sans numberMatched : %s" % data[:200].decode("utf-8", "replace"))
    return int(m.group(1))


def schema_xsd(conn):
    """[(nom, type)] et (champ géométrie, "Geometry") d'après DescribeFeatureType au format XSD (MapServer)."""
    import xml.etree.ElementTree as ET
    url = url_base(conn) + "?" + urllib.parse.urlencode(
        {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "DescribeFeatureType", "TYPENAMES": conn["typename"]},
        safe=":")
    r = ET.fromstring(http_get_bytes(url, timeout_ms=60000))
    champs, geom = [], (None, "Geometry")
    for e in r.iter("{http://www.w3.org/2001/XMLSchema}element"):
        n, t = e.get("name"), (e.get("type") or "string").split(":")[-1]
        if not n or e.get("substitutionGroup"):
            continue
        if "Geometry" in t or "Point" in t or "Polygon" in t or "Surface" in t or "Curve" in t:
            geom = (n, "Geometry")
        else:
            champs.append((n, t))
    return champs, geom


def _coords(texte, dim=2):
    v = [float(x) for x in texte.split()]
    return [v[i:i + dim][:2] for i in range(0, len(v), dim)]


def _geom_gml(e):
    """Élément géométrie GML 3.2 → géométrie GeoJSON (2D)."""
    nom = e.tag.replace(NS_GML, "")
    dim = int(e.get("srsDimension") or 2)

    def anneau(r):
        pl = r.find(".//" + NS_GML + "posList")
        if pl is not None:
            return _coords(pl.text or "", int(pl.get("srsDimension") or dim))
        return [_coords(p.text or "")[0] for p in r.iter(NS_GML + "pos")]

    if nom == "Point":
        return {"type": "Point", "coordinates": _coords(e.find(NS_GML + "pos").text)[0]}
    if nom == "LineString":
        return {"type": "LineString", "coordinates": anneau(e)}
    if nom == "Polygon":
        ext = e.find(NS_GML + "exterior")
        ints = e.findall(NS_GML + "interior")
        return {"type": "Polygon", "coordinates": [anneau(ext)] + [anneau(i) for i in ints]}
    if nom in ("MultiPoint", "MultiCurve", "MultiLineString", "MultiSurface", "MultiPolygon"):
        parts = [_geom_gml(c) for m in e for c in m if isinstance(c.tag, str)]
        if nom in ("MultiPoint",):
            return {"type": "MultiPoint", "coordinates": [p["coordinates"] for p in parts]}
        if nom in ("MultiCurve", "MultiLineString"):
            return {"type": "MultiLineString", "coordinates": [p["coordinates"] for p in parts]}
        return {"type": "MultiPolygon", "coordinates": [p["coordinates"] for p in parts if p["type"] == "Polygon"]
                + [c for p in parts if p["type"] == "MultiPolygon" for c in p["coordinates"]]}
    raise ValueError("géométrie GML non gérée : %s" % nom)


def gml_vers_features(data):
    """Réponse GetFeature GML 3.2 (WFS 2.0) → {"features": [...]} au format GeoJSON (id = gml:id)."""
    import xml.etree.ElementTree as ET
    r = ET.fromstring(data)
    feats = []
    for membre in r.iter("{http://www.opengis.net/wfs/2.0}member"):
        for ft in membre:
            props, geom = {}, None
            for c in ft:
                nom = c.tag.split("}")[-1]
                if c.tag == NS_GML + "boundedBy":
                    continue
                enfants = [x for x in c if isinstance(x.tag, str)]
                if enfants and enfants[0].tag.startswith(NS_GML):
                    geom = _geom_gml(enfants[0])
                else:
                    t = (c.text or "").strip()
                    props[nom] = t if t != "" else None
            feats.append({"type": "Feature", "id": ft.get(NS_GML + "id"), "properties": props, "geometry": geom})
    return {"type": "FeatureCollection", "features": feats}


def http_get_bytes(url, timeout_ms=60000):
    """GET sans cache (réponse toujours redemandée au serveur) ; IOError si statut HTTP >= 400 ou échec réseau.
    Au plus MAX_REQUETES en même temps ; durée et volume de la dernière requête du fil dans _TRACE (0.6.12)."""
    with _REQUETES:
        debut = time.time()
        _TRACE.duree, _TRACE.octets = None, None
        try:
            data = _http_get_bytes(url, timeout_ms)
        finally:
            _TRACE.duree = time.time() - debut
        _TRACE.octets = len(data)
        return data


def derniere_requete():
    """(durée en s, octets) de la dernière requête du fil courant."""
    return getattr(_TRACE, "duree", None), getattr(_TRACE, "octets", None)


def _http_get_bytes(url, timeout_ms):
    from qgis.core import QgsBlockingNetworkRequest
    req = QNetworkRequest(QUrl(url))
    req.setRawHeader(b"User-Agent", b"QGIS EPES (plugin epes_assembleur)")
    req.setRawHeader(b"Accept", b"application/json, */*")
    req.setAttribute(QNetworkRequest.FollowRedirectsAttribute, True)
    try:
        req.setTransferTimeout(int(timeout_ms))
    except (AttributeError, TypeError):
        pass
    b = QgsBlockingNetworkRequest()
    err = b.get(req, forceRefresh=True)
    rep = b.reply()
    statut = rep.attribute(QNetworkRequest.HttpStatusCodeAttribute)
    if statut is not None and int(statut) >= 400:
        raise IOError("HTTP %d" % int(statut))
    if err != QgsBlockingNetworkRequest.NoError:
        raise IOError(b.errorMessage() or "erreur réseau")
    data = bytes(rep.content())
    if not data:        # requête interrompue (délai d'inactivité) sans code d'erreur : 0.6.12
        raise IOError("réponse vide (délai de %d s sans réponse dépassé ?)" % (int(timeout_ms) // 1000))
    return data


class _Ouvrier(QThread):
    """Fil Qt (et non fil Python) : QgsBlockingNetworkRequest y dispose de ses minuteries (délai réseau)."""

    def __init__(self, file, fonction, resultats):
        super().__init__()
        self.file, self.fonction, self.resultats = file, fonction, resultats

    def run(self):
        while True:
            try:
                i, x = self.file.get_nowait()
            except queue.Empty:
                return
            try:
                self.resultats[i] = (True, self.fonction(x))
            except Exception as e:      # noqa: BLE001 — remonté au fil appelant
                self.resultats[i] = (False, e)


def en_parallele(fonction, elements, n=PARALLELE):
    """fonction(x) pour chaque élément, n à la fois ; résultats dans l'ordre ; la première erreur est relancée."""
    file, resultats = queue.Queue(), {}
    for i, x in enumerate(elements):
        file.put((i, x))
    ouvriers = [_Ouvrier(file, fonction, resultats) for _ in range(min(n, len(elements)))]
    for o in ouvriers:
        o.start()
    for o in ouvriers:
        o.wait()
    for i in range(len(elements)):
        ok, r = resultats.get(i, (False, RuntimeError("élément %d non traité" % i)))
        if not ok:
            raise r
    return [resultats[i][1] for i in range(len(elements))]


def delai_page(conn):
    for p, n in DELAI_PAGE_PAR_PREFIXE.items():
        if conn["typename"].startswith(p):
            return n
    return DELAI_PAGE_MS


def taille_page(typename):
    for p, n in TAILLE_PAGE_PAR_PREFIXE.items():
        if typename.startswith(p):
            return n
    return TAILLE_PAGE


def url_base(conn):
    return conn["base_url"].split("?")[0]


def url_page(conn, bbox, start, count, tri=None):
    q = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": conn["typename"],
         "SRSNAME": "EPSG:2154", "OUTPUTFORMAT": "application/json",
         "BBOX": "%.3f,%.3f,%.3f,%.3f,EPSG:2154" % (bbox.xMinimum(), bbox.yMinimum(),
                                                                    bbox.xMaximum(), bbox.yMaximum()),
         "COUNT": str(count), "STARTINDEX": str(start)}
    if conn.get("_propertyname"):       # 0.6.12 : seuls les champs gardés (et la géométrie) sont demandés
        q["PROPERTYNAME"] = conn["_propertyname"]
    if tri:
        q["SORTBY"] = tri
    return url_base(conn) + "?" + urllib.parse.urlencode(q, safe=":,")


def schema(conn):
    """[(nom, type local)] et (champ géométrie, type géométrie) d'après DescribeFeatureType (JSON)."""
    url = url_base(conn) + "?" + urllib.parse.urlencode(
        {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "DescribeFeatureType", "TYPENAMES": conn["typename"],
         "OUTPUTFORMAT": "application/json"}, safe=":")
    d = json.loads(http_get_bytes(url, timeout_ms=60000).decode("utf-8", "replace"))
    props = d["featureTypes"][0]["properties"]
    champs, geom = [], (None, "Geometry")
    for p in props:
        t = p.get("localType") or p.get("type", "")
        t = t.split(":")[-1]
        if t in GEOM or p.get("type", "").startswith("gml:"):
            geom = (p["name"], t)
        else:
            champs.append((p["name"], t))
    return champs, geom


class TelechargementWfs(QgsTask):
    """travaux : [{"nom", "conn", "bbox" (QgsRectangle EPSG:2154), "cible" (.gpkg), "couche", "km",
    "remplacer" (bool)}]. Résultats dans self.resultats : [{"nom", "ok", "n", "attendu", "erreur", "duree"}]."""

    def __init__(self, travaux, relais, racine):
        super().__init__("EPES – WFS par pages ou par emprises", QgsTask.CanCancel)
        self.travaux, self.relais, self.racine = travaux, relais, racine
        self.resultats = []
        self.verrou = threading.Lock()
        self.trace, self.stats = [], {}

    def _msg(self, m):
        self.relais.message.emit(m)

    def _tracer(self, nom, quoi, essai, ok, detail=""):
        """Une ligne par requête (0.6.12) : heure, source, page, essai, durée, volume, résultat."""
        d, o = derniere_requete()
        ligne = "%s\t%s\t%s\tessai %d\t%s\t%s\t%s%s" % (
            time.strftime("%H:%M:%S"), nom, quoi, essai + 1, "%.1f s" % d if d is not None else "-",
            "%.2f Mo" % (o / 1e6) if o is not None else "-", "ok" if ok else "ÉCHEC", (" : " + detail) if detail else "")
        with self.verrou:
            self.trace.append(ligne)
            st = self.stats.setdefault(nom, {"durees": [], "octets": 0, "echecs": 0})
            if d is not None and ok:
                st["durees"].append(d)
            st["octets"] += o or 0
            if not ok:
                st["echecs"] += 1

    # ------------------------------------------------------------------ réseau
    def _page(self, conn, bbox, start, count, attendu, dossier, tri, nom=""):
        """Télécharge une page ; renvoie [(start, chemin, n)] (plusieurs si la page a dû être coupée)."""
        voulu = min(count, attendu - start)
        derniere = None
        quoi = "page %d–%d" % (start, start + voulu)
        for essai in range(ESSAIS):
            if self.isCanceled():
                raise RuntimeError("annulé")
            try:
                data = http_get_bytes(url_page(conn, bbox, start, count, tri), timeout_ms=delai_page(conn))
                d = json.loads(data.decode("utf-8", "replace"))
                n = len(d.get("features", []))
                # dernière page : la base vit (BD TOPO, GPU mis à jour en continu) ; quelques entités de plus
                # sont acceptées, les doublons éventuels sont écartés à l'écriture
                if n == voulu or (start + count >= attendu and n >= voulu):
                    p = os.path.join(dossier, "p_%09d.json" % start)
                    with open(p, "wb") as f:
                        f.write(data)
                    self._tracer(nom, quoi, essai, True)
                    return [(start, p, n)]
                derniere = "%d entités reçues au lieu de %d" % (n, voulu)
            except Exception as e:      # erreur HTTP, délai dépassé, réponse non JSON (exception du serveur)
                derniere = str(e)[:200]
            self._tracer(nom, quoi, essai, False, derniere)
            if essai < ESSAIS - 1:
                self._msg("   %s : %s, essai %d : %s → nouvel essai" % (nom, quoi, essai + 1, derniere))
                time.sleep(PAUSES[min(essai, len(PAUSES) - 1)])
        if count // 2 >= TAILLE_MIN and voulu > 1:
            moitie = count // 2
            self._msg("   %s : %s en échec (%s) : coupée en deux" % (nom, quoi, derniere))
            res = self._page(conn, bbox, start, moitie, attendu, dossier, tri, nom)
            if start + moitie < attendu:
                res += self._page(conn, bbox, start + moitie, count - moitie, attendu, dossier, tri, nom)
            return res
        raise Incomplet("page %d–%d impossible à télécharger (%s)" % (start, start + voulu, derniere))

    def _telecharger(self, t, dossier, tri=None):
        conn, bbox = t["conn"], t["bbox"]
        count = int(conn.get("page_size") or taille_page(conn["typename"]))
        # première page : nombre total annoncé (même filtre que les pages suivantes)
        derniere = None
        for essai in range(ESSAIS):
            try:
                # première page : le serveur compte d'abord toutes les entités (numberMatched) avant de répondre
                # (14 s mesurées le 02/12/2026 pour 72 603 tronçons) : délai plus long
                data = http_get_bytes(url_page(conn, bbox, 0, count, tri),
                                      timeout_ms=max(delai_page(conn), DELAI_PREMIERE_PAGE_MS))
                d = json.loads(data.decode("utf-8", "replace"))
                self._tracer(t["nom"], "première page", essai, True)
                break
            except Exception as e:
                derniere = str(e)[:200]
                self._tracer(t["nom"], "première page", essai, False, derniere)
                if essai < ESSAIS - 1:
                    self._msg("   %s : première page, essai %d : %s → nouvel essai" % (t["nom"], essai + 1, derniere))
                    time.sleep(PAUSES[min(essai, len(PAUSES) - 1)])
        else:
            if count // 2 >= TAILLE_MIN:   # première page trop lourde pour le délai du serveur
                t2 = dict(t, conn=dict(conn, page_size=count // 2))
                self._msg("   première page en échec (%s) : pages de %d" % (derniere, count // 2))
                return self._telecharger(t2, dossier, tri)
            raise Incomplet("première page impossible à télécharger (%s)" % derniere)
        attendu = d.get("numberMatched")
        recu0 = len(d.get("features", []))
        if attendu in (None, "unknown"):
            raise Incomplet("le serveur n'annonce pas le nombre d'entités (numberMatched)")
        attendu = int(attendu)
        if attendu == 0:
            return 0, []
        if recu0 == 0:
            raise Incomplet("première page vide alors que %d entités sont annoncées" % attendu)
        count = min(count, recu0) if recu0 < attendu else count   # taille réellement servie
        p0 = os.path.join(dossier, "p_%09d.json" % 0)
        with open(p0, "wb") as f:
            f.write(data)
        pages = [(0, p0, recu0)]
        debuts = list(range(recu0, attendu, count))
        self._msg("   %s : %d entités annoncées, %d page(s) de %d (%d en parallèle)"
                  % (t["nom"], attendu, len(debuts) + 1, count, PARALLELE))
        faites = [1]
        total = len(debuts) + 1

        def une(start):
            r = self._page(conn, bbox, start, count, attendu, dossier, tri, t["nom"])
            faites[0] += 1
            if faites[0] % 10 == 0 or faites[0] == total:
                self._msg("   %s : %d / %d pages" % (t["nom"], faites[0], total))
            return r

        for r in en_parallele(une, debuts):
            pages += r
        return attendu, sorted(pages)

    # ------------------------------------------------- découpage de l'emprise
    def _hits(self, conn, bbox):
        derniere = None
        for essai in range(ESSAIS):
            if self.isCanceled():
                raise RuntimeError("annulé")
            try:
                n = nombre_annonce(http_get_bytes(url_decoupe(conn, bbox, hits=True), timeout_ms=delai_page(conn)))
                self._tracer(conn["typename"], "nombre", essai, True)
                return n
            except Exception as e:
                derniere = str(e)[:200]
                self._tracer(conn["typename"], "nombre", essai, False, derniere)
                if essai < ESSAIS - 1:
                    time.sleep(PAUSES[min(essai, len(PAUSES) - 1)])
        raise Incomplet("nombre d'entités impossible à obtenir (%s)" % derniere)

    def _emprises(self, conn, bbox, n, profondeur=0):
        """[(emprise, nombre)] couvrant bbox, chacune sous le plafond du serveur."""
        plafond = int(conn.get("max_par_requete") or 500)
        if n == 0:
            return []
        if n <= plafond:
            return [(bbox, n)]
        if profondeur >= PROFONDEUR_MAX:
            raise Incomplet("emprise trop dense (%d entités sur moins de %.0f m)" % (n, bbox.width()))
        from qgis.core import QgsRectangle
        xm, ym = bbox.center().x(), bbox.center().y()
        quarts = [QgsRectangle(bbox.xMinimum(), bbox.yMinimum(), xm, ym), QgsRectangle(xm, bbox.yMinimum(), bbox.xMaximum(), ym),
                  QgsRectangle(bbox.xMinimum(), ym, xm, bbox.yMaximum()), QgsRectangle(xm, ym, bbox.xMaximum(), bbox.yMaximum())]
        res = []
        for q, nq in zip(quarts, en_parallele(lambda q: self._hits(conn, q), quarts)):
            res += self._emprises(conn, q, nq, profondeur + 1)
        return res

    def _morceau(self, conn, i, bbox, attendu, dossier):
        derniere = None
        for essai in range(ESSAIS):
            if self.isCanceled():
                raise RuntimeError("annulé")
            try:
                data = http_get_bytes(url_decoupe(conn, bbox), timeout_ms=delai_page(conn))
                d = gml_vers_features(data)
                n = len(d["features"])
                if n >= attendu:        # la base vit : quelques entités de plus sont acceptées
                    p = os.path.join(dossier, "p_%09d.json" % i)
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(d, f)
                    self._tracer(conn["typename"], "emprise %d" % (i + 1), essai, True)
                    return (i, p, n)
                derniere = "%d entités reçues au lieu de %d" % (n, attendu)
            except Exception as e:
                derniere = str(e)[:200]
            self._tracer(conn["typename"], "emprise %d" % (i + 1), essai, False, derniere)
            if essai < ESSAIS - 1:
                self._msg("   emprise %d, essai %d : %s → nouvel essai" % (i + 1, essai + 1, derniere))
                time.sleep(PAUSES[min(essai, len(PAUSES) - 1)])
        raise Incomplet("emprise %d impossible à télécharger (%s)" % (i + 1, derniere))

    def _telecharger_decoupe(self, t, dossier):
        conn = t["conn"]
        attendu = self._hits(conn, t["bbox"])
        if attendu == 0:
            return 0, []
        morceaux = self._emprises(conn, t["bbox"], attendu)
        self._msg("   %s : %d entités annoncées, %d emprise(s) de %d au plus (le service ne pagine pas)"
                  % (t["nom"], attendu, len(morceaux), int(conn.get("max_par_requete") or 500)))
        pages = en_parallele(lambda im: self._morceau(conn, im[0], im[1][0], im[1][1], dossier), list(enumerate(morceaux)))
        return attendu, sorted(pages)

    @staticmethod
    def _type_geom(pages):
        """Type de géométrie d'après les entités reçues (le schéma MapServer ne le précise pas)."""
        types = set()
        for _, p, _n in pages:
            with open(p, encoding="utf-8") as f:
                for ft in json.load(f)["features"]:
                    if ft.get("geometry"):
                        types.add(ft["geometry"]["type"])
        if types <= {"Point"}:
            return "Point"
        if types <= {"Polygon", "MultiPolygon"}:
            return "MultiPolygon"
        if types <= {"LineString", "MultiLineString"}:
            return "MultiLineString"
        if types <= {"Point", "MultiPoint"}:
            return "MultiPoint"
        return "Geometry"

    # ---------------------------------------------------------------- écriture
    def _ecrire(self, t, champs, geom, pages, attendu):
        from osgeo import gdal, ogr, osr
        gdal.UseExceptions()
        ogr.UseExceptions()
        ids, doublons = set(), 0
        cible = t["cible"]
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        chemin = cible + ".part.gpkg"          # fichier provisoire : la cible n'est touchée qu'une fois tout reçu
        if os.path.exists(chemin):
            os.remove(chemin)
        drv = ogr.GetDriverByName("GPKG")
        ds = drv.CreateDataSource(chemin)
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(2154)
        gtype = getattr(ogr, GEOM.get(geom[1], "wkbUnknown"))
        lyr = ds.CreateLayer(t["couche"], srs, gtype, ["GEOMETRY_NAME=geom", "FID=fid"])
        garder = champs_conn(t.get("conn"))
        if garder:                       # Listing › colonne « champs » (0.6.8) : les autres ne sont pas écrits
            absents = [x for x in garder if x.lower() not in {n.lower() for n, _ in champs}]
            champs = [(n, ty) for n, ty in champs if n.lower() in {x.lower() for x in garder}]
            if absents:
                self._msg("   %s : champ(s) demandé(s) absent(s) de la donnée : %s" % (t["nom"], ", ".join(absents)))
        types = {"int": ogr.OFTInteger, "integer": ogr.OFTInteger, "short": ogr.OFTInteger,
                 "long": ogr.OFTInteger64, "number": ogr.OFTReal, "double": ogr.OFTReal, "decimal": ogr.OFTReal,
                 "float": ogr.OFTReal, "date-time": ogr.OFTDateTime, "dateTime": ogr.OFTDateTime}
        for n, ty in champs:   # booléens et dates : texte, comme l'extracteur
            lyr.CreateField(ogr.FieldDefn(n, types.get(ty, ogr.OFTString)))
        defn = lyr.GetLayerDefn()
        idx = {n: defn.GetFieldIndex(n) for n, _ in champs}
        lyr.StartTransaction()
        for _, p, _n in pages:
            with open(p, "rb") as f:
                d = json.loads(f.read().decode("utf-8", "replace"))
            for ft in d.get("features", []):
                fid = ft.get("id")
                if fid is not None:
                    if fid in ids:
                        doublons += 1
                        continue
                    ids.add(fid)
                o = ogr.Feature(defn)
                for n, v in (ft.get("properties") or {}).items():
                    i = idx.get(n, -1)
                    if v is None or i < 0:
                        continue
                    if isinstance(v, bool):
                        v = "true" if v else "false"
                    elif isinstance(v, (dict, list)):
                        v = json.dumps(v, ensure_ascii=False)
                    try:
                        o.SetField(i, v)
                    except Exception:
                        o.SetField(i, str(v))
                g = ft.get("geometry")
                if g:
                    geo = ogr.CreateGeometryFromJson(json.dumps(g))
                    if geo is not None:
                        geo.FlattenTo2D()
                        if gtype != ogr.wkbUnknown and geo.GetGeometryType() != gtype:
                            geo = ogr.ForceTo(geo, gtype)
                        o.SetGeometryDirectly(geo)
                lyr.CreateFeature(o)
            os.remove(p)
        n = lyr.GetFeatureCount()
        lyr.CommitTransaction()
        ds = None
        if n < attendu:
            actuel = self._nombre_actuel(t)
            if actuel is not None and actuel != attendu:
                self._msg("   %s : nombre d'entités modifié côté serveur pendant le téléchargement (%d → %d)"
                          % (t["nom"], attendu, actuel))
        if n < attendu and (actuel is None or n < actuel):
            os.remove(chemin)
            raise Incomplet("téléchargement incomplet (%d / %d, %d doublon(s) écarté(s))" % (n, attendu, doublons))
        self._installer(chemin, cible, t["couche"])
        return n, doublons

    def _nombre_actuel(self, t):
        if est_decoupage(t["conn"]):
            try:
                return self._hits(t["conn"], t["bbox"])
            except Exception:
                return None
        try:
            d = json.loads(http_get_bytes(url_page(t["conn"], t["bbox"], 0, 1), timeout_ms=60000)
                           .decode("utf-8", "replace"))
            return int(d["numberMatched"])
        except Exception:
            return None

    @staticmethod
    def _installer(chemin, cible, couche):
        """Fichier provisoire complet → cible. Mode test (cible présente) : fichier remplacé ; s'il est verrouillé
        (ouvert dans QGIS, synchronisation OneDrive), la couche est remplacée à l'intérieur, comme l'extracteur."""
        from osgeo import ogr
        try:
            os.replace(chemin, cible)
            return
        except OSError:
            if not os.path.exists(cible):
                raise
        src = ogr.Open(chemin)
        dst = ogr.Open(cible, 1)
        for i in range(dst.GetLayerCount()):
            if dst.GetLayerByIndex(i).GetName() == couche:
                dst.DeleteLayer(i)
                break
        dst.CopyLayer(src.GetLayerByName(couche), couche, ["GEOMETRY_NAME=geom", "FID=fid"])
        src = dst = None
        os.remove(chemin)

    # ------------------------------------------------------------------ tâche
    def run(self):
        """Sources téléchargées SOURCES_PARALLELE à la fois (0.6.12), dans l'ordre de la liste."""
        self.debut = time.time()
        try:
            en_parallele(self._source, self.travaux, n=SOURCES_PARALLELE)
        finally:
            self.journaliser()
            self.ecrire_trace()
        return all(r["ok"] for r in self.resultats) and len(self.resultats) == len(self.travaux)

    def _source(self, t):
        if self.isCanceled():
            return
        debut = time.time()
        res = {"nom": t["nom"], "ok": False, "n": 0, "attendu": None, "erreur": None, "km": t["km"]}
        dossier = tempfile.mkdtemp(prefix="epes_wfs_")
        try:
            decoupe = est_decoupage(t["conn"])
            for essai in range(ESSAIS):
                try:
                    champs, geom = schema_xsd(t["conn"]) if decoupe else schema(t["conn"])
                    break
                except Exception as e:
                    if essai == ESSAIS - 1 or self.isCanceled():
                        raise IOError("description de la couche (DescribeFeatureType) impossible : %s" % e)
                    time.sleep(PAUSES[min(essai, len(PAUSES) - 1)])
            garder = {x.lower() for x in champs_conn(t["conn"])}
            if garder and not decoupe and geom[0]:
                # 0.6.12 : seuls les champs gardés sont demandés (noms exacts du serveur) + la géométrie
                noms = [n for n, _ in champs if n.lower() in garder]
                if noms:
                    t = dict(t, conn=dict(t["conn"], _propertyname=",".join(noms + [geom[0]])))
                    self._msg("   %s : %d champ(s) demandé(s) sur %d (Listing › champs)" % (t["nom"], len(noms), len(champs)))
            attendu, pages = self._telecharger_decoupe(t, dossier) if decoupe else self._telecharger(t, dossier)
            res["attendu"] = attendu
            if attendu == 0:
                res["ok"], res["vide"] = True, True
            elif decoupe:
                geom = (geom[0], self._type_geom(pages))
                res["n"], doublons = self._ecrire(t, champs, geom, pages, attendu)
                res["ok"] = True
            else:
                try:
                    res["n"], doublons = self._ecrire(t, champs, geom, pages, attendu)
                except Incomplet as e:
                    # ordre des pages instable côté serveur : un nouvel essai, trié sur un identifiant
                    tri = next((n for n, _ in champs if n in ("cleabs", "gid", "id")), None)
                    if not tri or self.isCanceled():
                        raise
                    self._msg("   %s : %s → nouvel essai trié sur « %s »" % (t["nom"], e, tri))
                    shutil.rmtree(dossier, ignore_errors=True)
                    dossier = tempfile.mkdtemp(prefix="epes_wfs_")
                    attendu, pages = self._telecharger(t, dossier, tri)
                    res["attendu"] = attendu
                    res["n"], doublons = self._ecrire(t, champs, geom, pages, attendu)
                res["ok"] = True
        except Exception as e:
            res["erreur"] = "annulé" if self.isCanceled() else str(e)
        finally:
            shutil.rmtree(dossier, ignore_errors=True)
        res["duree"] = time.time() - debut
        with self.verrou:
            self.resultats.append(res)
            fait = len(self.resultats)
        if res["ok"]:
            self._msg("✓ %s : %d entité(s) en %s%s" % (t["nom"], res["n"], duree(res["duree"]), self._resume(t))
                      if not res.get("vide") else "— %s : aucune entité sur l'emprise" % t["nom"])
        else:
            self._msg("✗ %s : %s%s" % (t["nom"], res["erreur"], self._resume(t)))
        self.setProgress(100.0 * fait / len(self.travaux))

    def _resume(self, t):
        """« (12 requêtes, 3,4 Mo, médiane 1,8 s, max 4,2 s, 1 nouvel essai) »."""
        st = self.stats.get(t["nom"]) or self.stats.get(t["conn"]["typename"])
        if not st or not st["durees"]:
            return ""
        ds = sorted(st["durees"])
        return " (%d requête(s), %.1f Mo, médiane %.1f s, max %.1f s%s)" % (
            len(ds), st["octets"] / 1e6, ds[len(ds) // 2], ds[-1],
            ", %d nouvel(s) essai(s)" % st["echecs"] if st["echecs"] else "")

    def ecrire_trace(self):
        """4-DATA VECTEUR/EpesTelechargementsDetail.log : une ligne par requête (diagnostic des lenteurs)."""
        if not self.trace:
            return
        try:
            chemin = os.path.join(self.racine, "4-DATA VECTEUR", "EpesTelechargementsDetail.log")
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "a", encoding="utf-8") as f:
                f.write("=== %s — WFS par pages ou par emprises, %d source(s), %s au total ===\n"
                        % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), len(self.travaux),
                           duree(time.time() - self.debut)))
                f.write("\n".join(self.trace) + "\n\n")
        except Exception:
            pass

    def journaliser(self):
        """Même format que le journal de l'extracteur (lu par « Relancer les téléchargements manquants »)."""
        if not self.resultats:
            return
        user = (QgsExpressionContextUtils.globalScope().variable("user_full_name")
                or os.environ.get("USERNAME", "inconnu"))
        par_km = {}
        for r in self.resultats:
            par_km.setdefault(r["km"], []).append(r)
        chemin = os.path.join(self.racine, "4-DATA VECTEUR", "EpesDataExtractorLogs.log")
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "a", encoding="utf-8") as f:
            for km, rs in par_km.items():
                lignes = ["=== EpesDataExtractor — %s ===" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                          "Utilisateur : %s" % user, "Buffer : %.1f km" % km, "",
                          "Couches vecteur (WFS par pages ou par emprises, plugin EPES) :"]
                for r in rs:
                    if not r["ok"]:
                        lignes.append("  ✗ %s — ERREUR : %s" % (r["nom"], r["erreur"]))
                    elif r.get("vide"):
                        lignes.append("  — %s (ignoré)" % r["nom"])
                    else:
                        lignes.append("  ✓ %s : %d entité(s)" % (r["nom"], r["n"]))
                f.write("\n".join(lignes) + "\n\n")


def duree(s):
    return "%d s" % round(s) if s < 90 else "%d min %02d s" % (s // 60, round(s % 60))
