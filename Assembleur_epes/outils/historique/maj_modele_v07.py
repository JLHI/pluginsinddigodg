# -*- coding: utf-8 -*-
"""Modèle v0.7 : ouverture rapide du projet.

Les 4 propriétés « emprise par expression » (xmin, xmax, ymin, ymax) des cartes calculaient un tampon
(buffer) sur la géométrie complète des aires d'étude, de la ZIP ou des départements de l'encart. QGIS
réévalue ces expressions de nombreuses fois à l'ouverture de chaque mise en page : le tampon sur les
contours des départements (≈ 1,3 s par évaluation) rendait l'ouverture du projet très longue (≈ 6 min).

Le rectangle englobant d'un tampon de distance d est le rectangle englobant de la géométrie agrandi de d :
x_min(buffer(g, d)) = x_min(g) - d, x_max(buffer(g, d)) = x_max(g) + d (idem en y). Le résultat est donc
identique, sans calcul de tampon.

Usage : python maj_modele_v07.py <v0.6 .qgs> <v0.7 .qgs>"""
import sys
from lxml import etree as ET

SRC, OUT = sys.argv[1], sys.argv[2]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()

AIRES = """-- Emprise de la carte : AEPE (à défaut ZIP + périmètre) + marge @epes_marge_carte_m
-- Calcul sur le rectangle englobant (équivalent à un tampon, beaucoup plus rapide)
coalesce(
  {f}(transform(aggregate(@lyr_aires, 'collect', $geometry, "ae" = 'AEPE'), layer_property(@lyr_aires, 'crs'), @map_crs)),
  {f}(transform(aggregate(@lyr_zip, 'collect', $geometry), layer_property(@lyr_zip, 'crs'), @map_crs)) {s} to_real(coalesce(@epes_tampon_km, 20)) * 1000
) {s} to_real(coalesce(@epes_marge_carte_m, 500))"""
ENCART = """-- Emprise de l'encart : départements du projet (@departement_projet) + 1 km
-- Calcul sur le rectangle englobant (équivalent à un tampon, beaucoup plus rapide)
{f}(transform(aggregate('Département Encart', 'collect', $geometry,
  array_contains(string_to_array(@departement_projet), "insee_dep")), @map_crs, 'EPSG:2154')) {s} 1000"""
ZIP = """-- Emprise : ZIP + 500 m (calcul sur le rectangle englobant)
{f}(transform(aggregate('zip', 'collect', $geometry), @map_crs, 'EPSG:2154')) {s} 500"""

compte = {"aires": 0, "encart": 0, "zip": 0}
for opt in r.iter("Option"):
    nom = opt.get("name") or ""
    if not (nom.startswith("dataDefinedMap") and nom[-4:] in ("XMin", "XMax", "YMin", "YMax")):
        continue
    ex = next((o for o in opt if o.get("name") == "expression"), None)
    if ex is None:
        continue
    e = ex.get("value")
    f = nom[-4].lower() + "_" + nom[-3:].lower()           # XMin -> x_min
    s = "-" if nom.endswith("Min") else "+"
    if "buffer(" not in e:
        continue
    if "@lyr_aires" in e:
        cle, gab = "aires", AIRES
    elif "Département Encart" in e:
        cle, gab = "encart", ENCART
    elif "'zip'" in e:
        cle, gab = "zip", ZIP
    else:
        sys.exit("expression d'emprise non reconnue : %s" % e[:200])
    ex.set("value", gab.format(f=f, s=s))
    compte[cle] += 1

v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.7"
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("emprises réécrites :", compte)
