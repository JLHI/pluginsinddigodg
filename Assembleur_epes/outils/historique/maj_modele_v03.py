# -*- coding: utf-8 -*-
"""Modèle v0.3 : retrait des étiquettes de cours d'eau posées à la main (propres à Largeasse)."""
import sys
from lxml import etree as ET
SRC, OUT = sys.argv[1], sys.argv[2]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
A_RETIRER = {"la Sèvre Nantaise", "le Thouaret", "le Mère", "le Thouet", "le Cébron"}
n = {}
for lay in r.iter("Layout"):
    for it in list(lay.findall("LayoutItem")):
        if it.get("type") == "65641" and (it.get("labelText") or "").strip() in A_RETIRER:
            lay.remove(it)
            n[lay.get("name")] = n.get(lay.get("name"), 0) + 1
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.3"
with open(OUT, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print(sum(n.values()), "étiquettes retirées dans", len(n), "mises en page")
