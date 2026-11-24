# -*- coding: utf-8 -*-
"""
Statistiques par aire d'étude (cartes 2-3-06 Transmettre et 2-3-07 Visibilités potentielles).

Une seule table, sans géométrie, une ligne par aire et par indicateur :
    ae, indicateur, categorie, nombre, total, part, part_classes, emprise, calcule_le
indicateurs :
    zvi        part = % de la surface de l'aire en ZVI (filtre de la ZVI, ex. "RESULT" > 0)
    mh         nombre de monuments historiques dans l'aire, part_classes = % classés
    mh_type    par catégorie (« architecture religieuse »…) : nombre, part du total, part classés
    sites      nombre de sites classés ou inscrits recoupant l'aire, part_classes = % classés
Les aires sont entières (AEPE contient AEPR, qui contient AEPI). Calcul refait à la création et par
« Recalculer avec les aires d'étude » (nouveau fichier daté, l'ancien est conservé).
"""
import datetime
import os

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsFeatureRequest, QgsField,
    QgsGeometry, QgsProject, QgsVectorFileWriter, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

L93 = QgsCoordinateReferenceSystem("EPSG:2154")
AIRES = ("AEPE", "AEPR", "AEPI")


def _champ(lyr, nom):
    i = lyr.fields().lookupField(nom)
    return lyr.fields().at(i).name() if i >= 0 else None


def aires_l93(couche_aires, champ="ae", projet=None):
    p = projet or QgsProject.instance()
    tr = QgsCoordinateTransform(couche_aires.crs(), L93, p)
    res = {}
    for a in AIRES:
        req = QgsFeatureRequest().setFilterExpression('"%s" = \'%s\'' % (champ, a))
        geoms = [f.geometry() for f in couche_aires.getFeatures(req) if f.hasGeometry()]
        if geoms:
            g = QgsGeometry.unaryUnion(geoms)
            g.transform(tr)
            res[a] = g
    return res


def _geoms(lyr, projet, filtre=None, rect_l93=None):
    """Itère (feature, géométrie L93) ; limite la lecture à l'emprise utile."""
    tr = QgsCoordinateTransform(lyr.crs(), L93, projet)
    req = QgsFeatureRequest()
    if filtre:
        req.setFilterExpression(filtre)
    if rect_l93 is not None:
        req.setFilterRect(QgsCoordinateTransform(L93, lyr.crs(), projet).transformBoundingBox(rect_l93))
    for f in lyr.getFeatures(req):
        if f.hasGeometry():
            g = QgsGeometry(f.geometry())
            g.transform(tr)
            yield f, g


def calculer(aires, zvi=None, mh=None, sites=None, cfg=None, projet=None):
    """aires : {ae: géométrie L93}. Retourne la liste des lignes (dict)."""
    p = projet or QgsProject.instance()
    cfg = cfg or {}
    lignes = []
    if not aires:
        return lignes
    rect = QgsGeometry.unaryUnion(list(aires.values())).boundingBox()
    # --- ZVI : somme des intersections (classes de ZVI disjointes, comme l'expression d'origine)
    if zvi is not None:
        zf = (cfg.get("zvi") or {}).get("filtre", '"RESULT" > 0')
        morceaux = [g for _, g in _geoms(zvi, p, zf, rect)]
        for a, ga in aires.items():
            surf = sum(ga.intersection(g).area() for g in morceaux if g.intersects(ga))
            lignes.append({"ae": a, "indicateur": "zvi", "categorie": "", "nombre": None, "total": None,
                           "part": round(100.0 * surf / ga.area(), 2) if ga.area() else None, "part_classes": None})
    # --- monuments historiques (points ou polygones : centroïde)
    if mh is not None:
        c_cat = _champ(mh, (cfg.get("mh") or {}).get("champ_categorie", "categorie"))
        c_leg = _champ(mh, (cfg.get("mh") or {}).get("champ_protection", "legende"))
        classes = [v.lower() for v in (cfg.get("mh") or {}).get("valeurs_classe", ["classé"])]
        objets = [(f, g.centroid()) for f, g in _geoms(mh, p, None, rect)]
        for a, ga in aires.items():
            dedans = [f for f, c in objets if ga.contains(c)]
            n = len(dedans)
            est_classe = lambda f: c_leg and str(f[c_leg] or "").strip().lower() in classes
            ncl = sum(1 for f in dedans if est_classe(f))
            lignes.append({"ae": a, "indicateur": "mh", "categorie": "", "nombre": n, "total": n,
                           "part": 100.0 if n else None, "part_classes": round(100.0 * ncl / n, 1) if n else None})
            cats = {}
            for f in dedans:
                k = str(f[c_cat]).strip().lower() if c_cat and f[c_cat] else ""
                cats.setdefault(k, []).append(f)
            for k, fs in sorted(cats.items()):
                kc = sum(1 for f in fs if est_classe(f))
                lignes.append({"ae": a, "indicateur": "mh_type", "categorie": k, "nombre": len(fs), "total": n,
                               "part": round(100.0 * len(fs) / n, 1), "part_classes": round(100.0 * kc / len(fs), 1)})
    # --- sites classés et inscrits (recoupant l'aire)
    if sites is not None:
        c_crit = _champ(sites, (cfg.get("sites") or {}).get("champ", "critere_cl"))
        v_cl = (cfg.get("sites") or {}).get("valeur_classe", "Classé").lower()
        objets = list(_geoms(sites, p, None, rect))
        for a, ga in aires.items():
            dedans = [f for f, g in objets if g.intersects(ga)]
            n = len(dedans)
            ncl = sum(1 for f in dedans if c_crit and str(f[c_crit] or "").strip().lower() == v_cl)
            lignes.append({"ae": a, "indicateur": "sites", "categorie": "", "nombre": n, "total": n,
                           "part": 100.0 if n else None, "part_classes": round(100.0 * ncl / n, 1) if n else None})
    return lignes


def ecrire(lignes, vers, emprise="AEPE", projet=None):
    p = projet or QgsProject.instance()
    mem = QgsVectorLayer("None", "stats_aires", "memory")
    mem.dataProvider().addAttributes([
        QgsField("ae", QVariant.String), QgsField("indicateur", QVariant.String), QgsField("categorie", QVariant.String),
        QgsField("nombre", QVariant.Int), QgsField("total", QVariant.Int), QgsField("part", QVariant.Double),
        QgsField("part_classes", QVariant.Double), QgsField("emprise", QVariant.String), QgsField("calcule_le", QVariant.String)])
    mem.updateFields()
    quand = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    feats = []
    for l in lignes:
        f = QgsFeature(mem.fields())
        f.setAttributes([l["ae"], l["indicateur"], l["categorie"], l["nombre"], l["total"], l["part"],
                         l["part_classes"], emprise, quand])
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    os.makedirs(os.path.dirname(vers), exist_ok=True)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "stats_aires"
    if os.path.exists(vers):
        opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    res = QgsVectorFileWriter.writeAsVectorFormatV3(mem, vers, p.transformContext(), opts)
    if res[0] != QgsVectorFileWriter.NoError:
        raise IOError("écriture impossible : %s" % res[1])
    return len(feats)


def resume(lignes):
    z = {l["ae"]: l["part"] for l in lignes if l["indicateur"] == "zvi"}
    m = {l["ae"]: l["nombre"] for l in lignes if l["indicateur"] == "mh"}
    s = {l["ae"]: l["nombre"] for l in lignes if l["indicateur"] == "sites"}
    out = []
    if z:
        out.append("ZVI : " + ", ".join("%s %s %%" % (a, z[a]) for a in AIRES if a in z))
    if m:
        out.append("MH : " + ", ".join("%s %s" % (a, m[a]) for a in AIRES if a in m))
    if s:
        out.append("Sites classés/inscrits : " + ", ".join("%s %s" % (a, s[a]) for a in AIRES if a in s))
    return " ; ".join(out)
