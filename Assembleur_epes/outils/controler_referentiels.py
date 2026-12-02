# -*- coding: utf-8 -*-
"""
Contrôle croisé des trois référentiels de l'option C :
  3-REGISTRE/catalogue_export.json  ·  2-BIBLIOTHEQUE/<volet>/  ·  3-REGISTRE/registre.json

Écrit RAPPORT_CONTROLE.md à la racine de PROJET QGIS EPES. Codes :
  BLOQUANT  : empêcherait une génération correcte (à corriger avant publication)
  A_FAIRE   : travail connu, non bloquant (carte à concevoir, donnée à automatiser…)
  INFO      : écart à arbitrer (nommage, doublon possible)

Usage :
    python controler_referentiels.py <dossier PROJET QGIS EPES>
"""
import datetime
import glob
import json
import os
import re
import sys

JETON_LYR = re.compile(r"\{\{lyr:([^}]+)\}\}")
JETON_PICTO = re.compile(r"\{\{picto:([a-z0-9_]+)\}\}")


def _chemin(racine, cle, defaut, *suite):
    """Dossier partagé de PROJET QGIS EPES : celui de chemins.json (epes_chemins, 02/12/2026) quand racine est la
    racine retenue par la chaîne, sinon le nom habituel sous racine."""
    try:
        import epes_chemins as ch
        if os.path.normcase(os.path.abspath(racine)) == os.path.normcase(os.path.abspath(ch.RACINE)):
            return os.path.join(ch.dossier(cle), *suite)
    except (ImportError, SystemExit):
        pass
    return os.path.join(racine, defaut, *suite)


def lire(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def controler(racine):
    cat = lire(_chemin(racine, "registre", "3-REGISTRE", "catalogue_export.json"))
    reg = lire(_chemin(racine, "registre", "3-REGISTRE", "registre.json"))
    par_id = {c["id_carte"]: c for c in cat["cartes"]}
    res = []   # (niveau, référentiel, objet, message)
    ok = []

    def ajout(niv, ref, obj, msg):
        res.append((niv, ref, obj, msg))

    for vj in sorted(glob.glob(_chemin(racine, "bibliotheque", "2-BIBLIOTHEQUE", "*", "volet.json"))):
        dv = os.path.dirname(vj)
        volet = lire(vj)
        nom_v = volet["volet"]
        communes = lire(os.path.join(dv, "communs", "couches_communes.json"))
        cles_communes = {c["cle"] for c in communes}
        pictos = lire(os.path.join(dv, "communs", "pictos", "pictos.json"))
        cartes = [lire(p) for p in sorted(glob.glob(os.path.join(dv, "cartes", "*", "carte.json")))]
        toutes_cles = set(cles_communes) | {c["cle"] for k in cartes for c in k["couches"]}

        # catalogue ↔ bibliothèque
        for k in cartes:
            idc = k["id_carte"]
            lc = par_id.get(idc)
            if not lc:
                ajout("BLOQUANT", "catalogue", idc, "dossier de carte sans ligne dans le catalogue")
                continue
            if lc["n_carte"] != k["n_carte"]:
                ajout("BLOQUANT", "catalogue", idc, "N° différent : catalogue %s, bibliothèque %s" % (lc["n_carte"], k["n_carte"]))
            if k["etat_dans_le_modele"] != "complète":
                ajout("A_FAIRE", "bibliothèque", idc, k["etat_dans_le_modele"])
            if k.get("a_reprendre"):
                for x in k["a_reprendre"]:
                    ajout("A_FAIRE", "bibliothèque", idc, x)
        for c in cat["cartes"]:
            if c.get("version") not in (None, volet.get("version_catalogue")):
                continue                 # autre version des mêmes cartes (ex. ancienne version Paysage)
            if c.get("segment") == volet["segment"] and c.get("produit") == volet["produit"] and c["id_carte"] not in {k["id_carte"] for k in cartes}:
                if c.get("chapitre") == "03 - État initial":
                    ajout("A_FAIRE", "bibliothèque", c["id_carte"], "carte du catalogue sans dossier (« %s »)" % c["intitule"])

        # bibliothèque ↔ registre
        for k in [{"id_carte": "communs", "couches": communes, "recettes": []}] + cartes:
            for c in k["couches"]:
                d = c.get("donnee")
                if d and d not in reg["donnees"]:
                    ajout("BLOQUANT", "registre", k["id_carte"], "couche %s : donnée %s absente du registre" % (c["cle"], d))
                elif d:
                    st = reg["donnees"][d].get("statut", "")
                    if st.startswith(("à automatiser", "hors mission", "import à automatiser")):
                        ajout("A_FAIRE", "registre", k["id_carte"], "couche %s : donnée %s — %s" % (c["cle"], d, st))
            for r in k.get("recettes", []):
                if r not in reg["recettes"]:
                    ajout("BLOQUANT", "registre", k["id_carte"], "recette %s absente du registre" % r)

        # jetons des fichiers
        for f in glob.glob(os.path.join(dv, "**", "*.q*"), recursive=True):
            if not f.endswith((".qpt", ".qml")):
                continue
            rel = os.path.relpath(f, dv).replace(os.sep, "/")
            t = open(f, encoding="utf-8").read()
            for cle in sorted(set(JETON_LYR.findall(t)) - toutes_cles):
                ajout("BLOQUANT", "bibliothèque", rel, "jeton {{lyr:%s}} sans couche" % cle)
            for pid in sorted(set(JETON_PICTO.findall(t)) - set(pictos["encapsules"])):
                ajout("BLOQUANT", "bibliothèque", rel, "jeton {{picto:%s}} sans image" % pid)
        for chemin, fichiers in pictos.get("externes_a_recuperer", {}).items():
            ajout("A_FAIRE", "bibliothèque", os.path.basename(chemin),
                  "image externe à intégrer dans communs/pictos (utilisée par %d fichier(s))" % len(fichiers))
        ok.append("%s : %d cartes, %d couches communes, %d pictos" % (nom_v, len(cartes), len(communes), len(pictos["encapsules"])))

    # export du catalogue
    for x in cat.get("alertes", []):
        ajout("A_FAIRE", "catalogue", "catalogue_export.json", x)
    for x in cat.get("infos", []):
        ajout("INFO", "catalogue", "carto-catalogue", x)

    # suivi des modèles (chaine.py : modèle modifié sans changement de version, plugin à reconstruire, archives)
    suivi = _chemin(racine, "registre", "3-REGISTRE", "empreintes", "alertes.json")
    if os.path.exists(suivi):
        for x in lire(suivi):
            ajout(x.get("niveau", "INFO"), "modèles", x.get("objet", ""), x.get("message", ""))

    # registre seul
    texte = json.dumps(reg)
    if re.search(r'"(password|pwd|passwd|secret|token|api_key)"\s*:', texte, re.I):
        ajout("BLOQUANT", "registre", "registre.json", "valeur secrète détectée")
    nb_listing = sum(1 for d in reg["donnees"].values() if d.get("origine") == "listing")
    if nb_listing:
        ajout("INFO", "registre", "registre.json",
              "%d donnée(s) présentes seulement dans le Listing données : vérifier les doublons de nommage" % nb_listing)
    return res, ok, cat, reg


def rapport(racine, res, ok, cat, reg):
    ordre = {"BLOQUANT": 0, "A_FAIRE": 1, "INFO": 2}
    res = sorted(res, key=lambda x: (ordre[x[0]], x[1], x[2]))
    n = {k: sum(1 for r in res if r[0] == k) for k in ordre}
    l = ["# Contrôle des référentiels – %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "",
         "Catalogue : %d cartes (export du %s) · Registre : %d données, %d recettes" % (
             cat["nb_cartes"], cat["exporte_le"], len(reg["donnees"]), len(reg["recettes"])), ""]
    l += ["- " + x for x in ok] + ["", "| Niveau | Nombre |", "| --- | --- |"]
    l += ["| %s | %d |" % (k, v) for k, v in n.items()] + [""]
    l += ["| Niveau | Référentiel | Objet | Constat |", "| --- | --- | --- | --- |"]
    l += ["| %s | %s | %s | %s |" % (a, b, c.replace("|", "/"), d.replace("|", "/")) for a, b, c, d in res]
    with open(_chemin(racine, "rapport_controle", "RAPPORT_CONTROLE.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(l) + "\n")
    return n


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r, ok, cat, reg = controler(sys.argv[1])
    n = rapport(sys.argv[1], r, ok, cat, reg)
    print("BLOQUANT %(BLOQUANT)d · A_FAIRE %(A_FAIRE)d · INFO %(INFO)d" % n)
    sys.exit(1 if n["BLOQUANT"] else 0)
