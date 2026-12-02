# -*- coding: utf-8 -*-
"""Modèle v0.6 :
  - couche « Statistiques par aire d'étude » (table stats_aires calculée par le plugin) ;
  - 2-3-06 : tableau des types de MH lu dans stats_aires (limité à l'AEPE) ; listes des sites classés /
    inscrits limitées aux sites recoupant l'AEPE ;
  - 2-3-07 : part de ZVI par aire lue dans stats_aires (au lieu d'un calcul géométrique à chaque affichage) ;
  - noms de départements : étiquettes de la couche « Départements » (champ nom_dep, même typographie que
    les textes posés à la main), masquées dans l'atlas ; textes « Vendée » / « Deux-Sèvres » retirés ;
  - style « Communes ayant un intérêt patrimonial et touristique » : champ inexistant « vcc » remplacé par
    « pcc », UNESCO ajouté.
Usage : python maj_modele_v06.py <v0.5 .qgs> <v0.6 .qgs> <labeling_departements.xml>"""
import copy
import re
import sys
import uuid

from lxml import etree as ET

SRC, OUT, LAB = sys.argv[1], sys.argv[2], sys.argv[3]
r = ET.parse(SRC, ET.XMLParser(huge_tree=True)).getroot()
log = []
par_nom = {ml.findtext("layername"): ml for ml in r.iter("maplayer")}
ids = {k: v.findtext("id") for k, v in par_nom.items()}

# ---------------------------------------------------------------- 1. couche stats_aires
modele = par_nom["unite_urbaine_2020-Composition_communale"]
st = copy.deepcopy(modele)
SID = "stats_aires_" + str(uuid.uuid4()).replace("-", "_")
NOM = "Statistiques par aire d'étude"
SRCST = "../../../4-DATA VECTEUR/Paysage/stats_aires.gpkg|layername=stats_aires"
st.find("id").text = SID
st.find("datasource").text = SRCST
st.find("layername").text = NOM
st.find("provider").text = "ogr"
for tag in ("vectorjoins", "fieldConfiguration", "aliases", "defaults", "constraints", "constraintExpressions",
            "widgets", "expressionfields", "dataDefinedFieldProperties", "conditionalstyles", "storedexpressions"):
    for e in st.findall(tag):
        for ch in list(e):
            e.remove(ch)
cols = st.find("attributetableconfig/columns")
if cols is not None:
    for ch in list(cols):
        cols.remove(ch)
cp = st.find("customproperties")
for ch in list(cp):
    cp.remove(ch)
opt = ET.SubElement(cp, "Option", type="Map")
ET.SubElement(opt, "Option", type="QString", name="epes_nom", value="stats_aires")
modele.getparent().append(st)
lo = r.find("layerorder")
if lo is not None:
    ET.SubElement(lo, "layer", id=SID)
projet = [g for g in r.find("layer-tree-group").findall("layer-tree-group") if g.get("name") == "__________[PROJET]"][0]
n = ET.SubElement(projet, "layer-tree-layer", checked="Qt::Unchecked", name=NOM, source=SRCST, expanded="0",
                  patch_size="-1,-1", id=SID, providerKey="ogr", legend_exp="", legend_split_behavior="0")
c = ET.SubElement(n, "customproperties")
ET.SubElement(c, "Option")
log.append("couche %s ajoutée (%s)" % (NOM, SID))

# ---------------------------------------------------------------- 2. mises en page
def mise(nom):
    l = [x for x in r.iter("Layout") if x.get("name") == nom]
    assert len(l) == 1, nom
    return l[0]

ZONE_AEPE = ("intersects($geometry, transform(aggregate(@lyr_aires, 'collect', $geometry, \"ae\" = 'AEPE'), "
             "layer_property(@lyr_aires, 'crs'), layer_property(@lyr_sites, 'crs')))")
m6 = mise("2-3-06 - Transmettre")
for mf in m6.iter("LayoutMultiFrame"):
    if mf.get("vectorLayerName") == "Type de monuments historiques":
        mf.set("vectorLayer", SID); mf.set("vectorLayerName", NOM); mf.set("vectorLayerSource", SRCST)
        mf.set("vectorLayerProvider", "ogr"); mf.set("showUniqueRowsOnly", "0"); mf.set("filterFeatures", "true")
        mf.set("featureFilter", "\"ae\" = 'AEPE' AND \"indicateur\" = 'mh_type' AND \"categorie\" IN "
                                "('architecture religieuse', 'site archéologique', 'architecture domestique')")
        colonnes = mf.find("displayColumns")
        cs = list(colonnes)
        cs[1].set("attribute", "\"nombre\"")
        cs[2].set("attribute", "format_number(\"part\", 0) || ' %'")
        cs[3].set("attribute", "format_number(\"part_classes\", 0) || ' %'")
        log.append("2-3-06 : tableau des MH lu dans stats_aires (AEPE)")
    elif mf.get("vectorLayerName") == "Sites protégés":
        f = mf.get("featureFilter").strip()
        mf.set("featureFilter", "%s AND %s" % (f, ZONE_AEPE))
        log.append("2-3-06 : liste des sites limitée à l'AEPE (%s)" % f)
m7 = mise("2-3-07 - Visibilités potentielles")
for mf in m7.iter("LayoutMultiFrame"):
    if mf.get("vectorLayerName") == "Aires d'étude paysagères":
        for col in mf.find("displayColumns"):
            if col.get("heading") == "ZVI":
                col.set("attribute", "format_number(aggregate('%s', 'max', \"part\", filter:=\"ae\" = attribute(@parent, 'ae') "
                                     "AND \"indicateur\" = 'zvi'), 0) || ' %%'" % SID)
                log.append("2-3-07 : part de ZVI lue dans stats_aires")

# ---------------------------------------------------------------- 3. départements
dep = par_nom["Départements"]
lab = ET.fromstring(open(LAB, encoding="utf-8").read().replace('fontFamily="Noto Sans"', 'fontFamily="Roboto Cn"'))
ancien = dep.find("labeling")
if ancien is not None:
    dep.remove(ancien)
pos = list(dep).index(dep.find("renderer-v2")) + 1
dep.insert(pos, lab)
dep.set("labelsEnabled", "1")
log.append("étiquettes de la couche Départements activées (nom_dep, Roboto Cn gras italique, masquées dans l'atlas)")
retires = 0
for lay in r.iter("Layout"):
    for it in list(lay.iter("LayoutItem")):
        if it.get("type") == "65641" and it.get("labelText") in ("Vendée", "Deux-Sèvres"):
            it.getparent().remove(it)
            retires += 1
log.append("textes « Vendée » / « Deux-Sèvres » retirés : %d" % retires)

# ---------------------------------------------------------------- 4. règle de style des communes labellisées
com = par_nom["Communes ayant un intérêt patrimonial et touristique"]
nb = 0
for rule in com.iter("rule"):
    f = rule.get("filter") or ""
    if '"vcc"' in f:
        rule.set("filter", re.sub(r'\s*"vcc"\s*=\s*1', ' "pcc" = 1', f).rstrip() + ' OR "unesco" = 1')
        nb += 1
log.append("règle des communes labellisées corrigée (vcc → pcc, + unesco) : %d" % nb)

v = r.find("properties/Variables")
noms = [x.text for x in v.findall("variableNames/value")]
v.findall("variableValues/value")[noms.index("epes_modele_version")].text = "0.6"
with open(OUT, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + ET.tostring(r, encoding="unicode"))
print("\n".join(log))
