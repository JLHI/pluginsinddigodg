# -*- coding: utf-8 -*-
"""Modèle v0.10 : étiquettes limitées aux entités situées dans les aires d'étude (règle pour toutes les
couches sauf les départements et les gabarits « Template - »).

Propriété « Afficher l'étiquette » (Show) de chaque réglage d'étiquettes, y compris dans les styles nommés
(ex. « atlas ») :
    if(coalesce(@epes_etiquettes_aires, 0) = 1, overlay_intersects(@lyr_aires, cache:=true), true)
combinée par AND avec une condition existante. La variable @epes_etiquettes_aires vaut 1 quand les aires
d'étude sont dessinées (plugin : création du projet, bouton « Aires d'étude ») ; tant qu'elle vaut 0, toutes
les étiquettes restent affichées.
Également : picto « Découvrir.svg » (fourni par l'utilisateur le 24/11/2026) intégré au symbole de la couche
« Reportage photo » (il pointait vers un dossier d'une autre mission).
Usage : python maj_modele_v010.py <v0.9 .qgs> <v0.10 .qgs> <Decouvrir.svg>"""
import sys
from lxml import etree as ET

EXPR = "if(coalesce(@epes_etiquettes_aires, 0) = 1, overlay_intersects(@lyr_aires, cache:=true), true)"
MARQUE = "@epes_etiquettes_aires"
EXCLUES = {"Départements", "Département Encart"}
PREFIXES_EXCLUS = ("Template - ",)

SRC, OUT, SVG = sys.argv[1], sys.argv[2], sys.argv[3]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()


def opt(parent, typ, name, value=None):
    e = ET.SubElement(parent, "Option", type=typ, name=name)
    if value is not None:
        e.set("value", value)
    return e


def traiter(s):
    """s : élément <settings> d'étiquettes. Retourne True si modifié."""
    dd = s.find("dd_properties")
    if dd is None:
        dd = ET.SubElement(s, "dd_properties")
    coll = dd.find("Option")
    if coll is None:
        coll = opt(dd, "Map", "")
        coll.attrib.pop("name")
        opt(coll, "QString", "name", ""); opt(coll, "QString", "type", "collection")
    props = next((o for o in coll if o.get("name") == "properties"), None)
    if props is None:
        props = opt(coll, "Map", "properties")
    props.set("type", "Map")
    show = next((o for o in props if o.get("name") == "Show"), None)
    ancien = None
    if show is not None:
        v = {o.get("name"): o.get("value") for o in show}
        if MARQUE in (v.get("expression") or ""):
            return False
        if v.get("active") == "true":
            if v.get("type") == "3":
                ancien = v.get("expression")
            elif v.get("type") == "2":
                ancien = '"%s"' % v.get("field")
            elif v.get("type") == "1":
                ancien = "true" if v.get("val") in ("true", "1") else "false"
        props.remove(show)
    expr = EXPR if not ancien or ancien == "true" else "(%s) AND (%s)" % (ancien, EXPR)
    show = opt(props, "Map", "Show")
    opt(show, "bool", "active", "true"); opt(show, "QString", "expression", expr); opt(show, "int", "type", "3")
    return True


bilan = {}
for ml in r.find("projectlayers"):
    nom = ml.findtext("layername") or ""
    if nom in EXCLUES or nom.startswith(PREFIXES_EXCLUS):
        continue
    n = sum(traiter(s) for s in list(ml.iter("settings")) if s.find("text-style") is not None)
    if n:
        bilan[nom] = n
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
vals = v.findall("variableValues/value")
if "epes_etiquettes_aires" not in noms:
    ET.SubElement(v.find("variableNames"), "value").text = "epes_etiquettes_aires"
    ET.SubElement(v.find("variableValues"), "value").text = "1"
vals[noms.index("epes_modele_version")].text = "0.10"
import base64
b64 = "base64:" + base64.b64encode(open(SVG, "rb").read()).decode()
n_svg = 0
for e in r.iter("Option"):
    if e.get("name") == "name" and (e.get("value") or "").endswith("couvrir.svg"):
        e.set("value", b64); n_svg += 1
print("picto Découvrir intégré :", n_svg)
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
for k, n in bilan.items():
    print("%-50s %d réglage(s)" % (k, n))
print("couches :", len(bilan))
