# -*- coding: utf-8 -*-
"""Modèle v0.9 : étiquettes de routes portées par une couche dédiée « Étiquettes de routes »
(une ligne par tronçon d'itinéraire numéroté entre deux carrefours majeurs, étiquette au milieu, doublons
rapprochés masqués par le champ « afficher »), calculée par le plugin (recette reseau › etiquettes).
  - couche ajoutée dans le groupe 2-3-04, juste au-dessus de « Routes principales », et dans les thèmes où
    « Routes principales » est visible (2-3-04, 2-3-11) ; absente des légendes (légendes personnalisées) ;
  - étiquettes de « Routes principales » désactivées (styles « défaut » et « atlas ») ; le champ ETI reste.
Usage : python maj_modele_v09.py <v0.8 .qgs> <v0.9 .qgs> <maplayer_etiquettes.xml>"""
import copy
import sys
from lxml import etree as ET

SRC, OUT, XML = sys.argv[1:4]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
neuf = ET.parse(XML, ET.XMLParser(huge_tree=True)).getroot()
NID, NOM = neuf.findtext("id"), neuf.findtext("layername")
SRCN = neuf.findtext("datasource")
rp = [m for m in r.iter("maplayer") if m.findtext("layername") == "Routes principales"][0]
RP = rp.findtext("id")
log = []
assert NID not in ET.tostring(r, encoding="unicode")

# 1. couche
pl = r.find("projectlayers"); pl.insert(list(pl).index(rp), neuf); log.append("couche %s ajoutée" % NOM)
# 2. arbre : dans le groupe de la carte 2-3-04, au-dessus de Routes principales
for e in list(r.iter("layer-tree-layer")):
    if e.get("id") == RP and "2-3-04" in (e.getparent().get("name") or ""):
        n = copy.deepcopy(e); n.set("id", NID); n.set("name", NOM); n.set("source", SRCN); n.set("providerKey", "ogr")
        e.addprevious(n); log.append("arbre : groupe %s" % e.getparent().get("name"))
# 3. ordre des couches
for tag in ("layerorder",):
    for lo in r.iter(tag):
        for e in list(lo):
            if e.get("id") == RP:
                n = copy.deepcopy(e); n.set("id", NID); e.addprevious(n)
for co in r.iter("custom-order"):
    for e in list(co):
        if (e.text or "") == RP:
            n = ET.Element("item"); n.text = NID; e.addprevious(n)
# 4. thèmes
for vp in r.iter("visibility-preset"):
    for e in list(vp.findall("layer")):
        if e.get("id") == RP and e.get("visible") == "1":
            n = copy.deepcopy(e); n.set("id", NID); n.set("style", "défaut"); e.addprevious(n)
            log.append("thème %s" % vp.get("name"))
# 5. étiquettes de Routes principales désactivées (style courant et style « atlas »)
rp.set("labelsEnabled", "0")
for st in rp.iter("map-layer-style"):
    for e in st.iter():
        if e.get("labelsEnabled") == "1":
            e.set("labelsEnabled", "0"); log.append("étiquettes désactivées : style %s" % st.get("name"))
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.9"
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("\n".join(log)); print("références à la nouvelle couche :", ET.tostring(r, encoding="unicode").count(NID))
