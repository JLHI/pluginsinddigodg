# -*- coding: utf-8 -*-
"""
Export contrôlé du carto-catalogue vers 3-REGISTRE/catalogue_export.json (1-CATALOGUE supprimé le 26/11/2026).

Deux sources (décision du 26/11/2026 : la table technique est supprimée) ; l'outil ne lit que l'export, jamais les
Excel directement :
  1. le carto-catalogue des experts (Carto-Catalogue_EPES.xlsx, onglet LISTE), lu tel quel, jamais modifié ;
  2. les fichiers de refonte (ex. 0-SAISIE/catalogue_refonte_paysage_eolien_ei.xlsx) : cartes d'une
     nouvelle version absentes du carto-catalogue (colonnes « N° carte » et « Version »).

Règles (sans table technique) :
  - version : vide pour le carto-catalogue ; celle du fichier de refonte pour ses cartes ; « Ancienne » pour une
    carte du carto-catalogue dont le Segment / Produit / Chapitre est couvert par un fichier de refonte (la refonte
    la remplace dans l'outil) ;
  - n_carte : N° affiché par le catalogue (« Numérotation auto ») ou saisi dans le fichier de refonte ; c'est lui
    qui relie la carte au modèle QGIS (thème « <N°> - <intitulé> ») ;
  - id_carte (nom du dossier de la carte dans 2-BIBLIOTHEQUE) : <préfixe produit>_<N°>, suffixe « _anc » pour
    une ancienne version (EOL_2-3-01, PV_1-3-06, EOL_2-3-01_anc) ; un N° en double dans une même version reçoit
    _2, _3… dans l'ordre des lignes (signalé : à corriger dans le catalogue).

Alertes : N° en double ou non calculé dans le catalogue, intitulé vide. Aucune valeur n'est inventée.

Usage :
    python exporter_catalogue.py <Carto-Catalogue_EPES.xlsx> <sortie.json> [--refonte fichier.xlsx ...]
La chaîne passe les fichiers de refonte de 0-SAISIE ; sans --refonte, ils sont cherchés dans le dossier de la sortie.
"""
import argparse
import datetime
import glob
import json
import os
from collections import Counter

import openpyxl

METIER = {
    "Segment": "segment", "Produit": "produit", "Chapitre": "chapitre", "Intitulé de la carte": "intitule",
    "Aire d'étude": "aire_etude", "Nécessité de réalisation": "necessite",
}
NUMEROS = ("Numérotation auto", "N° carte (figé)", "N° carte")
PREFIXES = {"Eolien": "EOL", "PV": "PV"}       # préfixe de l'id_carte par produit (sinon 3 premières lettres)


def _texte(v):
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def _lignes(chemin, onglet, repere):
    wb = openpyxl.load_workbook(chemin, read_only=True, data_only=True)
    ws = wb[onglet]
    lignes = list(ws.iter_rows(values_only=True))
    i = next(i for i, r in enumerate(lignes) if r and repere in [_texte(c) for c in r])
    entete = [_texte(c) for c in lignes[i]]
    res = []
    for num, r in enumerate(lignes[i + 1:], start=i + 2):
        if not r or not any(_texte(v) for v in r):
            continue
        d = {h: (r[j] if j < len(r) else None) for j, h in enumerate(entete) if h}
        d["_ligne"] = num
        res.append(d)
    return entete, res


def _cle(d, version):
    return tuple(_texte(d.get(k)) for k in ("Segment", "Produit", "Chapitre", "Intitulé de la carte")) + (version,)


def _sans_accents(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in t).strip("_")


def id_carte(produit, n_carte, version):
    pref = PREFIXES.get(produit) or _sans_accents(produit or "X")[:3].upper()
    return "%s_%s%s" % (pref, _sans_accents(n_carte or "sans_numero"), "_anc" if version == "Ancienne" else "")


def exporter(catalogue, refontes):
    alertes, infos = [], []
    lus = []
    for chemin, nature in [(catalogue, None)] + [(r, "refonte") for r in refontes]:
        entete, lignes = _lignes(chemin, "LISTE", "Intitulé de la carte")
        col_n = next((n for n in NUMEROS if n in entete), None)
        if col_n is None:
            alertes.append("%s : colonne de numéro introuvable (%s)" % (os.path.basename(chemin), " / ".join(NUMEROS)))
        lus.append((chemin, nature, col_n, lignes))
    # périmètres couverts par une refonte : les cartes du carto-catalogue correspondantes sont « Ancienne »
    couverts = {tuple(_texte(d.get(k)) for k in ("Segment", "Produit", "Chapitre"))
                for chemin, nature, _, lignes in lus if nature for d in lignes if _texte(d.get("Intitulé de la carte"))}
    cartes = []
    for chemin, nature, col_n, lignes in lus:
        for d in lignes:
            c = {v: _texte(d.get(k)) for k, v in METIER.items()}
            if not c["intitule"]:
                continue
            if nature:
                c["version"] = _texte(d.get("Version"))
                if not c["version"]:
                    alertes.append("%s ligne %d : « Version » vide" % (os.path.basename(chemin), d["_ligne"]))
            else:
                c["version"] = "Ancienne" if (c["segment"], c["produit"], c["chapitre"]) in couverts else None
            c["n_carte"] = _texte(d.get(col_n)) if col_n else None
            c["source"] = os.path.basename(chemin)
            c["ligne_excel"] = d["_ligne"]
            cartes.append(c)
    # ---- identifiants et contrôles de cohérence
    vus = Counter()
    for c in cartes:
        base = id_carte(c["produit"], c["n_carte"], c["version"])
        vus[base] += 1
        c["id_carte"] = base if vus[base] == 1 else "%s_%d" % (base, vus[base])
    sans_n = Counter(c["source"] for c in cartes if not c["n_carte"])
    for src, n in sans_n.items():
        alertes.append("%s : %d carte(s) sans N° (« Numérotation auto » non calculée : ouvrir le fichier dans Excel "
                       "et l'enregistrer pour recalculer les formules)" % (src, n))
    nums = Counter((c["segment"], c["produit"], c["version"], c["n_carte"]) for c in cartes if c["n_carte"])
    doublons = {}
    for (s_, p, v, n), k in nums.items():
        if k > 1:
            doublons.setdefault((s_, p, v), []).append(n)
    for (s_, p, v), ns in sorted(doublons.items(), key=str):
        chap = sorted({c["chapitre"] for c in cartes if (c["segment"], c["produit"], c["version"]) == (s_, p, v)
                       and c["n_carte"] in ns})
        infos.append("%s / %s%s : %d N° affichés en double par la numérotation automatique (%s ; chapitres %s) : "
                     "id_carte suffixés _2… ; à corriger dans le catalogue pour relier ces cartes à un modèle"
                     % (s_, p, ", " + v if v else "", len(ns), ", ".join(sorted(ns)), " et ".join("« %s »" % x for x in chap)))
    for c in cartes:
        if c["n_carte"] and "Non trouvé" in c["n_carte"]:
            infos.append("N° « %s » (%s, chapitre « %s ») : chapitre absent de l'onglet « Codification des préfixes »"
                         % (c["n_carte"], c["id_carte"], c["chapitre"]))
    return {
        "source": os.path.basename(catalogue),
        "sources": [os.path.basename(x[0]) for x in lus],
        "exporte_le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "nb_cartes": len(cartes),
        "par_version": dict(Counter(c["version"] or "catalogue" for c in cartes)),
        "alertes": alertes,
        "infos": infos,
        "cartes": cartes,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("catalogue")
    p.add_argument("sortie")
    p.add_argument("--technique", help=argparse.SUPPRESS)      # ancienne option (table technique supprimée)
    p.add_argument("--refonte", action="append")
    a = p.parse_args(argv)
    dossier = os.path.dirname(os.path.abspath(a.sortie))
    if a.technique:
        print("  INFO --technique ignoré : la table technique n'est plus utilisée (26/11/2026)")
    refontes = a.refonte if a.refonte is not None else sorted(glob.glob(os.path.join(dossier, "catalogue_refonte_*.xlsx")))
    res = exporter(a.catalogue, refontes)
    with open(a.sortie, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("%d cartes exportées %s, %d alerte(s), %d info(s)" % (res["nb_cartes"], res["par_version"],
                                                                len(res["alertes"]), len(res["infos"])))
    for x in res["alertes"]:
        print("  ALERTE " + x)


if __name__ == "__main__":
    main()
