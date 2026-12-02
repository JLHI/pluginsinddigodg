# -*- coding: utf-8 -*-
"""
Analyse du réseau routier (BD TOPO) pour la carte « Parcourir » :
- carrefours majeurs : nœuds d'au moins 4 branches du réseau retenu, ronds-points regroupés en un point ;
- tronçons à étiqueter : un tronçon par itinéraire numéroté entre deux carrefours majeurs ; couche
  « Étiquettes de routes » (une ligne par tronçon, étiquette au milieu, doublons rapprochés masqués) ;
- villes-carrefours : les n carrefours les plus importants de l'emprise d'étude (un par commune), classés
  selon la hiérarchie des routes qui s'y croisent (voir carrefours_hierarchises), et distance / temps
  jusqu'à la ZIP (arrivée au premier contact avec le contour de la ZIP), calcul local sans API, sur toutes les routes
  carrossables (option trajets_toutes_routes), vitesses moyennes BD TOPO.

Réseau retenu (décision du 23/11/2026) :
  importance <= 3 ET nature hors ('Sentier', 'Piste cyclable', 'Chemin', 'Escalier').
Limite connue : le sens de circulation n'est pas pris en compte (tronçons parcourus dans les deux sens).
"""
import re
from collections import defaultdict

from qgis.analysis import (
    QgsGraphAnalyzer, QgsGraphBuilder, QgsNetworkDistanceStrategy, QgsNetworkSpeedStrategy,
    QgsVectorLayerDirector,
)
from qgis.core import (
    QgsFeature, QgsFeatureRequest, QgsField, QgsGeometry, QgsPointXY, QgsRectangle, QgsSpatialIndex,
    QgsVectorLayer, QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

EXCLUS = ("Sentier", "Piste cyclable", "Chemin", "Escalier")
FILTRE = ("to_int(\"importance\") <= 3 AND \"nature\" NOT IN (%s)" % ", ".join("'%s'" % n for n in EXCLUS))
# trajets : toutes les routes carrossables, sinon la ZIP (en zone rurale) n'est souvent touchée par aucune
# route d'importance <= 3 ; les carrefours et les étiquettes restent sur le réseau retenu
FILTRE_TRAJETS = "\"nature\" NOT IN (%s)" % ", ".join("'%s'" % n for n in EXCLUS)
VITESSE_DEFAUT = 50.0
# hiérarchie des carrefours : poids d'une route numérotée selon son importance BD TOPO
POIDS_IMPORTANCE = {1: 4, 2: 2, 3: 1}
_SUFFIXE = re.compile(r"^(.*\d)E\d+$")        # D948E721 (bretelle, antenne) -> D948


def _parties(g):
    if g.isMultipart():
        return g.asMultiPolyline()
    return [g.asPolyline()]


def _cle(p):
    return (round(p.x(), 1), round(p.y(), 1))


def _entier(v):
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return None


def reseau_retenu(routes, rect=None, filtre=None):
    """Copie en mémoire (L93) des tronçons du réseau retenu, avec cleabs, nature, numéro et vitesse."""
    req = QgsFeatureRequest().setFilterExpression(filtre or FILTRE)
    if rect is not None:
        req.setFilterRect(rect)
    mem = QgsVectorLayer("MultiLineString?crs=%s" % routes.crs().authid(), "reseau", "memory")
    mem.dataProvider().addAttributes([QgsField("cleabs", QVariant.String), QgsField("nature", QVariant.String),
                                      QgsField("numero", QVariant.String), QgsField("vitesse", QVariant.Double),
                                      QgsField("importance", QVariant.Int)])
    mem.updateFields()
    champs = routes.fields().names()
    feats = []
    for f in routes.getFeatures(req):
        if not f.hasGeometry():
            continue
        g = QgsFeature(mem.fields())
        v = f["vitesse_moyenne_vl"] if "vitesse_moyenne_vl" in champs else None
        g.setAttributes([f["cleabs"] if "cleabs" in champs else str(f.id()), f["nature"],
                         f["cpx_numero"] if "cpx_numero" in champs else None,
                         float(v) if v not in (None, "") and str(v) != "NULL" else VITESSE_DEFAUT,
                         _entier(f["importance"]) if "importance" in champs else None])
        geom = QgsGeometry(f.geometry())
        geom.convertToMultiType()
        g.setGeometry(geom)
        feats.append(g)
    mem.dataProvider().addFeatures(feats)
    return mem


def carrefours(reseau, min_branches=4):
    """Liste de dict {point, branches, noeuds} ; les ronds-points sont regroupés en un seul nœud."""
    parent = {}

    def trouve(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def unit(a, b):
        ra, rb = trouve(a), trouve(b)
        if ra != rb:
            parent[ra] = rb

    extremites = []                      # (clé nœud, est rond-point)
    for f in reseau.getFeatures():
        rp = f["nature"] == "Rond-point"
        for part in _parties(f.geometry()):
            if len(part) < 2:
                continue
            a, b = _cle(part[0]), _cle(part[-1])
            trouve(a), trouve(b)
            if rp:
                unit(a, b)               # tout l'anneau devient un seul nœud
            else:
                extremites.append(a)
                extremites.append(b)
    degre = defaultdict(int)
    membres = defaultdict(set)
    for k in parent:
        membres[trouve(k)].add(k)
    for k in extremites:
        degre[trouve(k)] += 1
    res = []
    for r, d in degre.items():
        if d >= min_branches:
            pts = membres[r]
            x = sum(p[0] for p in pts) / len(pts)
            y = sum(p[1] for p in pts) / len(pts)
            res.append({"point": QgsPointXY(x, y), "branches": d, "noeuds": pts})
    return res


def _numeros(v):
    """Numéros de route normalisés (D948E721 -> D948 ; valeurs multiples séparées par / ; ,)."""
    if v in (None, "") or str(v) == "NULL":
        return []
    res = []
    for n in re.split(r"[/;,]", str(v)):
        n = n.strip().upper().replace(" ", "")
        if n:
            m = _SUFFIXE.match(n)
            res.append(m.group(1) if m else n)
    return res


def carrefours_hierarchises(reseau, rayon=400.0, min_branches=3, poids=None):
    """Carrefours entre au moins deux routes numérotées, classés par importance.
    - ronds-points regroupés en un nœud ; nœuds distants de moins de `rayon` m regroupés (échangeurs à
      bretelles, carrefours décalés) ;
    - score = somme, sur les routes numérotées distinctes qui se croisent, du poids de leur importance
      (POIDS_IMPORTANCE : 1 -> 4, 2 -> 2, 3 -> 1) : deux routes rouges (2 + 2) passent devant trois jaunes (1 + 1 + 1).
    Retourne une liste de dict {point, branches, routes {numéro: importance}, score}."""
    poids = poids or POIDS_IMPORTANCE
    parent = {}

    def trouve(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    extremites = []                      # (clé, importance, numéros)
    for f in reseau.getFeatures():
        rp = f["nature"] == "Rond-point"
        imp = _entier(f["importance"]) if "importance" in reseau.fields().names() else None
        nums = _numeros(f["numero"])
        for part in _parties(f.geometry()):
            if len(part) < 2:
                continue
            a, b = _cle(part[0]), _cle(part[-1])
            trouve(a), trouve(b)
            if rp:
                ra, rb = trouve(a), trouve(b)
                if ra != rb:
                    parent[ra] = rb
            else:
                extremites += [(a, imp, nums), (b, imp, nums)]
    membres = defaultdict(set)
    for k in parent:
        membres[trouve(k)].add(k)
    branches = defaultdict(int)
    routes = defaultdict(dict)
    for k, imp, nums in extremites:
        r = trouve(k)
        branches[r] += 1
        for n in nums:
            routes[r][n] = min(routes[r].get(n, 9), imp or 9)
    noeuds = []
    for r, d in branches.items():
        if d >= min_branches and len(routes[r]) >= 2:
            pts = membres[r]
            noeuds.append({"point": QgsPointXY(sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)),
                           "branches": d, "routes": dict(routes[r])})
    # regroupement des nœuds proches
    idx = QgsSpatialIndex()
    for i, n in enumerate(noeuds):
        f = QgsFeature(i)
        f.setGeometry(QgsGeometry.fromPointXY(n["point"]))
        idx.addFeature(f)
    groupe = list(range(len(noeuds)))

    def tg(i):
        while groupe[i] != i:
            groupe[i] = groupe[groupe[i]]
            i = groupe[i]
        return i

    for i, n in enumerate(noeuds):
        p = n["point"]
        for j in idx.intersects(QgsRectangle(p.x() - rayon, p.y() - rayon, p.x() + rayon, p.y() + rayon)):
            if j != i and noeuds[j]["point"].distance(p) <= rayon:
                a, b = tg(i), tg(j)
                if a != b:
                    groupe[a] = b
    paquets = defaultdict(list)
    for i in range(len(noeuds)):
        paquets[tg(i)].append(noeuds[i])
    res = []
    for lst in paquets.values():
        rts = {}
        for n in lst:
            for num, imp in n["routes"].items():
                rts[num] = min(rts.get(num, 9), imp)
        # point affiché : le nœud du paquet où se croisent le plus de routes (puis le plus de branches)
        centre = max(lst, key=lambda n: (sum(poids.get(i, 0) for i in n["routes"].values()), n["branches"]))
        res.append({"point": centre["point"], "branches": sum(n["branches"] for n in lst), "routes": rts,
                    "score": sum(poids.get(i, 0) for i in rts.values())})
    return res


def libelle_routes(routes):
    """« D948 × D753 × D32 » : routes les plus importantes d'abord."""
    return " × ".join(n for n, _ in sorted(routes.items(), key=lambda x: (x[1], x[0])))


def _groupes(reseau, carrefours_liste, longueur_min=1000.0):
    """Tronçons : segments d'un même itinéraire numéroté, coupés aux carrefours majeurs, aux fourches et
    aux extrémités. Retourne (segments, groupes) ; segments = (cleabs, numéro, longueur, début, fin, fid)."""
    coupures = set()
    for c in carrefours_liste:
        coupures |= c["noeuds"]
    segs = []
    par_noeud = defaultdict(list)        # (numéro, nœud) -> segments
    for f in reseau.getFeatures():
        num = f["numero"]
        if not num or str(num) == "NULL":
            continue
        g = f.geometry()
        bouts = [(_cle(p[0]), _cle(p[-1])) for p in _parties(g) if len(p) >= 2]
        if not bouts:
            continue
        i = len(segs)
        segs.append((f["cleabs"], num, g.length(), bouts[0][0], bouts[-1][1], f.id()))
        for a, b in bouts:
            par_noeud[(num, a)].append(i)
            par_noeud[(num, b)].append(i)
    parent = list(range(len(segs)))

    def trouve(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for (num, noeud), lst in par_noeud.items():
        if noeud in coupures or len(lst) != 2:     # carrefour majeur, fourche ou extrémité : coupure
            continue
        ra, rb = trouve(lst[0]), trouve(lst[1])
        if ra != rb:
            parent[ra] = rb
    groupes = defaultdict(list)
    for i in range(len(segs)):
        groupes[trouve(i)].append(i)
    return segs, [lst for lst in groupes.values() if sum(segs[i][2] for i in lst) >= longueur_min]


def troncons_a_etiqueter(reseau, carrefours_liste, longueur_min=1000.0):
    """Un tronçon par itinéraire numéroté entre deux carrefours majeurs : retourne les cleabs
    du plus long segment de chaque tronçon (support de l'étiquette, champ ETI)."""
    segs, groupes = _groupes(reseau, carrefours_liste, longueur_min)
    return [segs[max(lst, key=lambda i: segs[i][2])][0] for lst in groupes]


def troncons_etiquetes(reseau, carrefours_liste, longueur_min=1000.0, ecart_min=5000.0, emprise=None):
    """Une ligne par tronçon (segments fusionnés). Doublons : pour un même numéro, un tronçon dont le milieu
    est à moins de `ecart_min` du milieu d'un tronçon plus long déjà retenu est masqué (afficher = 0).
    Avec `emprise` (aires d'étude, à défaut ZIP + périmètre, en L93) : tronçons découpés sur l'emprise, pour que
    l'étiquette tombe dans les aires d'étude ; un morceau de moins de `longueur_min` est écarté.
    Retourne une liste de dict (geom, numero, importance, longueur, afficher, motif)."""
    segs, groupes = _groupes(reseau, carrefours_liste, longueur_min)
    geo, imp = {}, {}
    for f in reseau.getFeatures():
        geo[f.id()] = f.geometry()
        imp[f.id()] = f["importance"]
    res = []
    for lst in groupes:
        g = QgsGeometry.unaryUnion([geo[segs[i][5]] for i in lst]).mergeLines()
        if emprise is not None:
            g = g.intersection(emprise)
            if g.isEmpty() or g.length() < longueur_min:
                continue
            g = g.mergeLines() if g.type() == QgsWkbTypes.LineGeometry else g
        parties = [QgsGeometry.fromPolylineXY(p) for p in _parties(g) if len(p) >= 2]
        princ = max(parties, key=lambda x: x.length()) if parties else g
        vals = [imp[segs[i][5]] for i in lst if imp[segs[i][5]] not in (None, "") and str(imp[segs[i][5]]) != "NULL"]
        res.append({"geom": g, "numero": segs[lst[0]][1], "importance": min(vals) if vals else None,
                    "longueur": round(g.length()), "milieu": princ.interpolate(princ.length() / 2.0),
                    "afficher": 1, "motif": ""})
    retenus = defaultdict(list)
    for t in sorted(res, key=lambda x: -x["longueur"]):
        proche = next((r for r in retenus[t["numero"]] if t["milieu"].distance(r["milieu"]) < ecart_min), None)
        if proche is not None:
            t["afficher"] = 0
            t["motif"] = "doublon à %d m d'un tronçon plus long" % round(t["milieu"].distance(proche["milieu"]))
        else:
            retenus[t["numero"]].append(t)
    return res


def ecrire_etiquettes(chemin, troncons, projet, crs_authid="EPSG:2154"):
    """Couche des étiquettes de routes : ligne du tronçon, numéro, importance, longueur, afficher (1/0), motif.
    Le champ « afficher » peut être modifié à la main pour montrer ou masquer une étiquette."""
    from .calculs import _ecrire
    mem = QgsVectorLayer("MultiLineString?crs=%s" % crs_authid, "etiquettes", "memory")
    mem.dataProvider().addAttributes([
        QgsField("numero", QVariant.String), QgsField("importance", QVariant.Int),
        QgsField("longueur", QVariant.Int), QgsField("afficher", QVariant.Int), QgsField("motif", QVariant.String)])
    mem.updateFields()
    feats = []
    for t in troncons:
        f = QgsFeature(mem.fields())
        g = QgsGeometry(t["geom"])
        g.convertToMultiType()
        f.setGeometry(g)
        f.setAttributes([t["numero"], t["importance"], t["longueur"], t["afficher"], t["motif"]])
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    _ecrire(mem, chemin, projet)


def villes_et_trajets(reseau, carrefours_liste, chefs_lieux, communes, emprise, zip_geom, n_villes=6, ecart_min=5000.0):
    """Villes-carrefours : parmi les carrefours hiérarchisés (carrefours_hierarchises) situés dans l'emprise
    d'étude, le plus important de chaque commune ; les n communes dont le carrefour a le plus fort score
    (à égalité : la plus peuplée), sans doublon (même croisement à moins de ecart_min m, ex. deux routes
    en tronc commun) ; distance (km) et temps (min) du trajet le plus rapide jusqu'au premier
    contact avec le contour de la ZIP. Tout est en L93."""
    noms_c = communes.fields().names()
    par_commune = {}
    for c in carrefours_liste:
        g = QgsGeometry.fromPointXY(c["point"])
        if not emprise.contains(g):
            continue
        r = QgsRectangle(c["point"].x() - 1, c["point"].y() - 1, c["point"].x() + 1, c["point"].y() + 1)
        com = next((f for f in communes.getFeatures(QgsFeatureRequest().setFilterRect(r))
                    if f.hasGeometry() and f.geometry().contains(g)), None)
        if com is None:
            continue
        cle = com["insee_com"] if "insee_com" in noms_c else com.id()
        rang = (c["score"], c["branches"])
        if cle not in par_commune or rang > par_commune[cle][0]:
            par_commune[cle] = (rang, c, com)
    candidats = []
    for cle, (_, c, com) in par_commune.items():
        nom = com["nom"] if "nom" in noms_c else None
        if not nom and chefs_lieux is not None and "insee_com" in noms_c:
            cl = next(chefs_lieux.getFeatures(QgsFeatureRequest().setFilterExpression(
                "\"insee_com\" = '%s'" % cle)), None)
            nom = cl["com_nom"] if cl is not None and "com_nom" in chefs_lieux.fields().names() else None
        pop = com["population"] if "population" in noms_c else None
        candidats.append({"nom": nom or str(cle), "population": int(pop or 0) if str(pop) != "NULL" else 0,
                          "point": c["point"], "branches": c["branches"], "score": c["score"],
                          "routes": libelle_routes(c["routes"])})
    candidats.sort(key=lambda v: (-v["score"], -v["population"], -v["branches"]))
    villes = []
    for v in candidats:                  # même croisement de routes déjà retenu à moins de ecart_min : doublon
        if any(w["routes"] == v["routes"] and w["point"].distance(v["point"]) < ecart_min for w in villes):
            continue
        villes.append(v)
        if len(villes) >= n_villes:
            break
    if not villes:
        return [], []

    # cibles : points où le réseau touche le contour de la ZIP
    contour = QgsGeometry(zip_geom).convertToType(QgsWkbTypes.LineGeometry, True) if zip_geom.type() == QgsWkbTypes.PolygonGeometry else zip_geom
    cibles, type_cible = [], "contour de la ZIP"
    for f in reseau.getFeatures(QgsFeatureRequest().setFilterRect(zip_geom.boundingBox())):
        inter = f.geometry().intersection(contour)
        if inter.isEmpty():
            continue
        for p in (inter.asMultiPoint() if inter.isMultipart() else [inter.asPoint()]) if inter.type() == QgsWkbTypes.PointGeometry else []:
            cibles.append(p)
    if not cibles:                       # aucune route retenue ne touche la ZIP : nœud le plus proche
        type_cible = "nœud du réseau le plus proche de la ZIP"
        meilleur, dmin = None, None
        for f in reseau.getFeatures():
            for part in _parties(f.geometry()):
                for p in (part[0], part[-1]):
                    d = zip_geom.distance(QgsGeometry.fromPointXY(p))
                    if dmin is None or d < dmin:
                        meilleur, dmin = p, d
        if meilleur is None:
            return villes, []
        cibles = [meilleur]

    idx_vit = reseau.fields().indexOf("vitesse")
    director = QgsVectorLayerDirector(reseau, -1, "", "", "", QgsVectorLayerDirector.DirectionBoth)
    director.addStrategy(QgsNetworkDistanceStrategy())
    director.addStrategy(QgsNetworkSpeedStrategy(idx_vit, VITESSE_DEFAUT, 1000.0 / 3600.0))
    builder = QgsGraphBuilder(reseau.crs())
    points = [v["point"] for v in villes] + cibles
    lies = director.makeGraph(builder, points)
    graphe = builder.graph()
    i_cibles = [graphe.findVertex(p) for p in lies[len(villes):]]
    trajets = []
    for v, p in zip(villes, lies[:len(villes)]):
        dep = graphe.findVertex(p)
        if zip_geom.contains(QgsGeometry.fromPointXY(v["point"])):
            v.update(distance=0.0, temps=0.0, zone_cible="dans la ZIP")
            continue
        arbre, cout = QgsGraphAnalyzer.dijkstra(graphe, dep, 1)       # critère 1 : temps (s)
        atteintes = [c for c in i_cibles if c >= 0 and arbre[c] != -1]
        if not atteintes:
            v.update(distance=None, temps=None, zone_cible="ZIP non atteinte par le réseau retenu")
            continue
        fin = min(atteintes, key=lambda c: cout[c])
        dist, chemin, k = 0.0, [], fin
        while arbre[k] != -1:
            e = graphe.edge(arbre[k])
            dist += e.cost(0).value() if hasattr(e.cost(0), "value") else e.cost(0)
            chemin.append(graphe.vertex(k).point())
            k = e.fromVertex()
        chemin.append(graphe.vertex(k).point())
        t = cout[fin]
        v.update(distance=round(dist / 1000.0, 1), temps=round(t / 60.0, 1), zone_cible=type_cible)
        trajets.append((v["nom"], QgsGeometry.fromPolylineXY(list(reversed(chemin)))))
    return villes, trajets


def ecrire_noeuds(chemin, villes, projet, crs_authid="EPSG:2154"):
    """Écrit la couche des villes-carrefours (mêmes champs que intersection_ville du projet Largeasse
    + population, branches, routes qui se croisent, score)."""
    from .calculs import _ecrire
    mem = QgsVectorLayer("Point?crs=%s" % crs_authid, "noeuds", "memory")
    mem.dataProvider().addAttributes([
        QgsField("id", QVariant.Int), QgsField("nom", QVariant.String), QgsField("distance", QVariant.Double),
        QgsField("temps", QVariant.Double), QgsField("zone_cible", QVariant.String),
        QgsField("population", QVariant.Int), QgsField("branches", QVariant.Int),
        QgsField("routes", QVariant.String), QgsField("score", QVariant.Int)])
    mem.updateFields()
    feats = []
    for i, v in enumerate(villes, 1):
        f = QgsFeature(mem.fields())
        f.setAttributes([i, v["nom"], v.get("distance"), v.get("temps"), v.get("zone_cible"),
                         v["population"], v["branches"], v.get("routes"), v.get("score")])
        f.setGeometry(QgsGeometry.fromPointXY(v["point"]))
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    _ecrire(mem, chemin, projet)


def ecrire_controle(chemin, geoms_attrs, type_geom, champs, projet):
    """Fichiers de contrôle (carrefours, trajets) : non chargés dans le projet."""
    from .calculs import _ecrire
    mem = QgsVectorLayer("%s?crs=EPSG:2154" % type_geom, "controle", "memory")
    mem.dataProvider().addAttributes([QgsField(n, t) for n, t in champs])
    mem.updateFields()
    feats = []
    for g, attrs in geoms_attrs:
        f = QgsFeature(mem.fields())
        f.setAttributes(attrs)
        f.setGeometry(g)
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    _ecrire(mem, chemin, projet)


def calcul_complet(routes, chefs_lieux, communes, emprise, zip_geom, racine, cfg, projet, journal, dest_noeuds=None,
                   dest_etiquettes=None):
    """Réseau retenu, carrefours, tronçons à étiqueter, villes et trajets.
    Retourne (cleabs à étiqueter, villes, tronçons étiquetés)."""
    import os
    rect = emprise.boundingBox()
    rect.combineExtentWith(zip_geom.boundingBox())
    rect.grow(5000)
    reseau = reseau_retenu(routes, None)            # tout le réseau téléchargé
    carr = carrefours(reseau, cfg.get("branches_min", 4))
    journal("Réseau retenu : %d tronçons, %d carrefours d'au moins %d branches"
            % (reseau.featureCount(), len(carr), cfg.get("branches_min", 4)))
    eti = troncons_a_etiqueter(reseau, carr, cfg.get("longueur_min_etiquette_m", 1000))
    journal("Étiquettes de routes : %d tronçons entre carrefours majeurs" % len(eti))
    ce = cfg.get("etiquettes", {})
    troncons = troncons_etiquetes(reseau, carr, ce.get("longueur_min_m", cfg.get("longueur_min_etiquette_m", 1000)),
                                  ce.get("ecart_min_m", 5000), emprise)
    n_aff = sum(t["afficher"] for t in troncons)
    journal("Étiquettes de routes : %d affichées, %d doublons masqués (écart minimal %d m entre deux étiquettes "
            "d'une même route)" % (n_aff, len(troncons) - n_aff, ce.get("ecart_min_m", 5000)))
    if dest_etiquettes:
        ecrire_etiquettes(dest_etiquettes, troncons, projet)
    villes, trajets = [], []
    if chefs_lieux is not None and communes is not None:
        trajets_net = reseau_retenu(routes, None, FILTRE_TRAJETS if cfg.get("trajets_toutes_routes", True) else FILTRE)
        nc = cfg.get("noeuds", {})
        hier = carrefours_hierarchises(reseau, nc.get("rayon_regroupement_m", 400.0), nc.get("branches_min", 3),
                                       {int(k): v for k, v in nc["poids_importance"].items()}
                                       if nc.get("poids_importance") else None)
        villes, trajets = villes_et_trajets(trajets_net, hier, chefs_lieux, communes, emprise, zip_geom,
                                           nc.get("n_villes", cfg.get("n_villes", 6)), nc.get("ecart_min_m", 5000.0))
        if dest_noeuds:
            ecrire_noeuds(dest_noeuds, villes, projet)
        for v in villes:
            journal("   %s – %s (score %d, %d hab.) : %s km, %s min"
                    % (v["nom"], v["routes"], v["score"], v["population"], v.get("distance"), v.get("temps")))
    if cfg.get("controle_carrefours"):
        ecrire_controle(os.path.join(racine, cfg["controle_carrefours"]),
                        [(QgsGeometry.fromPointXY(c["point"]), [c["branches"]]) for c in carr],
                        "Point", [("branches", QVariant.Int)], projet)
    if cfg.get("controle_trajets") and trajets:
        ecrire_controle(os.path.join(racine, cfg["controle_trajets"]),
                        [(g, [n]) for n, g in trajets], "LineString", [("ville", QVariant.String)], projet)
    return eti, villes, troncons
