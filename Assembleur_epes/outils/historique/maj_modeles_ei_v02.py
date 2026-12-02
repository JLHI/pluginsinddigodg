# -*- coding: utf-8 -*-
"""Modèles EIE éolien, EIE PV et Paysage PV – état initial : v0.1 → v0.2 (25/11/2026).

Décisions utilisateur du 25/11/2026 : toutes les données en GeoPackage, noms du Listing données ; GR = ffr_gr
(extracteur) ; captages = carteaux_aep / carteaux_aep_ppr / carteaux_aep_ppe ; EIE : cartes à 500 m autour de la
ZIP ; Paysage PV : même fonctionnement que l'éolien avec la seule AEPE.

  - sources : shapefiles remplacés par les GeoPackage de l'arborescence (même structure de champs, sauf GR → ffr_gr,
    style à symbole unique) ; ZVI de test (vide) → 7-PROJETS WINDPRO/zvi_prediag.shp (convention de l'éolien) ;
    clé epes_nom mise à jour ;
  - ZIP : la couche « zip » (doublon) est retirée ; les expressions utilisent @lyr_zip (couche « Zone
    d'implantation potentielle ») ;
  - emprises (rectangle englobant, sans tampon : ouverture rapide, cf. modèle Paysage v0.7) :
      EIE : ZIP + 500 m ; Paysage PV : AEPE + @epes_marge_carte_m (à défaut ZIP + périmètre), comme le Paysage
      éolien ; encart : départements du projet + 1 km ;
  - Paysage PV : couche « Aires d'étude paysagères » (consultant, paysage_travail.gpkg|aep) reprise du modèle
    Paysage éolien, ajoutée au groupe [PROJET] et visible dans les thèmes ; variables lyr_aires, epes_marge_carte_m ;
  - images : flèche du nord (expression inactive vers C:/INDDIGO retirée), hachures des masques et motif de la
    légende « Occupation du sol » repris du modèle Paysage éolien (SVG intégrés) ;
  - clés epes_nom des départements et des chefs-lieux identiques au Paysage éolien (ign_departement,
    ign_chef_lieux : le plugin y lit les départements et régions du projet) ;
  - attribut « source » des nœuds de l'arbre et des légendes aligné sur la source de la couche ;
  - epes_modele_version = 0.2.

Usage : python maj_modeles_ei_v02.py <dossier 4-MODELES DE CONCEPTION (lecture)> <dossier de sortie> <modèle Paysage éolien .qgz>
"""
import copy
import os
import re
import sys
import zipfile

from lxml import etree as ET

MODELES = {
    "eie_eolien_ei": ("8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_eolien.qgz", "EIE"),
    "eie_pv_ei": ("8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_pv.qgz", "EIE"),
    "paysage_pv_ei": ("8-PROJETS QGIS/3_Etat_Initial/Paysage/_MODELE_ei_paysage_pv.qgz", "PAYSAGE"),
}
P = "../../../4-DATA VECTEUR/"
SOURCES = {   # fin du chemin actuel -> (nouvelle source, epes_nom)
    "Milieu_humain/GR.shp": (P + "Tourisme/ffr_gr.gpkg|layername=ffr_gr", "ffr_gr"),
    "Milieu_physique/Bd_carthage_cours_d_eau.shp": (P + "Milieu_naturel/bdcarthage_troncon.gpkg|layername=bdcarthage_troncon", "bdcarthage_troncon"),
    "Milieu_physique/Bd_Topage_plan_d_eau.shp": (P + "Milieu_naturel/bdtopage_plan_deau.gpkg|layername=bdtopage_plan_deau", "bdtopage_plan_deau"),
    "Milieu_humain/bdtopage_plan_deau.shp": (P + "Milieu_naturel/bdtopage_plan_deau.gpkg|layername=bdtopage_plan_deau", "bdtopage_plan_deau"),
    "Milieu_humain/dgs_carteaux_ppi.shp": (P + "Milieu_humain/carteaux_aep.gpkg|layername=carteaux_aep", "carteaux_aep"),
    "Milieu_humain/dgs_carteaux_ppr.shp": (P + "Milieu_humain/carteaux_aep_ppr.gpkg|layername=carteaux_aep_ppr", "carteaux_aep_ppr"),
    "Milieu_humain/dgs_carteaux_ppe.shp": (P + "Milieu_humain/carteaux_aep_ppe.gpkg|layername=carteaux_aep_ppe", "carteaux_aep_ppe"),
    "Milieu_physique/Cavites_souterraines.shp": (P + "Milieu_physique/georisques_alea_cavites_souterraines.gpkg|layername=georisques_alea_cavites_souterraines",
                                                 "georisques_alea_cavites_souterraines"),
    "Paysage/ZVI_prediag_test.shp": ("../../../7-PROJETS WINDPRO/zvi_prediag.shp", "zvi_prediag"),
    "Milieu_humain/on3v_vv.gpkg": (P + "Tourisme/on3v_vv.gpkg|layername=on3v_vv", "on3v_vv"),   # dossier de l'extracteur
}
ZIP_EIE = """-- Emprise : ZIP + 500 m (calcul sur le rectangle englobant, sans tampon)
{f}(transform(aggregate(@lyr_zip, 'collect', $geometry), layer_property(@lyr_zip, 'crs'), @map_crs)) {s} 500"""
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


def lire_qgz(p):
    z = zipfile.ZipFile(p)
    n = next(x for x in z.namelist() if x.endswith(".qgs"))
    return ET.fromstring(z.read(n), ET.XMLParser(huge_tree=True)), {x: z.read(x) for x in z.namelist() if x != n}, n


def set_prop(ml, key, val):
    cpp = ml.find("customproperties")
    if cpp is None:
        cpp = ET.SubElement(ml, "customproperties")
    m = cpp.find("Option")
    if m is None:
        m = ET.SubElement(cpp, "Option", type="Map")
    for o in m.findall("Option"):
        if o.get("name") == key:
            m.remove(o)
    ET.SubElement(m, "Option", type="QString", name=key, value=val)


def set_variable(r, nom, valeur):
    v = r.find("properties/Variables")
    noms, vals = v.find("variableNames"), v.find("variableValues")
    for i, e in enumerate(noms):
        if e.text == nom:
            vals[i].text = valeur
            return
    ET.SubElement(noms, "value", type="QString").text = nom
    ET.SubElement(vals, "value", type="QString").text = valeur


def svg_de(r, couche):
    for m in r.findall("projectlayers/maplayer"):
        if m.findtext("layername") == couche:
            for o in m.iter("Option"):
                if o.get("name") == "svgFile" and (o.get("value") or "").startswith("base64:"):
                    return o.get("value")


def retirer_couche(r, lid):
    for m in list(r.find("projectlayers")):
        if m.findtext("id") == lid:
            r.find("projectlayers").remove(m)
    for e in list(r.iter()):
        if e.getparent() is None:
            continue
        if (e.tag == "layer-tree-layer" and e.get("id") == lid) or (e.tag == "item" and e.text == lid) \
                or (e.tag == "layer" and e.get("id") == lid) or (e.tag == "Layer" and e.text == lid):
            e.getparent().remove(e)


def maj(r, volet, segment, eol, n):
    pl = r.find("projectlayers")
    # ---- sources
    for ml in pl:
        ds = ml.find("datasource")
        if ml.findtext("provider") != "ogr" or ds is None or not ds.text:
            continue
        chemin = ds.text.split("|")[0]
        for fin, (src, cle) in SOURCES.items():
            if chemin.endswith(fin):
                ds.text = src
                set_prop(ml, "epes_nom", cle)
                n["sources"] += 1
    # ---- clés des couches administratives alignées sur le modèle Paysage éolien (départements, chefs-lieux)
    for ml in pl:
        cle = {"Departement": "ign_departement", "(ETI) Normal (IGN)": "ign_chef_lieux"}.get(ml.findtext("layername"))
        if cle:
            set_prop(ml, "epes_nom", cle)
            n["cles_admin"] = n.get("cles_admin", 0) + 1
    # ---- ZIP : couche « zip » en double retirée, @lyr_zip
    zips = [m for m in pl if (m.findtext("datasource") or "").split("|")[0].endswith("Projet/zip.shp")]
    garder = next((m for m in zips if m.findtext("layername") == "Zone d'implantation potentielle"), None)
    for m in zips:
        if m is not garder:
            retirer_couche(r, m.findtext("id"))
            n["zip_retiree"] += 1
    set_variable(r, "lyr_zip", "Zone d'implantation potentielle")
    # ---- Paysage PV : aires d'étude reprises du modèle Paysage éolien
    if segment == "PAYSAGE":
        aires_eol = next(m for m in eol.findall("projectlayers/maplayer") if m.findtext("layername") == "Aires d'étude paysagères")
        nid = aires_eol.findtext("id")
        if not any(m.findtext("id") == nid for m in pl):
            pl.append(copy.deepcopy(aires_eol))
            ltl_eol = next(e for e in eol.iter("layer-tree-layer") if e.get("id") == nid)
            gp = next(g for g in r.find("layer-tree-group") if g.get("name") == "__________[PROJET]")
            gp.insert(0, copy.deepcopy(ltl_eol))
            co = r.find("layer-tree-group/custom-order")
            if co is not None:
                it = ET.Element("item")
                it.text = nid
                co.insert(0, it)
            for p in r.iter("visibility-preset"):
                ly = p.find("layer")
                nouv = ET.Element("layer", id=nid, visible="1", style="défaut", expanded="1")
                if ly is not None:
                    ly.addprevious(nouv)
                else:
                    p.append(nouv)
                n["themes_aires"] += 1
            set_variable(r, "lyr_aires", "Aires d'étude paysagères")
            set_variable(r, "epes_marge_carte_m", "500")
            n["aires"] += 1
    # ---- emprises des cartes
    for opt in r.iter("Option"):
        nom = opt.get("name") or ""
        if not (nom.startswith("dataDefinedMap") and nom[-4:] in ("XMin", "XMax", "YMin", "YMax")):
            continue
        ex = next((o for o in opt if o.get("name") == "expression"), None)
        if ex is None or "buffer(" not in (ex.get("value") or ""):
            continue
        e = ex.get("value")
        f, s = nom[-4].lower() + "_" + nom[-3:].lower(), "-" if nom.endswith("Min") else "+"
        if "Département Encart" in e:
            ex.set("value", ENCART.format(f=f, s=s))
            n["encart"] += 1
        elif "'zip'" in e:
            ex.set("value", (AIRES if segment == "PAYSAGE" else ZIP_EIE).format(f=f, s=s))
            n["emprise"] += 1
        else:
            sys.exit("%s : expression d'emprise non reconnue : %s" % (volet, e[:150]))
    # ---- images
    occ, masque = svg_de(eol, "Occupation du sol"), svg_de(eol, "Template - (MASQUE)")
    for ml in pl:
        nomc = ml.findtext("layername")
        for o in ml.iter("Option"):
            if o.get("name") != "svgFile":
                continue
            v = o.get("value") or ""
            if "waves_blue2.svg" in v and nomc == "Occupation du sol":
                o.set("value", occ)
                n["svg"] += 1
            elif "hachures.svg" in v and nomc.startswith("Template - (MASQUE"):
                o.set("value", masque)
                n["svg"] += 1
    for p in list(r.iter("Option")):
        if p.get("type") == "Map" and p.get("name") in ("file", "name", "dataDefinedSource", "source"):
            v = {x.get("name"): x.get("value") or "" for x in p}
            if "C:/INDDIGO" in v.get("expression", ""):
                p.getparent().remove(p)
                n["dd_retirees"] += 1
    # attribut « source » des nœuds d'arbre et de légende aligné sur la source de la couche
    src = {m.findtext("id"): m.findtext("datasource") for m in r.find("projectlayers")}
    for e in r.iter():
        if isinstance(e.tag, str) and e.get("source") is not None and e.get("id") in src and e.get("source") != src[e.get("id")]:
            e.set("source", src[e.get("id")])
            n["sources_noeuds"] = n.get("sources_noeuds", 0) + 1
    set_variable(r, "epes_modele_version", "0.2")


def main(entree, sortie, eol_qgz):
    eol, _, _ = lire_qgz(eol_qgz)
    for volet, (rel, seg) in MODELES.items():
        r, autres, nom_qgs = lire_qgz(os.path.join(entree, rel))
        n = dict.fromkeys(("sources", "zip_retiree", "aires", "themes_aires", "emprise", "encart", "svg", "dd_retirees"), 0)
        maj(r, volet, seg, eol, n)
        t = ET.tostring(r, encoding="unicode")
        reste = {k: t.count(k) for k in ("C:/INDDIGO", ".shp", "'zip'", "waves_blue2", "hachures.svg", "S03_005")}
        cible = os.path.join(sortie, rel)
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as zo:
            zo.writestr(nom_qgs, "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + t)
            for k, d in autres.items():
                zo.writestr(k, d)
        print(volet, n, "| restants :", reste)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
