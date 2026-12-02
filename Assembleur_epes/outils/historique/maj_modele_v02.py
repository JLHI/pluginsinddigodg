# -*- coding: utf-8 -*-
"""Modèle v0.2 : emprise des cartes principales = AEPE (repli : ZIP + périmètre) ; atlas non contraint."""
import sys
from lxml import etree as ET
SRC, OUT = sys.argv[1], sys.argv[2]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
EMPRISE = ("coalesce(\n"
           "  transform(aggregate(@lyr_aires, 'collect', $geometry, \"ae\" = 'AEPE'), layer_property(@lyr_aires, 'crs'), @map_crs),\n"
           "  buffer(transform(aggregate(@lyr_zip, 'collect', $geometry), layer_property(@lyr_zip, 'crs'), @map_crs),\n"
           "         to_real(coalesce(@epes_tampon_km, 20)) * 1000)\n"
           ")")
def expr(fn):
    return ("-- Emprise de la carte : AEPE (à défaut ZIP + périmètre) + marge @epes_marge_carte_m\n"
            "%s(buffer(%s, to_real(coalesce(@epes_marge_carte_m, 500))))" % (fn, EMPRISE))
FN = {"dataDefinedMapXMin": "x_min", "dataDefinedMapXMax": "x_max", "dataDefinedMapYMin": "y_min", "dataDefinedMapYMax": "y_max"}

def props(it):
    lo = it.find("LayoutObject")
    ddp = lo.find("dataDefinedProperties")
    if ddp is None:
        ddp = ET.SubElement(lo, "dataDefinedProperties")
    m = ddp.find("Option")
    if m is None:
        m = ET.SubElement(ddp, "Option", type="Map")
        ET.SubElement(m, "Option", type="QString", name="name", value="")
    p = next((o for o in m.findall("Option") if o.get("name") == "properties"), None)
    if p is None:
        p = ET.SubElement(m, "Option", type="Map", name="properties")
    if not any(o.get("name") == "type" for o in m.findall("Option")):
        ET.SubElement(m, "Option", type="QString", name="type", value="collection")
    return p

n_aepe, n_atlas = 0, 0
for lay in r.iter("Layout"):
    for it in lay.findall("LayoutItem"):
        if it.get("type") != "65639" or it.get("id") != "ENCART CARTO PRINCIPAL":
            continue
        am = it.find("AtlasMap")
        atlas = am is not None and am.get("atlasDriven") == "1"
        p = props(it)
        for nom, fn in FN.items():
            o = next((x for x in p.findall("Option") if x.get("name") == nom), None)
            if o is None:
                o = ET.SubElement(p, "Option", type="Map", name=nom)
                ET.SubElement(o, "Option", type="bool", name="active", value="false")
                ET.SubElement(o, "Option", type="QString", name="expression", value="")
                ET.SubElement(o, "Option", type="int", name="type", value="3")
            d = {x.get("name"): x for x in o.findall("Option")}
            if atlas:
                d["active"].set("value", "false")       # l'atlas pilote l'emprise
            else:
                d["active"].set("value", "true")
                d["expression"].set("value", expr(fn))
                if "type" in d:
                    d["type"].set("value", "3")
        if atlas:
            n_atlas += 1
        else:
            n_aepe += 1

v = r.find("properties/Variables")
noms = v.find("variableNames"); vals = v.find("variableValues")
def setvar(k, val):
    ns = [x.text for x in noms.findall("value")]
    if k in ns:
        vals.findall("value")[ns.index(k)].text = val
    else:
        ET.SubElement(noms, "value", type="QString").text = k
        ET.SubElement(vals, "value", type="QString").text = val
setvar("epes_marge_carte_m", "500")
setvar("epes_modele_version", "0.2")
xml = ET.tostring(r, encoding="unicode")
with open(OUT, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + xml)
print("cartes calées sur l'AEPE :", n_aepe, "| cartes d'atlas libérées :", n_atlas)
