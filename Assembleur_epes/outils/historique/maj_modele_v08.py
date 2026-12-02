# -*- coding: utf-8 -*-
"""Modèle v0.8 : le modèle de conception n'a plus besoin de champs saisis à la main dans les données.

Les données de la mission de référence (PAYSAGE) ont été retéléchargées le 23/11/2026 : les champs saisis
à la main dans ign_chef_lieux (ae, surface, densit_pop) et bdtopo_route (ETI) ont disparu. Le modèle
reçoit donc les mêmes champs virtuels que les projets générés par le plugin :
  - « (ETI) Normal (IGN) (Habiter) » : ae, surface, densit_pop (expressions de calculs.json) ;
  - « Routes principales » et « Routes (fond) » : ETI = 1 si le segment porte l'étiquette de son tronçon
    (liste @epes_routes_eti calculée par le plugin, ici pour Largeasse).
Usage : python maj_modele_v08.py <v0.7 .qgs> <v0.8 .qgs> <calculs.json> <couches.json> <eti.txt>"""
import json
import re
import sys
from lxml import etree as ET

SRC, OUT, CALC, COUCHES, ETI = sys.argv[1:6]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
par_nom = {ml.findtext("layername"): ml for ml in r.iter("maplayer")}
cles = {c["cle"]: c["nom"] for c in json.load(open(COUCHES, encoding="utf-8"))}
cfg = json.load(open(CALC, encoding="utf-8"))
TYPES = {"texte": "10", "reel": "6", "entier": "2"}
log = []


def jetons(t):
    return re.sub(r"\{\{lyr:([^}]+)\}\}", lambda m: par_nom[cles[m.group(1)]].findtext("id"), t)


def ajouter(ml, nom, typ, expr):
    ef = ml.find("expressionfields")
    if ef is None:
        sys.exit("pas de bloc expressionfields dans %s" % ml.findtext("layername"))
    for f in ef.findall("field"):
        if f.get("name") == nom:
            ef.remove(f)
    ET.SubElement(ef, "field", subType="0", type=typ, expression=expr, typeName="", precision="0",
                  name=nom, comment="", length="0")
    log.append("champ virtuel %s ajouté à %s" % (nom, ml.findtext("layername")))


for cle, champs in cfg["champs_calcules"].items():
    ml = par_nom[cles[cle]]
    for ch in champs:
        ajouter(ml, ch["nom"], TYPES[ch.get("type", "texte")], jetons(ch["expression"]))
for cle in cfg["reseau"]["couches_etiquettes"]:
    ajouter(par_nom[cles[cle]], "ETI", "2", "if(strpos(@epes_routes_eti, '|' || \"cleabs\" || '|') > 0, 1, 0)")

v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
vals = v.findall("variableValues/value")
eti = open(ETI, encoding="utf-8").read().strip()
if "epes_routes_eti" in noms:
    vals[noms.index("epes_routes_eti")].text = eti
else:
    ET.SubElement(v.find("variableNames"), "value").text = "epes_routes_eti"
    e = ET.SubElement(v.find("variableValues"), "value"); e.text = eti
log.append("variable epes_routes_eti : %d segments porteurs d'étiquette (Largeasse)" % (len(eti.split("|")) - 2))
vals[noms.index("epes_modele_version")].text = "0.8"
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("\n".join(log))
