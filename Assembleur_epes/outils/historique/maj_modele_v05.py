# -*- coding: utf-8 -*-
"""Modèle v0.5 : 2-3-03 Habiter
  - pictos maison.svg et personne.svg intégrés au projet (base64), couleurs paramétrées conservées ;
  - population totale = somme des populations des chefs-lieux situés dans l'AEPE (aires emboîtées :
    champ « ae » renseigné = chef-lieu dans l'AEPE), sur la couche « (ETI) Normal (IGN) (Habiter) ».
Usage : python maj_modele_v05.py <modèle v0.4 .qgs> <modèle v0.5 .qgs> <dossier des svg>"""
import base64
import os
import sys

from lxml import etree as ET

SRC, OUT, SVG = sys.argv[1], sys.argv[2], sys.argv[3]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
ids = {ml.findtext("layername"): ml.findtext("id") for ml in r.iter("maplayer")}
HAB = ids["(ETI) Normal (IGN) (Habiter)"]
log = []
mise = [l for l in r.iter("Layout") if l.get("name") == "2-3-03 - Habiter"]
assert len(mise) == 1, "mise en page 2-3-03 introuvable"
for it in mise[0].iter("LayoutItem"):
    f = it.get("file") or ""
    if it.get("type") == "65640" and os.path.basename(f) in ("maison.svg", "personne.svg"):
        with open(os.path.join(SVG, os.path.basename(f)), "rb") as s:
            it.set("file", "base64:" + base64.b64encode(s.read()).decode("ascii"))
        it.set("mode", "0")    # SVG
        log.append("picto %s intégré (couleur %s conservée)" % (f, it.get("svgFillColor")))
    lt = it.get("labelText") or ""
    if it.get("type") == "65641" and "aggregate(@lyr_chef_lieux,'sum',\"population\")" in lt:
        it.set("labelText", lt.replace("aggregate(@lyr_chef_lieux,'sum',\"population\")",
                                       "aggregate('%s','sum',\"population\",filter:=\"ae\" IS NOT NULL)" % HAB))
        log.append("population totale limitée à l'AEPE : %s" % it.get("labelText"))
assert len(log) == 3, log
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.5"
with open(OUT, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("\n".join(log))
