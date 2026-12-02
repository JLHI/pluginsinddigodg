# -*- coding: utf-8 -*-
"""Modèle v0.11 : plus aucune image externe.
  - motif « vagues » (waves_black.svg, couche clc_complement) : SVG fourni par l'utilisateur intégré ;
  - hachures des gabarits de masque : SVG « hachures_blanc » fourni intégré, chemin par expression
    C:/INDDIGO/.../hachures.svg désactivé et retiré ;
  - flèche du nord (compass_2.svg) : déjà intégrée ; expression inactive vers C:/INDDIGO/... retirée.
Usage : python maj_modele_v011.py <v0.10 .qgs> <v0.11 .qgs> <dossier des SVG>"""
import base64
import os
import sys
from lxml import etree as ET

SRC, OUT, DOS = sys.argv[1:4]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
b64 = lambda n: "base64:" + base64.b64encode(open(os.path.join(DOS, n), "rb").read()).decode()
VAGUES, HACH = b64("waves_black.svg"), b64("hachures_blanc.svg")
n = {"vagues": 0, "hachures": 0, "dd_retirees": 0}
for lay in r.iter("layer"):
    cls = lay.get("class")
    top = lay.find("Option")
    if top is None:
        continue
    txt = ET.tostring(lay, encoding="unicode")
    if cls == "SVGFill":
        for o in top:
            if o.get("name") == "svgFile" and o.get("value") == "waves_black.svg":
                o.set("value", VAGUES); n["vagues"] += 1
            if o.get("name") == "svgFile" and "hachures.svg" in txt:
                o.set("value", HACH); n["hachures"] += 1
    # propriétés par expression pointant vers C:/INDDIGO/... (hachures actives, flèche du nord inactive)
    for p in lay.iter("Option"):
        if p.get("type") == "Map" and p.get("name") in ("file", "name"):
            v = {x.get("name"): x.get("value") or "" for x in p}
            if "C:/INDDIGO" in v.get("expression", ""):
                p.getparent().remove(p); n["dd_retirees"] += 1
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.11"
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
t = open(OUT, encoding="utf-8").read()
print(n, "| références restantes :", {k: t.count(k) for k in ("waves_black.svg", "hachures.svg", "compass_2.svg", "C:/INDDIGO")})
