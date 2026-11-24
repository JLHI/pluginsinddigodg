# -*- coding: utf-8 -*-
"""
Calculs dépendant de la mission : emprise d'étude, bornes du relief, points haut et bas,
courbes de niveau. Utilisés à la création du projet et par « Recalculer avec les aires d'étude ».

Emprise d'étude : l'AEPE dessinée par le consultant si elle existe ; sinon, emprise PROVISOIRE
= ZIP + périmètre saisi. Tout résultat obtenu sur l'emprise provisoire est signalé comme tel.
"""
import os

import numpy as np
from osgeo import gdal, ogr, osr

from qgis.core import (
    QgsColorRampShader, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature,
    QgsFeatureRequest, QgsField, QgsGeometry, QgsPointXY, QgsProject, QgsRasterShader,
    QgsSingleBandPseudoColorRenderer, QgsVectorFileWriter, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

L93 = QgsCoordinateReferenceSystem("EPSG:2154")


# ------------------------------------------------------------------ emprise
def emprise_etude(projet, couche_aires, zip_geom, zip_crs, tampon_km, champ="ae", valeur="AEPE"):
    """Retourne (géométrie L93, libellé, provisoire)."""
    if couche_aires is not None and couche_aires.isValid() and champ in couche_aires.fields().names():
        req = QgsFeatureRequest().setFilterExpression('"%s" = \'%s\'' % (champ, valeur))
        geoms = [f.geometry() for f in couche_aires.getFeatures(req) if f.hasGeometry()]
        if geoms:
            g = QgsGeometry.unaryUnion(geoms)
            g.transform(QgsCoordinateTransform(couche_aires.crs(), L93, projet))
            return g, valeur, False
    if zip_geom is None or zip_geom.isEmpty():
        return None, "", True
    g = QgsGeometry(zip_geom)
    g.transform(QgsCoordinateTransform(zip_crs, L93, projet))
    return g.buffer(float(tampon_km) * 1000.0, 24), "ZIP + %s km" % tampon_km, True


# ---------------------------------------------------------------- relief
# Valeurs de MNT impossibles en France : « pas de donnée » non déclarée (ex. -99999 en mer dans le RGE ALTI)
SEUIL_NODATA = -500.0


def nodata_mnt(bande):
    """Valeur « pas de donnée » du MNT : celle déclarée dans le fichier, sinon la valeur sentinelle trouvée
    dans un aperçu sous-échantillonné (ex. -99999 sur la mer), sinon None."""
    nd = bande.GetNoDataValue()
    if nd is not None:
        return nd
    xs, ys = bande.XSize, bande.YSize
    k = max(1, max(xs, ys) // 2000)
    a = bande.ReadAsArray(0, 0, xs, ys, buf_xsize=max(1, xs // k), buf_ysize=max(1, ys // k)).astype("float64")
    bas = a[a < SEUIL_NODATA]
    return float(bas.min()) if bas.size else None


def plage_valide(bande, nodata=None):
    """(min, max) approximatifs des valeurs valides (aperçu sous-échantillonné)."""
    xs, ys = bande.XSize, bande.YSize
    k = max(1, max(xs, ys) // 2000)
    a = bande.ReadAsArray(0, 0, xs, ys, buf_xsize=max(1, xs // k), buf_ysize=max(1, ys // k)).astype("float64")
    m = np.isfinite(a) & (a > SEUIL_NODATA)
    if nodata is not None:
        m &= a != nodata
    return (float(a[m].min()), float(a[m].max())) if m.any() else (None, None)


def masquer_nodata_couche(couche):
    """Couche raster QGIS : la valeur sentinelle du MNT (ex. -99999) devient « pas de donnée » d'affichage
    (réglage du projet, le fichier n'est pas modifié). Retourne True si un réglage a été ajouté."""
    from qgis.core import QgsRasterRange
    dp = couche.dataProvider()
    if dp.sourceHasNoDataValue(1) or dp.userNoDataValues(1):
        return False
    ds = gdal.Open(couche.source())
    if ds is None:
        return False
    nd = nodata_mnt(ds.GetRasterBand(1))
    if nd is None:
        return False
    dp.setUserNoDataValue(1, [QgsRasterRange(-1e300, SEUIL_NODATA)])
    couche.triggerRepaint()
    return True


def sur_terre(geom_l93, couche_communes, projet=None):
    """Emprise limitée aux terres (union des communes) : sur le littoral, le point bas et les bornes du relief
    ne doivent pas tomber en mer. Retourne l'emprise d'origine si les communes manquent."""
    if couche_communes is None or geom_l93 is None:
        return geom_l93
    tr = QgsCoordinateTransform(couche_communes.crs(), L93, projet or QgsProject.instance())
    rect = geom_l93.boundingBox()
    gs = []
    for f in couche_communes.getFeatures():
        if not f.hasGeometry():
            continue
        g = QgsGeometry(f.geometry())
        g.transform(tr)
        if g.boundingBox().intersects(rect):
            gs.append(g)
    if not gs:
        return geom_l93
    inter = geom_l93.intersection(QgsGeometry.unaryUnion(gs))
    return inter if inter and not inter.isEmpty() and inter.area() > 0 else geom_l93


def extremes_raster(chemin_raster, geom_l93):
    """Min et max du MNT dans l'emprise, avec leur position (x, y en L93). Lecture par bandes de lignes."""
    ds = gdal.Open(chemin_raster)
    if ds is None:
        raise IOError("MNT illisible : %s" % chemin_raster)
    srs = osr.SpatialReference()
    srs.ImportFromWkt(ds.GetProjection())
    g = QgsGeometry(geom_l93)
    crs_r = QgsCoordinateReferenceSystem.fromWkt(ds.GetProjection())
    if crs_r.isValid() and crs_r != L93:
        g.transform(QgsCoordinateTransform(L93, crs_r, QgsProject.instance()))
    gt = ds.GetGeoTransform()
    bande = ds.GetRasterBand(1)
    nodata = bande.GetNoDataValue()
    # fenêtre du raster couverte par l'emprise
    bb = g.boundingBox()
    x0 = max(0, int((bb.xMinimum() - gt[0]) / gt[1]))
    x1 = min(ds.RasterXSize, int((bb.xMaximum() - gt[0]) / gt[1]) + 1)
    y0 = max(0, int((bb.yMaximum() - gt[3]) / gt[5]))
    y1 = min(ds.RasterYSize, int((bb.yMinimum() - gt[3]) / gt[5]) + 1)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("le MNT ne couvre pas l'emprise d'étude")
    # masque de l'emprise (rasterisation en mémoire)
    w, h = x1 - x0, y1 - y0
    drv = gdal.GetDriverByName("MEM")
    masque = drv.Create("", w, h, 1, gdal.GDT_Byte)
    masque.SetGeoTransform((gt[0] + x0 * gt[1], gt[1], 0, gt[3] + y0 * gt[5], 0, gt[5]))
    masque.SetProjection(ds.GetProjection())
    ods = ogr.GetDriverByName("Memory").CreateDataSource("m")
    lyr = ods.CreateLayer("e", srs)
    f = ogr.Feature(lyr.GetLayerDefn())
    f.SetGeometry(ogr.CreateGeometryFromWkt(g.asWkt()))
    lyr.CreateFeature(f)
    gdal.RasterizeLayer(masque, [1], lyr, burn_values=[1])
    mb = masque.GetRasterBand(1)
    vmin, vmax, pmin, pmax = None, None, None, None
    pas = 1024
    for r0 in range(0, h, pas):
        n = min(pas, h - r0)
        a = bande.ReadAsArray(x0, y0 + r0, w, n).astype("float64")
        m = mb.ReadAsArray(0, r0, w, n).astype(bool)
        if nodata is not None:
            m &= a != nodata
        m &= np.isfinite(a) & (a > SEUIL_NODATA)      # « pas de donnée » non déclarée (ex. -99999 en mer)
        if not m.any():
            continue
        av = np.where(m, a, np.nan)
        i_min, i_max = np.nanargmin(av), np.nanargmax(av)
        lo, hi = av.flat[i_min], av.flat[i_max]
        if vmin is None or lo < vmin:
            vmin, pmin = lo, (r0 + i_min // w, i_min % w)
        if vmax is None or hi > vmax:
            vmax, pmax = hi, (r0 + i_max // w, i_max % w)
    if vmin is None:
        raise ValueError("aucune valeur de MNT dans l'emprise d'étude")

    def xy(p):
        r, c = p
        x = gt[0] + (x0 + c + 0.5) * gt[1]
        y = gt[3] + (y0 + r + 0.5) * gt[5]
        pt = QgsGeometry.fromPointXY(QgsPointXY(x, y))
        if crs_r.isValid() and crs_r != L93:
            pt.transform(QgsCoordinateTransform(crs_r, L93, QgsProject.instance()))
        return pt.asPoint()
    return vmin, vmax, xy(pmin), xy(pmax)


def appliquer_bornes_relief(couche, vmin, vmax):
    """Recale l'analyse thématique (pseudo-couleur) du relief sur [vmin, vmax] en gardant rampe,
    nombre de classes et format des étiquettes (« N m »)."""
    ren = couche.renderer()
    if not isinstance(ren, QgsSingleBandPseudoColorRenderer):
        return False
    ancien = ren.shader().rasterShaderFunction()
    items = ancien.colorRampItemList()
    n = max(len(items), 2)
    rampe = ancien.sourceColorRamp()
    suffixe = " m"
    if items and items[0].label and not items[0].label.strip().endswith(" m"):
        suffixe = ""
    nouveaux = []
    for i in range(n):
        v = vmin + (vmax - vmin) * i / (n - 1)
        col = rampe.color(i / (n - 1)) if rampe else items[min(i, len(items) - 1)].color
        nouveaux.append(QgsColorRampShader.ColorRampItem(v, col, "%d%s" % (round(v), suffixe)))
    # modification en place : on garde rampe, mode, réglages de légende (liste « N m », ordre des nœuds)
    ancien.setMinimumValue(vmin)
    ancien.setMaximumValue(vmax)
    ancien.setColorRampItemList(nouveaux)
    ren.setClassificationMin(vmin)
    ren.setClassificationMax(vmax)
    couche.triggerRepaint()
    return True


# ---------------------------------------------------------------- écritures
def _ecrire(couche_mem, chemin, projet):
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = os.path.splitext(os.path.basename(chemin))[0]
    if os.path.exists(chemin):      # remplacement de la couche dans le fichier (évite le verrou Windows)
        opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    res = QgsVectorFileWriter.writeAsVectorFormatV3(couche_mem, chemin, projet.transformContext(), opts)
    if res[0] != QgsVectorFileWriter.NoError:
        raise IOError("écriture impossible : %s" % res[1])


def ecrire_points_haut_bas(chemin, vmin, vmax, pmin, pmax, projet):
    mem = QgsVectorLayer("Point?crs=EPSG:2154", "points", "memory")
    mem.dataProvider().addAttributes([QgsField("type", QVariant.String), QgsField("altitude", QVariant.Int)])
    mem.updateFields()
    feats = []
    for t, v, p in (("Haut", vmax, pmax), ("Bas", vmin, pmin)):
        f = QgsFeature(mem.fields())
        f.setAttributes([t, int(round(v))])
        f.setGeometry(QgsGeometry.fromPointXY(p))
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    _ecrire(mem, chemin, projet)


def etiqueter_points_haut_bas(couche):
    """Met à jour les libellés de légende « Point haut - N m » / « Point bas - N m »."""
    ren = couche.renderer()
    if ren is None or ren.type() != "categorizedSymbol":
        return
    alt = {f["type"]: f["altitude"] for f in couche.getFeatures()}
    for i, cat in enumerate(ren.categories()):
        if cat.value() in alt and alt[cat.value()] is not None:
            ren.updateCategoryLabel(i, "Point %s - %d m" % (str(cat.value()).lower(), int(alt[cat.value()])))
    couche.triggerRepaint()


def courbes_de_niveau(chemin_raster, chemin, intervalle, projet):
    ds = gdal.Open(chemin_raster)
    if ds is None:
        raise IOError("MNT illisible : %s" % chemin_raster)
    tmp = ogr.GetDriverByName("Memory").CreateDataSource("c")
    srs = osr.SpatialReference()
    srs.ImportFromWkt(ds.GetProjection())
    lyr = tmp.CreateLayer("courbes", srs, ogr.wkbLineString)
    lyr.CreateField(ogr.FieldDefn("altitude", ogr.OFTReal))
    b = ds.GetRasterBand(1)
    nd = nodata_mnt(b)          # déclarée ou sentinelle (sinon des milliers de courbes entre -99999 et 0)
    vmin, vmax = plage_valide(b, nd)
    if vmin is None:
        raise ValueError("aucune valeur valide dans le MNT")
    pas = float(intervalle)
    niveaux = [pas * i for i in range(int(np.floor(vmin / pas)), int(np.ceil(vmax / pas)) + 1)]
    niveaux = [n for n in niveaux if n > 0]      # pas de courbes en mer (bathymétrie) ni au niveau 0 (marais littoraux)
    if not niveaux:
        raise ValueError("aucune altitude positive dans le MNT")
    gdal.ContourGenerate(b, pas, 0.0, niveaux, 1 if nd is not None else 0, nd if nd is not None else 0.0,
                         lyr, -1, 0)
    mem = QgsVectorLayer("LineString?crs=%s" % QgsCoordinateReferenceSystem.fromWkt(ds.GetProjection()).authid(),
                         "courbes", "memory")
    mem.dataProvider().addAttributes([QgsField("altitude", QVariant.Int)])
    mem.updateFields()
    feats = []
    for of in lyr:
        f = QgsFeature(mem.fields())
        f.setAttributes([int(round(of.GetField("altitude")))])
        f.setGeometry(QgsGeometry.fromWkt(of.GetGeometryRef().ExportToWkt()))
        feats.append(f)
    mem.dataProvider().addFeatures(feats)
    _ecrire(mem, chemin, projet)
    return len(feats)


def categories_depuis_donnees(couche, champ=None):
    """Reconstruit un rendu catégorisé à partir des valeurs présentes dans la donnée :
    chaque valeur devient une entrée de légende (libellé = valeur). Les symboles du modèle sont
    réutilisés à tour de rôle. Retourne le nombre de catégories, 0 si la couche n'est pas concernée."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory
    ren = couche.renderer()
    if ren is None or ren.type() != "categorizedSymbol":
        return 0
    attr = champ or ren.classAttribute()
    idx = couche.fields().lookupField(attr)
    if idx < 0:
        return 0
    attr = couche.fields().at(idx).name()
    anciennes = ren.categories()            # garder la liste vivante : les symboles lui appartiennent
    modeles = [c.symbol().clone() for c in anciennes if c.symbol() is not None]
    if not modeles and ren.sourceSymbol() is not None:
        modeles = [ren.sourceSymbol().clone()]
    if not modeles:
        return 0
    valeurs = sorted(v for v in couche.uniqueValues(idx) if v is not None and str(v) != "NULL")
    cats = [QgsRendererCategory(v, modeles[i % len(modeles)].clone(), str(v)) for i, v in enumerate(valeurs)]
    source = ren.sourceSymbol().clone() if ren.sourceSymbol() is not None else None
    nouveau = QgsCategorizedSymbolRenderer(attr, cats)
    if source is not None:
        nouveau.setSourceSymbol(source)
    couche.setRenderer(nouveau)
    couche.triggerRepaint()
    return len(cats)
