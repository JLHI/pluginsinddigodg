# -*- coding: utf-8 -*-
"""
Table des labels patrimoniaux et touristiques des communes (carte 2-3-05 Découvrir).

Même structure que l'ancien tableur patrimoine_communes.xlsx :
    insee_com, nom_m, pbvf, pbdf, pcc, vah, spr, unesco, sc_si   (0 / 1)

  - pbvf, pbdf, pcc, vah : table de référence labels_communes.csv (listes officielles relevées sur
    internet), rapprochée des communes de la mission par département + nom normalisé ; complétée par
    labels_communes_complements.csv (ajouts manuels par code INSEE, ex. communes d'un Pays d'art et
    d'histoire, dont la composition n'est pas publiée) ;
  - spr, unesco, sc_si : calculés à partir des couches de l'Atlas des patrimoines téléchargées pour la
    mission (SPR, biens UNESCO, sites classés et inscrits) : 1 si la commune recoupe l'objet sur plus de
    `seuil_m2` (évite les contacts de limites).
Aucune valeur n'est inventée : une commune absente des listes reçoit 0 ; un label de la liste qui ne
correspond à aucune commune de l'emprise est simplement ignoré (rapporté si son département est concerné).
"""
import csv
import os
import re
import unicodedata

from qgis.core import (
    QgsCoordinateTransform, QgsFeature, QgsFeatureRequest, QgsField, QgsGeometry, QgsProject,
    QgsVectorFileWriter, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

LABELS = ("pbvf", "pbdf", "pcc", "vah")
ADP = ("spr", "unesco", "sc_si")


def normaliser(nom):
    t = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\bsainte\b", "ste", t)
    t = re.sub(r"\bsaint\b", "st", t)
    return re.sub(r"[^a-z0-9]+", "", t)


def lire_reference(chemin, labels_retenus=("homologuée", "labellisée")):
    """{(code_dep, nom normalisé): set(labels)} ; seuls les statuts retenus comptent."""
    ref = {}
    with open(chemin, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if not r["statut"].startswith(labels_retenus):
                continue
            for nom in filter(None, (r["commune"], r.get("commune_deleguee", ""))):
                ref.setdefault((r["code_dep"], normaliser(nom)), set()).add(r["label"])
    return ref


def lire_complements(chemin):
    comp = {}
    if chemin and os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter=";"):
                comp.setdefault(r["insee_com"].strip(), set()).add(r["label"].strip())
    return comp


def _couche(chemin):
    if not chemin or not os.path.exists(chemin.split("|")[0]):
        return None
    lyr = QgsVectorLayer(chemin, "x", "ogr")
    return lyr if lyr.isValid() else None


def _champ(lyr, *noms):
    for n in noms:
        i = lyr.fields().lookupField(n)
        if i >= 0:
            return lyr.fields().at(i).name()
    return None


def calculer(communes_src, adp_src, reference, complements, vers, seuil_m2=1000.0, projet=None, info=print):
    """Écrit la table `vers` (GeoPackage sans géométrie). Retourne (nb communes, nb communes labellisées)."""
    p = projet or QgsProject.instance()
    com = _couche(communes_src)
    if com is None:
        raise IOError("couche des communes absente : %s" % communes_src)
    f_insee, f_nom = _champ(com, "insee_com", "code_insee"), _champ(com, "nom", "nom_m")
    f_dep = _champ(com, "insee_dep")
    ref = lire_reference(reference)
    comp = lire_complements(complements)
    objets = {}
    for cle in ADP:
        lyr = _couche(adp_src.get(cle))
        if lyr is None:
            info("Labels des communes : couche %s absente, colonne %s à 0" % (cle, cle))
            continue
        tr = QgsCoordinateTransform(lyr.crs(), com.crs(), p)
        geoms = []
        for f in lyr.getFeatures():
            if f.hasGeometry():
                g = QgsGeometry(f.geometry())
                g.transform(tr)
                geoms.append(g)
        objets[cle] = geoms
    mem = QgsVectorLayer("None", "patrimoine_communes", "memory")
    mem.dataProvider().addAttributes([QgsField("insee_com", QVariant.String), QgsField("nom_m", QVariant.String)]
                                     + [QgsField(c, QVariant.Int) for c in LABELS + ADP])
    mem.updateFields()
    feats, nb_lab, trouves = [], 0, set()
    for f in com.getFeatures():
        insee = str(f[f_insee])
        dep = str(f[f_dep]) if f_dep and f[f_dep] else (insee[:3] if insee.startswith("97") else insee[:2])
        nom = str(f[f_nom])
        labs = set(ref.get((dep, normaliser(nom)), set())) | comp.get(insee, set())
        if ref.get((dep, normaliser(nom))):
            trouves.add((dep, normaliser(nom)))
        vals = [1 if l in labs else 0 for l in LABELS]
        g = f.geometry()
        for cle in ADP:
            v = 0
            for o in objets.get(cle, []):
                if g.intersects(o) and g.intersection(o).area() > seuil_m2:
                    v = 1
                    break
            vals.append(v)
        nf = QgsFeature(mem.fields())
        nf.setAttributes([insee, nom.upper()] + vals)
        feats.append(nf)
        nb_lab += 1 if any(vals) else 0
    mem.dataProvider().addFeatures(feats)
    os.makedirs(os.path.dirname(vers), exist_ok=True)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "patrimoine_communes"
    if os.path.exists(vers):
        opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    res = QgsVectorFileWriter.writeAsVectorFormatV3(mem, vers, p.transformContext(), opts)
    if res[0] != QgsVectorFileWriter.NoError:
        raise IOError("écriture impossible : %s" % res[1])
    return len(feats), nb_lab
