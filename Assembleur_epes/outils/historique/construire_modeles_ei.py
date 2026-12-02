# -*- coding: utf-8 -*-
"""
Construction (25/11/2026) des modèles de conception « 03 - État initial » à partir du projet global
_100xxxxx_nom_projet_epes.qgz (J. Fortin, 13/10/2026), un modèle par Segment / Produit / Chapitre
(règle utilisateur du 25/11/2026) :

  eie_eolien_ei  : EIE / Eolien / 03 - État initial  → 8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_eolien.qgz
  eie_pv_ei      : EIE / PV / 03 - État initial      → 8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_pv.qgz
  paysage_pv_ei  : Paysage / PV / 03 - État initial  → 8-PROJETS QGIS/3_Etat_Initial/Paysage/_MODELE_ei_paysage_pv.qgz

Pour chaque modèle (le projet global n'est pas modifié) :
  - arbre : [PROJET], [ADMINISTRATIF & ETIQUETTES], [FOND RASTER], (POUR ENCART), (POUR LEGENDE), (TEMPLATE) et,
    dans [CARTES], le seul groupe « 03 - État initial › <Segment> » ; les cartes propres au produit (sous-groupes
    Eolien / PV) y sont remontées, celles de l'autre produit et l'ancienne version Paysage éolien sont retirées ;
    les groupes vides des cartes du catalogue sont conservés (cartes « à concevoir ») ;
  - mises en page et thèmes : gabarits GALET + cartes du Segment / Produit / Chapitre (en cas de numéro partagé,
    celle dont l'intitulé est celui du catalogue pour le produit) ;
  - couches hors de l'arbre retenu supprimées (projet, ordre, thèmes, mises en page) ; « (ETI) Sous-couche (IGN) »
    (PostGIS direct, inutilisée) retirée comme dans le modèle Paysage éolien ;
  - sources : chemins relatifs recalculés pour le nouvel emplacement (2 niveaux plus bas) ; « ./4-DATA … » (copie
    parasite dans 8-PROJETS QGIS) ramené à la donnée de la mission ; ZIP de Largeasse ramenée à la ZIP de la mission ;
  - clé epes_nom = nom du fichier de données (minuscules) pour les couches de cartes ;
  - variables epes_modele, epes_modele_version (0.1).

Usage : python construire_modeles_ei.py <projet global .qgz> <catalogue_export.json> <racine sortie (4-MODELES DE CONCEPTION)>
Écrit aussi <racine>/_construction_modeles_ei.json (couches, sources, fichiers de données à copier).
"""
import copy
import json
import os
import re
import sys
import zipfile

from lxml import etree

VOLETS = [
    {"volet": "eie_eolien_ei", "segment": "EIE", "produit": "Eolien", "dossier": "8-PROJETS QGIS/3_Etat_Initial/MP-MH",
     "fichier": "_MODELE_ei_eie_eolien.qgz"},
    {"volet": "eie_pv_ei", "segment": "EIE", "produit": "PV", "dossier": "8-PROJETS QGIS/3_Etat_Initial/MP-MH",
     "fichier": "_MODELE_ei_eie_pv.qgz"},
    {"volet": "paysage_pv_ei", "segment": "Paysage", "produit": "PV", "dossier": "8-PROJETS QGIS/3_Etat_Initial/Paysage",
     "fichier": "_MODELE_ei_paysage_pv.qgz"},
]
CHAPITRE = "03 - État initial"
GARDER_RACINE = ("__________[PROJET]", "__________[ADMINISTRATIF & ETIQUETTES]", "__________[CARTES]",
                 "__________[FOND RASTER]", "(POUR ENCART)", "(POUR LEGENDE)", "(TEMPLATE)")
RETIRER_COUCHES = ("(ETI) Sous-couche (IGN)",)
RE_N = re.compile(r"^\s*(\d+-\d+-\d+)")
ZIP_MISSION = "4-DATA VECTEUR/Projet/zip.shp"


def num(nom):
    m = RE_N.match(nom or "")
    return m.group(1) if m else None


def norm(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def titre(nom):
    return nom.split("-", 3)[-1].split(" - ", 1)[-1] if " - " in nom else nom


def set_prop(ml, key, val):
    cpp = ml.find("customproperties")
    if cpp is None:
        cpp = etree.SubElement(ml, "customproperties")
    m = cpp.find("Option")
    if m is None:
        m = etree.SubElement(cpp, "Option", type="Map")
    for o in m.findall("Option"):
        if o.get("name") == key:
            m.remove(o)
    etree.SubElement(m, "Option", type="QString", name=key, value=val)


def set_variable(root, nom, valeur):
    v = root.find("properties/Variables")
    noms, vals = v.find("variableNames"), v.find("variableValues")
    for i, e in enumerate(noms):
        if e.text == nom:
            vals[i].text = valeur
            return
    etree.SubElement(noms, "value").text = nom
    etree.SubElement(vals, "value").text = valeur


def construire(qgs_xml, cat, v, rapport):
    root = etree.fromstring(qgs_xml)
    cartes = {c["n_carte"]: c for c in cat["cartes"] if c["segment"] == v["segment"] and c["produit"] == v["produit"]
              and c["chapitre"] == CHAPITRE and c.get("version") in (None, v.get("version"))}
    arbre = root.find("layer-tree-group")
    # ---- racine de l'arbre
    for g in list(arbre):
        if g.tag == "layer-tree-group" and g.get("name") not in GARDER_RACINE:
            arbre.remove(g)
    gc = next(g for g in arbre if g.get("name") == "__________[CARTES]")
    chap = next(g for g in gc if g.tag == "layer-tree-group" and g.get("name") == CHAPITRE)
    seg = next(g for g in chap if g.tag == "layer-tree-group" and g.get("name") == v["segment"])
    for g in list(gc):
        if g.tag == "layer-tree-group" and g is not chap:
            gc.remove(g)
    for g in list(chap):
        if g.tag == "layer-tree-group" and g is not seg:
            chap.remove(g)
    # cartes du produit remontées ; autre produit et cartes hors catalogue retirées
    for sous in [g for g in seg if g.tag == "layer-tree-group" and not num(g.get("name"))]:
        idx = list(seg).index(sous)
        if sous.get("name") == v["produit"]:
            for k in list(sous):
                seg.insert(idx, k)
                idx += 1
        seg.remove(sous)
    retirees = []
    for g in [g for g in seg if g.tag == "layer-tree-group"]:
        n = num(g.get("name"))
        if n not in cartes:
            retirees.append(g.get("name"))
            seg.remove(g)
    # ordre des cartes par numéro
    groupes = sorted([g for g in seg if g.tag == "layer-tree-group"], key=lambda g: [int(x) for x in num(g.get("name")).split("-")])
    for g in groupes:
        seg.remove(g)
    for g in groupes:
        seg.append(g)
    absentes = sorted(set(cartes) - {num(g.get("name")) for g in groupes})
    # ---- couches retenues
    for e in list(arbre.iter("layer-tree-layer")):
        if e.get("name") in RETIRER_COUCHES:
            e.getparent().remove(e)
    garder = {e.get("id") for e in arbre.iter("layer-tree-layer")}
    pl = root.find("projectlayers")
    supprimees = []
    for ml in list(pl):
        if ml.findtext("id") not in garder:
            supprimees.append(ml.findtext("layername"))
            pl.remove(ml)
    for e in list(root.iter("item")):                  # ordre des couches personnalisé
        if e.getparent() is not None and e.getparent().tag == "custom-order" and e.text not in garder:
            e.getparent().remove(e)
    for e in list(root.iter("legendlayer")):
        lf = e.find(".//legendlayerfile")
        if lf is not None and lf.get("layerid") not in garder:
            e.getparent().remove(e)
    # ---- mises en page et thèmes
    def retenu(nom):
        n = num(nom)
        if n is None:
            return nom.startswith("00 - ")
        if n not in cartes:
            return False
        meme = [x for x in noms_tous if num(x) == n]
        if len(meme) > 1:                              # numéro partagé : intitulé du catalogue du produit
            return norm(titre(nom)) == norm(cartes[n]["intitule"])
        return True
    lay = root.find("Layouts")
    noms_tous = [l.get("name") for l in lay]
    mep = []
    for l in list(lay):
        if retenu(l.get("name")):
            mep.append(l.get("name"))
        else:
            lay.remove(l)
    vp = root.find("visibility-presets")
    noms_tous = [p.get("name") for p in vp]
    themes = []
    for p in list(vp):
        nom = p.get("name")
        if num(nom) and " - " not in nom:              # « 2-3-06 Trame viaire… » : séparateur normalisé
            p.set("name", re.sub(r"^(\d+-\d+-\d+)\s+", r"\1 - ", nom))
        if retenu(p.get("name")) and num(p.get("name")):
            themes.append(p.get("name"))
            for e in list(p.iter("layer")) + list(p.iter("checked-legend-nodes")):
                if e.get("id") and e.get("id") not in garder:
                    e.getparent().remove(e)
        else:
            vp.remove(p)
    # mises en page : références de couches supprimées (jeux de couches verrouillés)
    for e in list(root.find("Layouts").iter("Layer")):
        if e.text and e.text not in garder and e.getparent() is not None and e.getparent().tag == "LayerSet":
            e.getparent().remove(e)
    # ---- sources et clés
    sources, a_copier = [], set()
    for ml in pl:
        prov, ds = ml.findtext("provider"), ml.find("datasource")
        if prov != "ogr" or ds is None or not ds.text:
            continue
        chemin, _, reste = ds.text.partition("|")
        if "Largeasse" in chemin and chemin.endswith("Projet/zip.shp"):
            nouveau = "../../../" + ZIP_MISSION
        elif chemin.startswith("./4-DATA"):
            nouveau = "../../../" + chemin[2:]
        elif chemin.startswith("../4-DATA") or chemin.startswith("../2-DATA") or chemin.startswith("../3-DATA") \
                or chemin.startswith("../7-PROJETS"):
            nouveau = "../../" + chemin
        elif chemin.startswith("../"):
            nouveau = "../../" + chemin                # hors mission (ex. Téléchargements) : même cible, signalé
        else:
            nouveau = chemin
        ds.text = nouveau + ("|" + reste if reste else "")
        rel = os.path.normpath(os.path.join(v["dossier"], nouveau)).replace("\\", "/")
        hors = rel.startswith("..")
        sources.append({"couche": ml.findtext("layername"), "source": rel, "hors_mission": hors})
        if not hors:
            a_copier.add(rel)
    ids_cartes = {e.get("id") for e in seg.iter("layer-tree-layer")}
    for ml in pl:
        if ml.findtext("id") in ids_cartes and ml.findtext("provider") == "ogr":
            stem = os.path.splitext(os.path.basename(ml.findtext("datasource").split("|")[0]))[0].lower()
            set_prop(ml, "epes_nom", "zip" if stem == "zip" else stem)
        elif ml.findtext("layername") == "Zone d'implantation potentielle":
            set_prop(ml, "epes_nom", "zip")
    set_variable(root, "epes_modele", v["volet"])
    set_variable(root, "epes_modele_version", "0.1")
    rapport[v["volet"]] = {
        "segment": v["segment"], "produit": v["produit"], "chapitre": CHAPITRE,
        "modele": v["dossier"] + "/" + v["fichier"],
        "cartes_du_catalogue": len(cartes), "groupes_de_cartes": [g.get("name").replace("\n", " ") for g in groupes],
        "cartes_du_catalogue_sans_groupe": absentes, "groupes_retires": retirees,
        "mises_en_page": mep, "themes": themes, "couches": len(pl), "couches_supprimees": len(supprimees),
        "sources_fichiers": sources, "fichiers_de_donnees": sorted(a_copier),
    }
    return etree.tostring(root, xml_declaration=False, encoding="utf-8", doctype="<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>")


def main(qgz, cat_p, sortie):
    z = zipfile.ZipFile(qgz)
    nom_qgs = next(n for n in z.namelist() if n.endswith(".qgs"))
    xml = z.read(nom_qgs)
    autres = {n: z.read(n) for n in z.namelist() if n != nom_qgs}
    cat = json.load(open(cat_p, encoding="utf-8"))
    rapport = {}
    for v in VOLETS:
        out = construire(xml, cat, v, rapport)
        d = os.path.join(sortie, v["dossier"])
        os.makedirs(d, exist_ok=True)
        cible = os.path.join(d, v["fichier"])
        if os.path.exists(cible):
            sys.exit("existe déjà : " + cible)
        base = os.path.splitext(v["fichier"])[0]
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as zo:
            zo.writestr(base + ".qgs", out)
            for n, data in autres.items():
                zo.writestr(n, data)
        r = rapport[v["volet"]]
        print("%-14s %2d groupes de cartes, %2d mises en page, %2d thèmes, %3d couches (%d retirées), %d fichiers de données"
              % (v["volet"], len(r["groupes_de_cartes"]), len(r["mises_en_page"]), len(r["themes"]), r["couches"],
                 r["couches_supprimees"], len(r["fichiers_de_donnees"])))
    with open(os.path.join(sortie, "_construction_modeles_ei.json"), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
