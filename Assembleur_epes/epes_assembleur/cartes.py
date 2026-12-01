# -*- coding: utf-8 -*-
"""
Choix des cartes à la création (plugin 0.5.20).

Un modèle (dossier de composants) décrit ses cartes dans cartes.json (code, thème, mises en page, couches).
Ce module donne, pour un modèle et une sélection de cartes :
  - les couches à créer : toutes celles qui ne servent qu'à des cartes NON retenues sont écartées ; sont toujours
    gardées les couches hors des groupes de cartes (projet, administratif, fonds, gabarits…), celles des cartes
    retenues (cartes.json, groupe de la carte dans l'arbre), celles citées par leurs thèmes et mises en page, et,
    de proche en proche, celles citées par les styles et les jointures des couches gardées ;
  - l'arbre élagué (groupes des cartes non retenues retirés) ;
  - les thèmes et mises en page à créer.
Aucun fichier du modèle n'est modifié.
"""
import json
import os
import re
import xml.etree.ElementTree as ET

RX_JETON = re.compile(r"\{\{lyr:([^}]+)\}\}")
RX_CODE = re.compile(r"^(\d+-\d+-\d+)\b")      # groupe d'une carte dans l'arbre : « 1-3-17 - Sylviculture »
MOTS = {"eie": "EIE", "paysage": "Paysage", "mnb": "MNB", "eolien": "éolien", "pv": "PV", "ei": "",
        "milieu": "Milieu", "naturel": "naturel", "humain": "humain"}


def _json(dossier, nom, defaut):
    try:
        with open(os.path.join(dossier, nom), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def libelle_affiche(dossier):
    """Libellé affiché dans la fenêtre (liste des modèles, arbre des cartes) : « libelle » publié avec le modèle
    (6-CODE/config_transitoire/volets.json, 0.6.7 ; ex. « Paysage éolien – Nouvelle charte »), sinon libelle_modele().
    Les noms écrits dans les projets (groupe de tête, suffixe des thèmes, retrouvés par « Compléter ») restent ceux
    de libelle_modele() : les projets existants ne sont pas touchés."""
    return _json(dossier, "projet.json", {}).get("libelle") or libelle_modele(dossier)


def libelle_modele(dossier):
    """« EIE éolien », « Paysage PV »… d'après le nom du dossier de composants (eie_eolien_ei…)."""
    nom = os.path.basename(os.path.normpath(dossier))
    mots = [MOTS.get(m, m) for m in nom.split("_")]
    return " ".join(m for m in mots if m) or nom


def cartes(dossier):
    """Cartes du modèle : [{"code", "theme", "titre", "mises_en_page", "couches"}] dans l'ordre de cartes.json."""
    res = []
    for c in _json(dossier, "cartes.json", []):
        titre = c["theme"].split(" - ", 1)[1] if " - " in c["theme"] else c["theme"]
        res.append({"code": c["code"], "theme": c["theme"], "titre": titre,
                    "mises_en_page": c.get("mises_en_page", []),
                    # couches affichées par la carte (le thème enregistre aussi les couches masquées)
                    "couches": [x["cle"] for x in c.get("couches", []) if x.get("visible", True)]})
    return res


def _themes_xml(dossier):
    chemin = os.path.join(dossier, "themes.xml")
    if not os.path.exists(chemin):
        return None
    return ET.parse(chemin).getroot()


def _jetons_fichier(dossier, rel):
    try:
        with open(os.path.join(dossier, rel), encoding="utf-8") as f:
            return set(RX_JETON.findall(f.read()))
    except Exception:
        return set()


def plan(dossier, codes):
    """Ce qu'il faut créer pour les cartes `codes` du modèle `dossier`.
    Retourne {"couches": set de clés, "themes": set de noms, "mises_en_page": set de fichiers (relatifs),
              "groupes_exclus": set de noms de groupes de cartes à retirer de l'arbre}."""
    toutes = cartes(dossier)
    codes = set(codes)
    retenues = [c for c in toutes if c["code"] in codes]
    themes_retenus = {c["theme"] for c in retenues}
    themes_exclus = {c["theme"] for c in toutes} - themes_retenus
    couches = _json(dossier, "couches.json", [])
    par_cle = {c["cle"]: c for c in couches}
    arbre = _json(dossier, "arbre.json", [])

    garder = set()

    # groupes de cartes non retenues : celles de cartes.json, et aussi les cartes encore sans thème ni mise en page
    # (« couches seulement », ex. 1-3-17 Sylviculture), reconnues au code en tête du nom du groupe
    complet = codes >= {c["code"] for c in toutes}     # toutes les cartes : modèle entier, groupes sans thème compris

    def exclu_groupe(nom):
        if nom in themes_exclus:
            return True
        m = RX_CODE.match(nom)
        if m and not complet and nom not in themes_retenus and m.group(1) not in codes:
            themes_exclus.add(nom)
            return True
        return False

    def parcourir(noeuds, exclu):
        for n in noeuds:
            if n["type"] == "groupe":
                parcourir(n["enfants"], exclu or exclu_groupe(n["nom"]))
            elif not exclu:
                garder.add(n["cle"])
    parcourir(arbre, False)

    for c in retenues:
        garder |= set(c["couches"])
    meps = {m for c in retenues for m in c["mises_en_page"]}
    # mises en page hors cartes (gabarits GALET…) : gardées
    toutes_meps = {m for c in toutes for m in c["mises_en_page"]}
    dossier_mep = os.path.join(dossier, "mises_en_page")
    if os.path.isdir(dossier_mep):
        for f in os.listdir(dossier_mep):
            rel = "mises_en_page/" + f
            if f.endswith(".qpt") and rel not in toutes_meps:
                meps.add(rel)
    for m in meps:
        garder |= _jetons_fichier(dossier, m)
    racine = _themes_xml(dossier)
    if racine is not None:
        for p in racine.iter("visibility-preset"):
            if p.get("name") in themes_retenus:
                for lay in p.iter("layer"):
                    if lay.get("visible", "1") == "1":
                        garder |= set(RX_JETON.findall(lay.get("id", "")))
    # de proche en proche : styles, variantes et jointures des couches gardées
    vus = set()
    while True:
        nouveaux = [k for k in garder if k not in vus and k in par_cle]
        if not nouveaux:
            break
        for k in nouveaux:
            vus.add(k)
            c = par_cle[k]
            for rel in [c.get("style")] + list((c.get("variantes") or {}).values()):
                if rel:
                    garder |= _jetons_fichier(dossier, rel)
            for j in c.get("jointures") or []:
                garder.add(j.get("joinLayerId"))
    garder &= set(par_cle)
    return {"couches": garder, "themes": themes_retenus, "mises_en_page": meps, "groupes_exclus": themes_exclus}


def arbre_elague(arbre, groupes_exclus, couches):
    """Copie de l'arbre sans les couches non créées. Le groupe d'une carte non retenue disparaît, sauf s'il porte une
    couche affichée par une carte retenue (elle reste à sa place, son groupe garde son nom : thèmes inchangés)."""
    res = []
    for n in arbre:
        if n["type"] == "groupe":
            m = dict(n)
            m["enfants"] = arbre_elague(n["enfants"], groupes_exclus, couches)
            if n["nom"] in groupes_exclus and not m["enfants"]:
                continue
            res.append(m)
        elif n["cle"] in couches:
            res.append(n)
    return res


def _stem(chemin):
    return os.path.splitext(os.path.basename(str(chemin).split("|")[0]))[0]


def _chemins(valeur):
    """Chemins de fichiers cités dans une configuration (calculs.json), récursivement."""
    if isinstance(valeur, dict):
        for v in valeur.values():
            yield from _chemins(v)
    elif isinstance(valeur, list):
        for v in valeur:
            yield from _chemins(v)
    elif isinstance(valeur, str) and "/" in valeur and "." in os.path.basename(valeur):
        yield valeur


def nomenclatures(dossier, codes):
    """Données de l'extracteur utilisées par les cartes retenues (pour cocher l'onglet Données).

    Données « à cocher » du modèle (extraction.json › a_cocher : sources de calcul ou de remplacement, ex. BD ALTI,
    biens UNESCO, tables INSEE) : toutes si toutes les cartes du modèle sont retenues ; sinon seulement celles qui
    servent une couche retenue (même fichier, source de remplacement de la couche, ou fichier cité par le calcul qui
    produit la couche)."""
    from .extraction import nomenclatures_du_modele
    p = plan(dossier, codes)
    couches = [c for c in _json(dossier, "couches.json", []) if c["cle"] in p["couches"]]
    deriv = _json(dossier, "derivations.json", {})
    deriv = [d for d in deriv.get("derivations", []) if d.get("cle") in p["couches"]] if isinstance(deriv, dict) else []
    res = nomenclatures_du_modele(couches, deriv)
    extraction = _json(dossier, "extraction.json", {})
    a_cocher = set(extraction.get("a_cocher", []) or [])
    if not a_cocher:
        return res
    if set(codes) >= {c["code"] for c in cartes(dossier)}:
        return res | a_cocher
    utiles = {_stem(c.get("source_racine") or c.get("source_modele") or "") for c in couches}
    for cle, chemins in (extraction.get("sources_alternatives") or {}).items():
        if cle in p["couches"]:
            utiles |= {_stem(x) for x in chemins}
    for cfg in _json(dossier, "calculs.json", {}).values():
        if isinstance(cfg, dict) and cfg.get("cle") in p["couches"]:
            utiles |= {_stem(x) for x in _chemins(cfg)}
    return res | (a_cocher & utiles)
