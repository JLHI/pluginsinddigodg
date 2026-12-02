# -*- coding: utf-8 -*-
"""
Compléter les données sur l'emprise de l'AEPE (plugin 0.6.1).

Cas d'usage : les données ont été téléchargées sur ZIP + périmètre (ex. 20 km) ; une fois l'AEPE dessinée par le
consultant, les cartes (calées sur l'AEPE + marge, au format du cadre) débordent de la zone téléchargée. Les données
sont alors téléchargées à nouveau sur l'EMPRISE DE L'AEPE, sans recréer ni fermer le projet.

Emprise de téléchargement = rectangle englobant l'AEPE et les cartes principales des mises en page du projet (hors
gabarits GALET et atlas : leur emprise suit l'AEPE + la marge des cartes, au format du cadre), + 0,5 km (minimum de
l'extracteur).

Données concernées : celles que le plugin télécharge pour les cartes du projet (sources de l'extracteur et des
modèles, hors tables sans géométrie et hors données propres à l'EIE, plafonnées autour de la ZIP) :
  - absentes du dossier de mission : téléchargées ;
  - présentes mais ne couvrant pas toute l'emprise (étendue du fichier) : téléchargées à nouveau, la couche est
    remplacée À L'INTÉRIEUR du GeoPackage (le projet reste ouvert) ; un raster est mis de côté (.ancien_<date>) et
    remis en place si le nouveau téléchargement échoue ;
  - présentes et couvrant déjà l'emprise (étendue du fichier, ou déjà téléchargées sur une emprise d'AEPE qui la
    contient : variable de projet @epes_emprises_aepe) : conservées.
Données « à décocher » du modèle (extraction.json › a_decocher, ex. RGE ALTI 5 m du Paysage éolien) : exclues.
Jamais touchées : couche de travail du consultant, ZVI WindPRO, données déposées à la main (hors extracteur).
Ensuite : couches rechargées, dérivations refaites (MH en points…), « Recalculer avec les aires d'étude ».
"""
import os
import tempfile

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsExpressionContextUtils, QgsFeature, QgsFields,
    QgsGeometry, QgsLayoutItemMap, QgsProject, QgsRasterLayer, QgsRectangle, QgsVectorFileWriter, QgsVectorLayer,
    QgsWkbTypes,
)

L93 = QgsCoordinateReferenceSystem("EPSG:2154")
MARGE_KM = 0.5          # minimum accepté par l'extracteur (extraction.DISTANCE_MIN_KM)


def aepe(projet, couches, cfg):
    """Géométrie de l'AEPE en L93 (union des entités ae = 'AEPE'), ou None si elle n'est pas dessinée."""
    from .calculs import emprise_etude
    e = (cfg or {}).get("emprise", {})
    aires = couches.get(e.get("cle_aires"))
    if aires is None:
        return None
    g, _, provisoire = emprise_etude(projet, aires, None, None, 0, e.get("champ", "ae"), e.get("valeur", "AEPE"))
    return None if (g is None or provisoire or g.isEmpty()) else g


def emprise_cartes(projet, geom_aepe):
    """Rectangle L93 englobant l'AEPE et les cartes principales des mises en page (hors GALET et atlas)."""
    rect = QgsRectangle(geom_aepe.boundingBox())
    vers_l93 = QgsCoordinateTransform(projet.crs(), L93, projet) if projet.crs() != L93 else None
    for lay in projet.layoutManager().printLayouts():
        if lay.name().startswith("00 - "):
            continue
        for it in lay.items():
            if isinstance(it, QgsLayoutItemMap) and it.id() == "ENCART CARTO PRINCIPAL" and not it.atlasDriven():
                it.refreshDataDefinedProperty()
                e = QgsRectangle(it.extent())
                if vers_l93 is not None:
                    e = vers_l93.transformBoundingBox(e)
                rect.combineExtentWith(e)
    return rect


def polygone_temporaire(rect):
    """GeoPackage temporaire contenant le rectangle (L93) : entrée de l'extracteur à la place de la ZIP."""
    d = tempfile.mkdtemp(prefix="epes_emprise_aepe_")
    chemin = os.path.join(d, "emprise_aepe.gpkg")
    lyr = QgsVectorLayer("Polygon?crs=EPSG:2154", "emprise_aepe", "memory")
    f = QgsFeature(QgsFields())
    f.setGeometry(QgsGeometry.fromRect(rect))
    lyr.dataProvider().addFeatures([f])
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "emprise_aepe"
    res = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, chemin, QgsProject.instance().transformContext(), opts)
    if res[0] != QgsVectorFileWriter.NoError:
        raise RuntimeError("emprise temporaire non écrite : %s" % res[1])
    return chemin


def etendue_fichier(cible, nomenclature):
    """Étendue (L93) des données d'un fichier téléchargé, ou None si illisible."""
    if cible.lower().endswith(".tif"):
        l = QgsRasterLayer(cible, "x", "gdal")
    else:
        l = QgsVectorLayer("%s|layername=%s" % (cible, nomenclature), "x", "ogr")
        if not l.isValid():
            l = QgsVectorLayer(cible, "x", "ogr")
    if not l.isValid():
        return None
    e = l.extent()
    if l.crs().isValid() and l.crs() != L93:
        e = QgsCoordinateTransform(l.crs(), L93, QgsProject.instance()).transformBoundingBox(e)
    return e


def couvre(cible, nomenclature, rect):
    e = etendue_fichier(cible, nomenclature)
    return e is not None and not e.isEmpty() and e.contains(rect)


def couches_du_fichier(projet, cible):
    """Couches du projet dont la source est ce fichier."""
    n = os.path.normcase(os.path.normpath(cible))
    return [l for l in projet.mapLayers().values()
            if os.path.normcase(os.path.normpath(l.source().split("|")[0])) == n]


def recharger(projet, cible):
    """Recharge les couches du projet qui lisent ce fichier (couche remplacée dans le GeoPackage)."""
    for l in couches_du_fichier(projet, cible):
        try:
            l.dataProvider().reloadData()
        except Exception:
            pass
        l.reload()
        if hasattr(l, "updateExtents"):
            l.updateExtents()
        l.triggerRepaint()


def emprises_connues(projet):
    """{nomenclature: QgsRectangle L93} des données déjà téléchargées sur une emprise d'AEPE (projet)."""
    import json
    t = QgsExpressionContextUtils.projectScope(projet).variable("epes_emprises_aepe") or "{}"
    try:
        return {k: QgsRectangle(*v) for k, v in json.loads(t).items()}
    except (ValueError, TypeError):
        return {}


def deja_couverte(projet, nomenclature, rect):
    """Donnée déjà téléchargée sur une emprise d'AEPE qui contient celle-ci (données éparses : MH, sites…, dont
    l'étendue des entités est plus petite que l'emprise demandée)."""
    e = emprises_connues(projet).get(nomenclature)
    return e is not None and e.contains(rect)


def noter_emprises(projet, nomenclatures, rect):
    import json
    connues = {k: [r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum()] for k, r in emprises_connues(projet).items()}
    for n in nomenclatures:
        connues[n] = [rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum()]
    QgsExpressionContextUtils.setProjectVariable(projet, "epes_emprises_aepe", json.dumps(connues, sort_keys=True))


def noter(projet, rect):
    QgsExpressionContextUtils.setProjectVariable(
        projet, "epes_emprise_telechargement",
        "AEPE + cartes (%.1f × %.1f km) + %s km" % (rect.width() / 1000.0, rect.height() / 1000.0, MARGE_KM))
    projet.setDirty(True)
