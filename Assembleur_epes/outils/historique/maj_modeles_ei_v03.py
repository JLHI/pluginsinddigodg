# -*- coding: utf-8 -*-
"""
Modèles de conception v0.2 → v0.3 (26/11/2026) : couches renommées selon la nomenclature du Listing données.

Règle (accord utilisateur du 26/11/2026) : une couche dont le nom est un nom de fichier (pas un libellé de
légende) porte la nomenclature de sa donnée (colonne « Nomenclature » du Listing = nom du fichier / de la couche
interne). En v0.2, les sources de certaines couches avaient été changées sans renommer la couche ; deux couches
de route étaient sans nom.

Nœuds d'arbre au nom différent de leur couche alignés (ex. « carte OACI-VFR 2026 », nœud sans nom).
Pour chaque couche : <layername> de la couche, nom des nœuds de l'arbre et des légendes de mises en page
(attribut name des éléments portant son identifiant), ancienne légende (<legendlayer>). Aucun identifiant de
couche n'est modifié (thèmes, mises en page et jointures inchangés). epes_modele_version = 0.3.
Vérifié avant : les anciens noms n'apparaissent dans aucune expression (seulement arbre et légende).

Usage : python maj_modeles_ei_v03.py <dossier 4-MODELES DE CONCEPTION source> <dossier de sortie>
"""
import os
import re
import sys
import zipfile

from lxml import etree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from maj_modeles_ei_v02 import lire_qgz, set_variable  # noqa: E402

MODELES = {
    "8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_eolien.qgz": None,
    "8-PROJETS QGIS/3_Etat_Initial/MP-MH/_MODELE_ei_eie_pv.qgz": None,
    "8-PROJETS QGIS/3_Etat_Initial/Paysage/_MODELE_ei_paysage_pv.qgz": None,
}
ANCIENS = {"dgs_carteaux_ppi", "dgs_carteaux_ppr", "dgs_carteaux_ppe", "Cavites_souterraines",
           "Bd_Topage_plan_d_eau", "Bd_carthage_cours_d_eau", ""}


def nomenclature(datasource):
    """Nom de la couche interne (|layername=…), sinon nom du fichier sans extension."""
    m = re.search(r"layername=([^|&]+)", datasource or "")
    if m:
        return m.group(1)
    return os.path.splitext(os.path.basename((datasource or "").split("|")[0]))[0]


def renommer(r):
    faits = []
    for ml in r.find("projectlayers"):
        ancien = ml.findtext("layername") or ""
        src = ml.findtext("datasource") or ""
        if ancien not in ANCIENS or not src.startswith("../"):
            continue
        nouveau = nomenclature(src)
        if not nouveau or nouveau == ancien:
            continue
        lid = ml.findtext("id")
        ml.find("layername").text = nouveau
        n_noeuds = 0
        for e in r.iter():
            if not isinstance(e.tag, str):
                continue
            if e.get("id") == lid and e.get("name") is not None:        # arbre, légendes des mises en page
                e.set("name", nouveau)
                n_noeuds += 1
            if e.tag == "legendlayer":                                   # ancienne légende du projet
                f = e.find("filegroup/legendlayerfile")
                if f is not None and f.get("layerid") == lid:
                    e.set("name", nouveau)
                    n_noeuds += 1
        faits.append((ancien or "(sans nom)", nouveau, lid, n_noeuds))
    # nœuds d'arbre dont le nom diffère de celui de la couche (ex. carte OACI-VFR 2026 : nœud sans nom)
    noms = {ml.findtext("id"): ml.findtext("layername") or "" for ml in r.find("projectlayers")}
    for ml in r.find("projectlayers"):          # couche sans nom (flux web) : nom de son nœud d'arbre
        lid = ml.findtext("id")
        if not noms[lid]:
            n = next((e.get("name") for e in r.iter("layer-tree-layer") if e.get("id") == lid and e.get("name")), None)
            if n:
                ml.find("layername").text = noms[lid] = n
                faits.append(("(couche sans nom)", n, lid, 0))
    for e in r.iter("layer-tree-layer"):
        lid = e.get("id")
        if lid in noms and noms[lid] and e.get("name") != noms[lid]:
            faits.append((e.get("name") or "(nœud sans nom)", noms[lid], lid, 1))
            e.set("name", noms[lid])
    set_variable(r, "epes_modele_version", "0.3")
    return faits


def main(entree, sortie):
    for rel in MODELES:
        r, autres, nom_qgs = lire_qgz(os.path.join(entree, rel))
        faits = renommer(r)
        t = ET.tostring(r, encoding="unicode")
        restes = [n for n in ANCIENS if n and ('name="%s"' % n in t or ">%s<" % n in t)]
        cible = os.path.join(sortie, rel)
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as zo:
            zo.writestr(nom_qgs, "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + t)
            for k, d in autres.items():
                zo.writestr(k, d)
        print(os.path.basename(rel))
        for a, n, lid, k in faits:
            print("   %-25s → %-40s (%d nœud(s) d'arbre / de légende)" % (a, n, k))
        print("   anciens noms restants :", restes or "aucun")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
