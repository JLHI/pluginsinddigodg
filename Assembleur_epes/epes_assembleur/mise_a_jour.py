# -*- coding: utf-8 -*-
"""« Mettre à jour les calculs » sur le projet de mission ouvert (ex. une fois l'AEPE dessinée).

Ne réécrit aucun fichier : les points haut et bas sont écrits dans un NOUVEAU fichier daté et la
couche y est rebranchée (style conservé) ; l'ancien fichier reste dans le dossier.
"""
import datetime
import json
import os

from qgis.core import QgsExpressionContextUtils, QgsGeometry, QgsProject

from . import calculs as ca

DOSSIER_MODELES = os.path.join(os.path.dirname(__file__), "modeles")


def mettre_a_jour_calculs(projet=None):
    p = projet or QgsProject.instance()
    sc = QgsExpressionContextUtils.projectScope(p)
    modele = sc.variable("epes_modele")
    if not modele:
        return False, ["Ce projet n'a pas été créé par le plugin EPES (variable @epes_modele absente)."]
    dc = os.path.join(DOSSIER_MODELES, str(modele))
    chemin_cfg = os.path.join(dc, "calculs.json")
    if not os.path.exists(chemin_cfg):
        return False, ["Pas de calculs déclarés pour le modèle %s." % modele]
    with open(chemin_cfg, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(dc, "projet.json"), encoding="utf-8") as f:
        conf = json.load(f)
    if not p.fileName():
        return False, ["Enregistrez d'abord le projet."]
    racine = os.path.dirname(p.absoluteFilePath())
    for _ in conf.get("dossier_projet", "").strip("/").split("/"):
        racine = os.path.dirname(racine)

    couches = {l.customProperty("epes_cle"): l for l in p.mapLayers().values() if l.customProperty("epes_cle")}
    msgs = []
    rel = couches.get(cfg.get("relief", {}).get("cle"))
    if rel is None:
        return False, ["Relief (MNT) absent du projet : calculs impossibles."]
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
    vmin, vmax, pmin, pmax = ca.extremes_raster(rel.source(), geom)
    msgs.append("Emprise des calculs : %s" % lib)
    if prov:
        msgs.append("ATTENTION : l'AEPE n'est pas dessinée, l'emprise reste provisoire.")
    if ca.appliquer_bornes_relief(rel, vmin, vmax):
        msgs.append("Relief recalé : %d à %d m" % (round(vmin), round(vmax)))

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
        msgs.append("Couche « points haut et bas » absente du projet : recréez le projet pour l'ajouter.")

    # villes traversées par au moins 4 branches et temps d'accès à la ZIP (dépendent de l'emprise d'étude)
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
        eti, villes = rs.calcul_complet(routes, couches.get(n.get("chefs_lieux")), couches.get(n.get("communes")),
                                        geom, z, racine, rcfg, p, msgs.append, nouveau)
        nd.setDataSource(nouveau, nd.name(), "ogr")
        QgsExpressionContextUtils.setProjectVariable(p, "epes_routes_eti", "|" + "|".join(eti) + "|")
        msgs.append("Villes et temps d'accès : nouveau fichier %s (l'ancien est conservé)" % os.path.basename(nouveau))
    elif rcfg and nd is None:
        msgs.append("Couche des villes (nœuds routiers) absente du projet : recréez le projet pour l'ajouter.")

    # statistiques par aire d'étude (ZVI, monuments historiques, sites) : nouveau fichier daté
    scfg = cfg.get("stats_aires")
    stl = couches.get(scfg["cle"]) if scfg else None
    if scfg and stl is not None:
        from . import statistiques as st
        A = st.aires_l93(couches.get(e.get("cle_aires")), e.get("champ", "ae"), p) if couches.get(e.get("cle_aires")) else {}
        if A:
            L = st.calculer(A, zvi=couches.get((scfg.get("zvi") or {}).get("cle")), mh=couches.get((scfg.get("mh") or {}).get("cle")),
                            sites=couches.get((scfg.get("sites") or {}).get("cle")), cfg=scfg, projet=p)
            base = os.path.splitext(os.path.normpath(os.path.join(racine, scfg["vers"])))[0]
            nouveau = "%s_%s.gpkg" % (base, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
            st.ecrire(L, nouveau, "AEPE", p)
            stl.setDataSource(nouveau + "|layername=stats_aires", stl.name(), "ogr")
            msgs.append("Statistiques par aire : %s (nouveau fichier %s, l'ancien est conservé)"
                        % (st.resume(L), os.path.basename(nouveau)))
        else:
            msgs.append("Statistiques par aire non calculées : aires d'étude non dessinées.")
    elif scfg:
        msgs.append("Couche « statistiques par aire » absente du projet : recréez le projet pour l'ajouter.")

    QgsExpressionContextUtils.setProjectVariable(p, "epes_emprise_calculs", lib)
    QgsExpressionContextUtils.setProjectVariable(p, "epes_emprise_provisoire", "1" if prov else "0")
    p.setDirty(True)
    msgs.append("Pensez à enregistrer le projet. Les emprises des cartes suivent l'AEPE automatiquement.")
    return True, msgs
