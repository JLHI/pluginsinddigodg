# -*- coding: utf-8 -*-
"""
Modèle Paysage éolien v0.11 → v0.12 (27/11/2026).

1. Carte 2-3-13 Contexte éolien : les couches DREAL (shapefiles du dossier Téléchargements, un schéma par région)
   sont remplacées par les données nationales de Géorisques (décision utilisateur du 27/11/2026), en REPRENANT LES
   STYLES EXISTANTS :
   - « l_eolien_mat_p_r75 » → « Mâts éoliens » (georisques_eolien_mat) : même couche (identifiant conservé), même
     symbole (rond + pictogramme éolienne) ; catégories calculées sur les champs Géorisques :
       En fonctionnement (etat_parc = En exploitation)                  symbole vert existant (« En fonctionnement »)
       Autorisé (statut Autorisé ou Déclaré, non encore en service)    symbole bleu existant (« Autorisé »)
       En instruction (statut En instruction)                          NOUVEAU : même symbole, orange
       En démantèlement (etat_parc = En démantèlement)                 NOUVEAU : même symbole, gris
   - « n_parc_eolien_s_r75 » → « Parcs éoliens » (georisques_eolien_parc) : même couche, sans symbole, mêmes
     étiquettes (Liberation Sans 8 gras, tampon blanc, couleurs des deux règles existantes) sur le nom du parc
     (nom_usuel), mêmes règles : parcs autorisés (non construits) et parcs en fonctionnement ; parcs en instruction
     et en démantèlement sans étiquette, comme avant.
   - « n_eolien_mats_oreol_r52 » et « n_eolien_parc_oreol_r52 » (doublons Pays de la Loire) : retirés.
2. Carte 2-3-01 (option --bd-carthage) : la couche « Cours d'eau (BD Carthage) » recréée le 27/11 (source corrigée,
   nouvel identifiant) est remise dans le thème 2-3-01 (visible) et dans la légende de la mise en page 2-3-01.
3. @epes_modele_version = 0.12.

Usage : python maj_modele_paysage_v012.py <modèle v0.11 .qgz> <sortie .qgz> [--bd-carthage]
"""
import base64
import copy
import os
import re
import sys
import zipfile

from lxml import etree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from maj_modeles_ei_v02 import lire_qgz, set_variable  # noqa: E402

MAT, PARC = "l_eolien_mat_p_r75", "n_parc_eolien_s_r75"
A_RETIRER = ("n_eolien_mats_oreol_r52", "n_eolien_parc_oreol_r52")
SOURCE = "../../../4-DATA VECTEUR/Milieu_humain/%s.gpkg|layername=%s"
EXPR_ETAT = ("CASE WHEN \"etat_parc\" = 'En exploitation' THEN 'En fonctionnement' "
             "WHEN \"etat_parc\" = 'En démantèlement' THEN 'En démantèlement' "
             "WHEN \"statut_parc\" = 'En instruction' THEN 'En instruction' "
             "WHEN \"statut_parc\" IN ('Autorisé', 'Déclaré') THEN 'Autorisé' END")
NOUVEAUX = [("En instruction", "237,145,33,255", "#ed9121"), ("En démantèlement", "150,150,150,255", "#969696")]
BD_CARTHAGE_ANCIEN = "bd_carthage_cours_d_eau_49ea3b0a_9df4_4b20_a2c0_272126f1ae84"


def couche(r, nom):
    return next(ml for ml in r.find("projectlayers") if ml.findtext("layername") == nom)


def retirer_couche(r, lid):
    """Couche et toutes ses références (arbre, ordre, légende, thèmes, réglages)."""
    n = 0
    for e in list(r.iter()):
        if not isinstance(e.tag, str) or e.getparent() is None:
            continue
        p = e.getparent()
        if (e.tag in ("layer-tree-layer", "layer-setting", "expanded-legend-nodes", "checked-legend-nodes")
                and e.get("id") == lid) or (e.tag == "layer" and e.get("id") == lid) \
                or (e.tag == "item" and p.tag == "custom-order" and (e.text or "") == lid):
            p.remove(e)
            n += 1
        elif e.tag == "legendlayer" and any(f.get("layerid") == lid for f in e.iter("legendlayerfile")):
            p.remove(e)
            n += 1
    for ml in list(r.find("projectlayers")):
        if ml.findtext("id") == lid:
            r.find("projectlayers").remove(ml)
            n += 1
    return n


def changer_source(ml, nomenc, nom):
    ml.find("datasource").text = SOURCE % (nomenc, nomenc)
    ml.find("layername").text = nom
    ml.find("provider").text = "ogr"
    for tag in ("fieldConfiguration", "aliases", "defaults", "constraints", "constraintExpressions"):
        e = ml.find(tag)
        if e is not None:
            for c in list(e):
                e.remove(c)
    atc = ml.find("attributetableconfig/columns")
    if atc is not None:
        for c in list(atc):
            atc.remove(c)
    cp = ml.find("customproperties/Option")
    for o in list(cp):
        if o.get("name") in ("epes_nom", "dualview/previewExpressions"):
            cp.remove(o)
    ET.SubElement(cp, "Option", value=nomenc, name="epes_nom", type="QString")
    pe = ml.find("previewExpression")
    if pe is not None:
        pe.text = '"nom_usuel"'


def recolorer(sym, couleur, fill):
    for lay in sym.findall("layer"):
        for o in lay.iter("Option"):
            if lay.get("class") == "SimpleMarker" and o.get("name") == "color":
                o.set("value", couleur)
            if lay.get("class") == "SvgMarker" and o.get("name") == "name" and o.get("value", "").startswith("base64:"):
                svg = base64.b64decode(o.get("value")[7:]).decode("utf-8")
                svg = re.sub(r'fill="#(38a800|384fef)"', 'fill="%s"' % fill, svg)
                o.set("value", "base64:" + base64.b64encode(svg.encode("utf-8")).decode())
        for prop in lay.iter("prop"):           # anciens formats
            if lay.get("class") == "SimpleMarker" and prop.get("k") == "color":
                prop.set("v", couleur)


def mats(r):
    ml = couche(r, MAT)
    changer_source(ml, "georisques_eolien_mat", "Mâts éoliens")
    ml.set("wkbType", "Point")
    rd = ml.find("renderer-v2")
    rd.set("attr", EXPR_ETAT)
    cats = rd.find("categories")
    vals = {c.get("value"): c for c in cats.findall("category")}
    vals["CO"].set("value", "En fonctionnement")
    vals["CO"].set("label", "En fonctionnement")
    vals["NCO"].set("value", "Autorisé")
    vals["NCO"].set("label", "Autorisé")
    syms = rd.find("symbols")
    modele = next(s for s in syms.findall("symbol") if s.get("name") == vals["CO"].get("symbol"))
    for i, (lib, couleur, fill) in enumerate(NOUVEAUX):
        nom = str(len(syms.findall("symbol")))
        s = copy.deepcopy(modele)
        s.set("name", nom)
        recolorer(s, couleur, fill)
        syms.append(s)
        c = copy.deepcopy(vals["CO"])
        c.set("value", lib)
        c.set("label", lib)
        c.set("symbol", nom)
        if c.get("uuid"):
            import uuid
            c.set("uuid", "{%s}" % uuid.uuid4())
        cats.append(c)


def parcs(r):
    ml = couche(r, PARC)
    changer_source(ml, "georisques_eolien_parc", "Parcs éoliens")
    filtres = {"autorise": "\"statut_parc\" IN ('Autorisé', 'Déclaré') AND coalesce(\"etat_parc\", '') NOT IN "
                           "('En exploitation', 'En démantèlement')",
               "en fonctionnement": "\"etat_parc\" = 'En exploitation'"}
    for rule in ml.find("labeling").iter("rule"):
        f = rule.get("filter") or ""
        cle = "en fonctionnement" if "fonctionnement" in f else "autorise"
        rule.set("filter", filtres[cle])
    for ts in ml.find("labeling").iter("text-style"):
        ts.set("fieldName", "nom_usuel")


def bd_carthage(r):
    nouveau = next(ml.findtext("id") for ml in r.find("projectlayers")
                   if "bdcarthage_troncon.gpkg" in (ml.findtext("datasource") or ""))
    fait = []
    for p in r.iter("visibility-preset"):
        if p.get("name", "").startswith("2-3-01") and not any(l.get("id") == nouveau for l in p.findall("layer")):
            ET.SubElement(p, "layer", style="défaut", id=nouveau, visible="1", expanded="1")
            ET.SubElement(p, "expanded-legend-nodes", id=nouveau)
            fait.append("thème %s" % p.get("name"))
    for lay in r.iter("Layout"):
        if lay.get("name", "").startswith("2-3-01"):
            for e in lay.iter():
                if isinstance(e.tag, str) and e.get("id") == BD_CARTHAGE_ANCIEN:
                    e.set("id", nouveau)
                    fait.append("légende %s" % lay.get("name"))
    return fait


def main(entree, sortie, carthage):
    r, autres, nom_qgs = lire_qgz(entree)
    for n in A_RETIRER:
        lid = couche(r, n).findtext("id")
        print("retirée : %s (%d éléments)" % (n, retirer_couche(r, lid)))
    mats(r)
    parcs(r)
    if carthage:
        print("BD Carthage :", bd_carthage(r))
    set_variable(r, "epes_modele_version", "0.12")
    t = ET.tostring(r, encoding="unicode")
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as zo:
        zo.writestr(nom_qgs, "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + t)
        for k, d in autres.items():
            zo.writestr(k, d)
    print("écrit :", sortie)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(a) != 2:
        sys.exit(__doc__)
    main(a[0], a[1], "--bd-carthage" in sys.argv)
