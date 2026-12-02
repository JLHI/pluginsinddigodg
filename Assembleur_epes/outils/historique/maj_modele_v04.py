# -*- coding: utf-8 -*-
"""Modèle v0.4 : tableaux par aire d'étude (ordre AEPE, AEPR, AEPI ; Habiter sans ligne vide et densité
= population totale / surface totale, aires emboîtées) ; légendes GR / GRP listant toutes les valeurs."""
import sys
from lxml import etree as ET
SRC, OUT = sys.argv[1], sys.argv[2]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
ids = {ml.findtext("layername"): ml.findtext("id") for ml in r.iter("maplayer")}
HAB = ids["(ETI) Normal (IGN) (Habiter)"]
def RANG(x):   # QGIS 3.28 n'accepte pas la forme « CASE x WHEN … » : forme « CASE WHEN x = … »
    return "CASE WHEN {0} = 'AEPE' THEN 1 WHEN {0} = 'AEPR' THEN 2 WHEN {0} = 'AEPI' THEN 3 END".format(x)
TRI = RANG('"ae"')
FILTRE = RANG('"ae"') + " >= " + RANG("attribute(@parent, 'ae')")
DENSITE = ("-- Densité de l'aire entière (aires emboîtées) : population totale / surface totale\n"
           "format_number(\n"
           "  aggregate('%s', 'sum', \"population\", %s)\n"
           "  / aggregate('%s', 'sum', \"surface\", %s), 0) || ' hab/km2'" % (HAB, FILTRE, HAB, FILTRE))
log = []
for lay in r.iter("Layout"):
    nom = lay.get("name")
    for mf in lay.findall("LayoutMultiFrame"):
        if mf.get("type") != "65649":
            continue
        cols = mf.find("displayColumns")
        attrs = [c.get("attribute", "") for c in cols] if cols is not None else []
        par_ae = any(a.strip('"').lower() == "ae" for a in attrs)
        if not par_ae:
            continue
        if mf.get("vectorLayer") == HAB:
            mf.set("filterFeatures", "true")
            mf.set("featureFilter", '"ae" IS NOT NULL AND $id = minimum($id, group_by:=trim("ae"))')
            for c in cols:
                if "densit_pop" in c.get("attribute", ""):
                    c.set("attribute", DENSITE)
            log.append(nom + " : filtre sans ligne vide, densité de l'aire entière")
        sc = mf.find("sortColumns")
        if sc is None:
            sc = ET.SubElement(mf, "sortColumns")
        modele = cols[0]
        for c in list(sc):
            sc.remove(c)
        t = ET.SubElement(sc, modele.tag, dict(modele.attrib))
        for ch in modele:
            t.append(ET.fromstring(ET.tostring(ch)))
        t.set("attribute", TRI)
        t.set("heading", TRI)
        t.set("sortOrder", "0")
        t.set("sortByRank", "1")
        log.append(nom + " : tri AEPE, AEPR, AEPI")
    # légendes GR / GRP : retirer libellés forcés et ordre de nœuds pour lister toutes les valeurs
    for n in lay.iter("layer-tree-layer"):
        if n.get("id") not in (ids.get("GR"), ids.get("GRP")):
            continue
        for o in n.iter("Option"):
            nm = o.get("name") or ""
            if nm.startswith("legend/label-") or nm == "legend/node-order":
                o.getparent().remove(o)
                log.append("%s : légende %s, réglage %s retiré" % (nom, n.get("name"), nm))
v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.4"
with open(OUT, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("\n".join(log))
