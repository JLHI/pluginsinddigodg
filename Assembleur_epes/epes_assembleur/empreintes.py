# -*- coding: utf-8 -*-
"""
Empreintes des composants d'un modèle (plugin 0.5.22) : détecter ce qui a changé dans un modèle de conception.

Une empreinte est calculée sur le dossier de composants produit par le découpage (epes_decoupe.py) : pour chaque
couche (nom, source, style, variantes, jointures), chaque carte (thème, mises en page, couches affichées), les
gabarits hors cartes, les variables du modèle et l'arbre. Elle sert :
  - à la chaîne (6-CODE/outils/chaine.py) : journal des modifications d'un passage à l'autre, alerte si le modèle
    a changé sans changement de version, plugin de 7-DISTRIBUTION à reconstruire ;
  - au plugin : « Mettre à jour depuis le modèle » compare l'empreinte enregistrée dans le projet à la création à
    celle du modèle utilisé par le plugin (publié dans 9-PUBLICATION, sinon copie interne).
Module sans dépendance QGIS (utilisable hors QGIS).
"""
import hashlib
import json
import os
import re

RX_PRESET = re.compile(r'<visibility-preset\b[^>]*\bname="([^"]*)"[^>]*>.*?</visibility-preset>', re.S)
VARIABLES_IGNOREES = {"epes_modele_version"}     # la version est comparée à part


def md5_fichier(chemin):
    try:
        with open(chemin, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return None


def md5_texte(t):
    return hashlib.md5(t.encode("utf-8")).hexdigest()


def _json(dossier, nom, defaut):
    try:
        with open(os.path.join(dossier, nom), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _unescape(t):
    return t.replace("&quot;", '"').replace("&apos;", "'").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def themes(dossier):
    """{nom du thème: md5 de sa définition} d'après themes.xml."""
    try:
        with open(os.path.join(dossier, "themes.xml"), encoding="utf-8") as f:
            t = f.read()
    except OSError:
        return {}
    return {_unescape(m.group(1)): md5_texte(m.group(0)) for m in RX_PRESET.finditer(t)}


def empreinte(dossier):
    """Empreinte d'un dossier de composants (dict sérialisable)."""
    projet = _json(dossier, "projet.json", {})
    variables = projet.get("variables", {})
    couches = {}
    for c in _json(dossier, "couches.json", []):
        couches[c["cle"]] = {
            "nom": c.get("nom"),
            "source": c.get("source_racine") or c.get("source_modele"),
            "style": md5_fichier(os.path.join(dossier, c["style"])) if c.get("style") else None,
            "variantes": {n: md5_fichier(os.path.join(dossier, f)) for n, f in (c.get("variantes") or {}).items()},
            "jointures": md5_texte(json.dumps(c.get("jointures") or [], sort_keys=True)),
        }
    th = themes(dossier)
    cartes, meps_cartes = {}, set()
    for c in _json(dossier, "cartes.json", []):
        meps_cartes.update(c.get("mises_en_page", []))
        cartes[c["code"]] = {
            "theme_nom": c["theme"],
            "theme": th.get(c["theme"]),
            "mises_en_page": {m: md5_fichier(os.path.join(dossier, m)) for m in c.get("mises_en_page", [])},
            "couches": sorted(x["cle"] for x in c.get("couches", []) if x.get("visible", True)),
        }
    hors = {}
    dm = os.path.join(dossier, "mises_en_page")
    if os.path.isdir(dm):
        for f in sorted(os.listdir(dm)):
            rel = "mises_en_page/" + f
            if f.endswith(".qpt") and rel not in meps_cartes:
                hors[rel] = md5_fichier(os.path.join(dossier, rel))
    return {
        "modele": projet.get("modele"),
        "version": variables.get("epes_modele_version"),
        "variables": {k: v for k, v in sorted(variables.items()) if k not in VARIABLES_IGNOREES},
        "couches": couches,
        "cartes": cartes,
        "hors_cartes": hors,
        "arbre": md5_texte(json.dumps(_json(dossier, "arbre.json", []), sort_keys=True)),
        # configuration du volet (6-CODE/config_transitoire) copiée avec les composants
        "configuration": {f: md5_fichier(os.path.join(dossier, f))
                          for f in ("extraction.json", "calculs.json", "derivations.json")
                          if os.path.exists(os.path.join(dossier, f))},
    }


def differences(avant, apres):
    """Différences structurées entre deux empreintes : [{"type", "cle", "quoi", "texte"}].
    types : carte_ajoutee, carte_retiree, carte_modifiee (quoi : theme, mise_en_page, nom, couches),
    couche_ajoutee, couche_retiree, couche_modifiee (quoi : nom, source, style, variantes, jointures),
    hors_cartes, variable, arbre, configuration, version. Liste vide si rien n'a changé ou si `avant` est vide."""
    if not avant:
        return []
    d = []

    def ajout(t, cle, quoi, texte):
        d.append({"type": t, "cle": cle, "quoi": quoi, "texte": texte})
    ca, cb = avant.get("cartes", {}), apres.get("cartes", {})
    for code in sorted(set(cb) - set(ca)):
        ajout("carte_ajoutee", code, [], "carte %s ajoutée (« %s »)" % (code, cb[code]["theme_nom"]))
    for code in sorted(set(ca) - set(cb)):
        ajout("carte_retiree", code, [], "carte %s retirée (« %s »)" % (code, ca[code]["theme_nom"]))
    for code in sorted(set(ca) & set(cb)):
        a, b = ca[code], cb[code]
        quoi, txt = [], []
        if a["theme_nom"] != b["theme_nom"]:
            quoi.append("nom")
            txt.append("renommée (« %s » → « %s »)" % (a["theme_nom"], b["theme_nom"]))
        if a["theme"] != b["theme"]:
            quoi.append("theme")
            txt.append("thème modifié")
        if a["mises_en_page"] != b["mises_en_page"]:
            quoi.append("mise_en_page")
            txt.append("mise en page modifiée")
        plus, moins = sorted(set(b["couches"]) - set(a["couches"])), sorted(set(a["couches"]) - set(b["couches"]))
        if plus or moins:
            quoi.append("couches")
        if plus:
            txt.append("couche(s) affichée(s) en plus : %s" % ", ".join(plus))
        if moins:
            txt.append("couche(s) plus affichée(s) : %s" % ", ".join(moins))
        if quoi:
            ajout("carte_modifiee", code, quoi, "carte %s : %s" % (code, " ; ".join(txt)))
    la, lb = avant.get("couches", {}), apres.get("couches", {})
    for k in sorted(set(lb) - set(la)):
        ajout("couche_ajoutee", k, [], "couche ajoutée : « %s » (%s)" % (lb[k]["nom"], k))
    for k in sorted(set(la) - set(lb)):
        ajout("couche_retiree", k, [], "couche retirée : « %s » (%s)" % (la[k]["nom"], k))
    libelles = {"nom": None, "source": None, "style": "style modifié", "variantes": "styles nommés modifiés",
                "jointures": "jointures modifiées"}
    for k in sorted(set(la) & set(lb)):
        a, b = la[k], lb[k]
        quoi, txt = [], []
        for champ in ("nom", "source", "style", "variantes", "jointures"):
            if a.get(champ) != b.get(champ):
                quoi.append(champ)
                txt.append("renommée (« %s » → « %s »)" % (a["nom"], b["nom"]) if champ == "nom" else
                           "source modifiée (%s)" % b["source"] if champ == "source" else libelles[champ])
        if quoi:
            ajout("couche_modifiee", k, quoi, "couche « %s » (%s) : %s" % (b["nom"], k, " ; ".join(txt)))
    if avant.get("hors_cartes") != apres.get("hors_cartes"):
        ajout("hors_cartes", None, [], "gabarits hors cartes (GALET…) modifiés")
    va, vb = avant.get("variables", {}), apres.get("variables", {})
    for k in sorted(set(va) | set(vb)):
        if va.get(k) != vb.get(k):
            ajout("variable", k, [], "variable @%s : %r → %r" % (k, va.get(k), vb.get(k)))
    if avant.get("arbre") != apres.get("arbre") and not any(x["type"] in ("couche_ajoutee", "couche_retiree") for x in d):
        ajout("arbre", None, [], "arbre des couches modifié (ordre, groupes, cases cochées)")
    for f in sorted(set(avant.get("configuration", {})) | set(apres.get("configuration", {}))):
        if avant.get("configuration", {}).get(f) != apres.get("configuration", {}).get(f):
            ajout("configuration", f, [], "configuration modifiée : %s" % f)
    if avant.get("version") != apres.get("version"):
        ajout("version", None, [], "version du modèle : %s → %s" % (avant.get("version"), apres.get("version")))
    return d


def comparer(avant, apres):
    """Différences lisibles entre deux empreintes : [texte]. Liste vide si rien n'a changé."""
    return [x["texte"] for x in differences(avant, apres)]
