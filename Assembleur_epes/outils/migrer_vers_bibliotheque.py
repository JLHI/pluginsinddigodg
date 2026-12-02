# -*- coding: utf-8 -*-
"""
Range les composants actuels d'un modèle (sortie de epes_decoupe.py) dans la bibliothèque de
l'option C : un dossier commun + un dossier par carte, nommé par l'id_carte du catalogue.

    2-BIBLIOTHEQUE/<volet>/
        volet.json                     description du volet, cartes, écarts avec le catalogue
        communs/
            arbre_socle.json           groupes fixes et leur ordre ; les groupes de cartes sont
                                       reconstruits depuis le catalogue (repère « insertion_cartes »)
            couches_communes.json      couches non rattachées à une carte (projet, fonds, gabarit…)
            projet.json                SCR, variables, entrée de l'outil
            gabarits/*.qpt             mises en page sans carte (GALET…)
            styles/*.qml               styles des couches communes
            pictos/                    images dédoublonnées + pictos.json
            donnees/                   GeoPackage de travail vide du consultant
        cartes/<id_carte>_<titre>/
            carte.json                 identité, couches propres, thème, recettes
            mise_en_page.qpt           couches désignées par {{lyr:clé}}, images par {{picto:id}}
            theme.xml                  thème QGIS de la carte
            styles/*.qml               styles des couches propres à la carte

Rattachement d'une couche à une carte : le groupe où le géomaticien l'a rangée dans le modèle
QGIS (« … › 2-3-04 - Parcourir »). Une couche hors de tout groupe de carte va dans communs.

Usage :
    python migrer_vers_bibliotheque.py --composants <dossier composants> --catalogue <catalogue_export.json>
        --produit Eolien --segment Paysage --volet paysage_eolien_ei --sortie <2-BIBLIOTHEQUE>
        [--modele-conception <chemin du .qgz de conception, pour mémoire>]
"""
import argparse
import datetime
import json
import os
import re
import shutil
import unicodedata

import pictos as px

RE_CARTE = re.compile(r"^(\d+-\d+-\d+) - ")
DEPOT_RECETTES = {   # couche produite ou modifiée par la recette → recette (registre)
    "ign_rgealti_5m": ["relief_bornes"],
    "points_haut_bas": ["points_haut_bas"],
    "courbes_niveau_20m": ["courbes_niveau"],
    "noeuds_routiers": ["reseau"],
    "eti_normal_ign_habiter": ["champs_habiter"],
    "ffr_gr": ["categories_depuis_donnees"],
    "ffr_grp": ["categories_depuis_donnees"],
    "adp_mh": ["derivation_adp_mh_centroid"],
    "stats_aires": ["stats_aires"],
    "patrimoine_communes_patrimoine_communes": ["patrimoine_communes"],
}


LONGUEUR_INTITULE = 40


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def lire(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def ecrire_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def ecrire_texte(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(t)


def lire_texte(p):
    with open(p, encoding="utf-8", newline="") as f:
        return f.read()


def code_du_groupe(groupe):
    dernier = groupe.split(" › ")[-1]
    m = RE_CARTE.match(dernier)
    return m.group(1) if m and groupe.startswith("__________[CARTES]") else None


def parcourir_arbre(noeuds, chemin=()):
    """Liste (chemin des groupes, nœud couche) dans l'ordre de l'arbre."""
    for n in noeuds:
        if n.get("type") == "groupe":
            yield from parcourir_arbre(n.get("enfants", []), chemin + (n,))
        else:
            yield chemin, n


def socle(noeuds):
    """Arbre sans les groupes de cartes : le groupe [CARTES] garde un repère d'insertion."""
    res = []
    for n in noeuds:
        if n.get("type") != "groupe":
            res.append(n)
            continue
        if n["nom"] == "__________[CARTES]":
            g = {k: v for k, v in n.items() if k != "enfants"}
            g["enfants"] = [{"type": "insertion_cartes",
                             "regle": "un groupe par carte cochée : Chapitre › Segment › Produit › « N° - Intitulé », "
                                      "valeurs lues dans le catalogue, cartes classées par N°"}]
            res.append(g)
        else:
            g = dict(n)
            g["enfants"] = socle(n.get("enfants", []))
            res.append(g)
    return res


def preset(themes_xml, nom):
    m = re.search(r'(\s*<visibility-preset [^>]*name="%s"[^>]*>.*?</visibility-preset>)' % re.escape(nom.replace("&", "&amp;")),
                  themes_xml, re.S)
    if not m:
        m = re.search(r'(\s*<visibility-preset [^>]*name="%s"[^>]*/>)' % re.escape(nom), themes_xml, re.S)
    return m.group(1) if m else None


def copier_style(src_dir, nom_qml, dest_dir, index_pictos, dossier_pictos, rel):
    """Copie un style (et ses variantes @...) en dédoublonnant les images encapsulées."""
    base = os.path.splitext(nom_qml)[0]
    copies = []
    for f in sorted(os.listdir(src_dir)):
        if f == nom_qml or (f.startswith(base + "@") and f.endswith(".qml")):
            t = px.extraire(lire_texte(os.path.join(src_dir, f)), dossier_pictos, index_pictos, rel + f)
            ecrire_texte(os.path.join(dest_dir, f), t)
            copies.append(f)
    return copies


def migrer(a):
    comp = a.composants
    couches = lire(os.path.join(comp, "couches.json"))
    cartes = lire(os.path.join(comp, "cartes.json"))
    arbre = lire(os.path.join(comp, "arbre.json"))
    projet = lire(os.path.join(comp, "projet.json"))
    themes_xml = lire_texte(os.path.join(comp, "themes.xml"))
    cat = lire(a.catalogue)
    par_couche = {c["cle"]: c for c in couches}
    sortie = os.path.join(a.sortie, a.volet)
    communs = os.path.join(sortie, "communs")
    dossier_pictos = os.path.join(communs, "pictos")
    index_pictos = {}
    alertes = []

    # ---- catalogue du volet
    # cartes du volet ; une carte d'une autre version (ex. « Ancienne » quand le modèle suit la « Nouvelle charte »)
    # est écartée : les deux versions partagent les mêmes numéros
    lignes_cat = [c for c in cat["cartes"] if c.get("produit") == a.produit and c.get("segment") == a.segment
                  and c.get("version") in (None, a.version)]
    par_n = {}
    for c in lignes_cat:
        par_n.setdefault(c["n_carte"], []).append(c)

    # ---- rattachement des couches (ordre de l'arbre)
    ordre, groupes_cartes = [], {}
    for chemin, n in parcourir_arbre(arbre):
        noms = [g["nom"] for g in chemin]
        code = None
        for g in chemin:
            m = RE_CARTE.match(g["nom"])
            if m and noms[0] == "__________[CARTES]":
                code = m.group(1)
                groupes_cartes[code] = {"nom": g["nom"], "coche": g.get("coche"), "deplie": g.get("deplie"),
                                        "chemin_modele": " › ".join(noms[:noms.index(g["nom"])])}
        ordre.append((n["cle"], code, " › ".join(noms)))
    # groupes de cartes sans couche
    def groupes_vides(noeuds, chemin=()):
        for n in noeuds:
            if n.get("type") == "groupe":
                m = RE_CARTE.match(n["nom"])
                if m and chemin and chemin[0] == "__________[CARTES]":
                    groupes_cartes.setdefault(m.group(1), {"nom": n["nom"], "coche": n.get("coche"), "deplie": n.get("deplie"),
                                                          "chemin_modele": " › ".join(chemin)})
                groupes_vides(n.get("enfants", []), chemin + (n["nom"],))
    groupes_vides(arbre)
    proprietaire = {cle: code for cle, code, _ in ordre}

    # ---- registre : identifiant de donnée de chaque couche
    import generer_registre as gr
    extraction = lire(os.path.join(comp, "extraction.json")) if os.path.exists(os.path.join(comp, "extraction.json")) else {}
    alternatives = extraction.get("sources_alternatives", {})

    def def_couche(cle):
        c = dict(par_couche[cle])
        donnee, interne = gr.donnee_de_couche(c, alternatives)
        c.pop("groupe", None)
        c.pop("source_modele", None)
        c["donnee"] = donnee
        if interne:
            c["couche_interne"] = interne
        if cle in alternatives:
            c["source_racine"] = alternatives[cle][0]
            c["note"] = "source remplacée par la table INSEE (sources_alternatives)"
        c["style"] = "styles/" + os.path.basename(c["style"]) if c.get("style") else None
        c["variantes"] = {k: "styles/" + os.path.basename(v) for k, v in (c.get("variantes") or {}).items()}
        return c

    # ---- dossiers de cartes
    codes = sorted(set([c["code"] for c in cartes]) | set(groupes_cartes))
    par_code_carte = {c["code"]: c for c in cartes}
    index_cartes = []

    def id_de_code(cd):
        l = par_n.get(cd, [])
        return l[0]["id_carte"] if l else "%s_%s" % (a.produit[:3].upper(), cd)

    for code in codes:
        lignes = par_n.get(code, [])
        if len(lignes) != 1:
            alertes.append("%s : %d ligne(s) dans le catalogue pour %s / %s" % (code, len(lignes), a.segment, a.produit))
        lc = lignes[0] if lignes else {}
        id_carte = lc.get("id_carte") or ("%s_%s" % (a.produit[:3].upper(), code))
        titre = lc.get("intitule") or groupes_cartes.get(code, {}).get("nom", code).split(" - ", 1)[-1]
        # intitulé limité à 40 caractères : chemins Windows ≤ 260 caractères (27/11/2026)
        nom_dossier = "%s_%s" % (id_carte, slug(titre)[:LONGUEUR_INTITULE].rstrip("_"))
        dc = os.path.join(sortie, "cartes", nom_dossier)
        rel = "cartes/%s/" % nom_dossier
        os.makedirs(dc, exist_ok=True)
        carte_src = par_code_carte.get(code)

        propres = [cle for cle, cd, _ in ordre if cd == code]
        defs = []
        for cle in propres:
            d = def_couche(cle)
            if par_couche[cle].get("style"):
                copier_style(os.path.join(comp, "styles"), os.path.basename(par_couche[cle]["style"]),
                             os.path.join(dc, "styles"), index_pictos, dossier_pictos, rel + "styles/")
            defs.append(d)

        theme = None
        mises = []
        if carte_src:
            for i, mp in enumerate(carte_src.get("mises_en_page", [])):
                nom_mp = "mise_en_page.qpt" if i == 0 else "mise_en_page_%d.qpt" % (i + 1)
                t = px.extraire(lire_texte(os.path.join(comp, mp)), dossier_pictos, index_pictos, rel + nom_mp)
                ecrire_texte(os.path.join(dc, nom_mp), t)
                mises.append(nom_mp)
            p = preset(themes_xml, carte_src["theme"])
            if p:
                ecrire_texte(os.path.join(dc, "theme.xml"),
                             "<qgis><visibility-presets>%s\n</visibility-presets></qgis>\n" % p)
            else:
                alertes.append("%s : thème « %s » introuvable dans themes.xml" % (code, carte_src["theme"]))
            theme = {"nom": carte_src["theme"], "fichier": "theme.xml" if p else None,
                     "couches": [dict(c, emplacement=("cette carte" if proprietaire.get(c["cle"]) == code else
                                                     ("communs" if not proprietaire.get(c["cle"]) else id_de_code(proprietaire[c["cle"]]))))
                                 for c in carte_src["couches"]]}

        lues = set(re.findall(r"\{\{lyr:([^}]+)\}\}", "".join(lire_texte(os.path.join(dc, m)) for m in mises)))
        recettes = sorted({r for cle in set(propres) | lues for r in DEPOT_RECETTES.get(cle, [])})
        etat = "complète" if (mises and theme) else ("couches seulement : thème et mise en page à concevoir" if propres
                                                     else "à concevoir")
        carte = {
            "id_carte": id_carte, "n_carte": code, "intitule": titre,
            "catalogue": {k: lc.get(k) for k in ("segment", "produit", "chapitre", "version", "source", "ligne_excel")} if lc else None,
            "etat_dans_le_modele": etat,
            "groupe": {k: groupes_cartes.get(code, {}).get(k) for k in ("nom", "coche", "deplie")},
            "mises_en_page": mises,
            "theme": theme,
            "couches": defs,
            "recettes": recettes,
        }
        if code in ("2-3-03",):
            carte["a_reprendre"] = ["densités départementales du cartouche saisies à la main à chaque mission (valeurs générales)"]
        ecrire_json(os.path.join(dc, "carte.json"), carte)
        index_cartes.append({"id_carte": id_carte, "n_carte": code, "dossier": "cartes/" + nom_dossier, "etat": etat,
                             "nb_couches_propres": len(defs)})

    # ---- communs
    communes = [cle for cle, cd, _ in ordre if not cd]
    defs_c = []
    for cle in communes:
        d = def_couche(cle)
        d["groupe_socle"] = next(g for k, _, g in ordre if k == cle)
        if par_couche[cle].get("style"):
            copier_style(os.path.join(comp, "styles"), os.path.basename(par_couche[cle]["style"]),
                         os.path.join(communs, "styles"), index_pictos, dossier_pictos, "communs/styles/")
        defs_c.append(d)
    hors_arbre = [c["cle"] for c in couches if c["cle"] not in proprietaire]
    if hors_arbre:
        alertes.append("couches absentes de l'arbre : %s" % ", ".join(hors_arbre))
    ecrire_json(os.path.join(communs, "couches_communes.json"), defs_c)
    ecrire_json(os.path.join(communs, "arbre_socle.json"), socle(arbre))
    pj = dict(projet)
    pj["mises_en_page_sans_theme"] = [dict(m, fichier="gabarits/" + os.path.basename(m["fichier"])) for m in projet.get("mises_en_page_sans_theme", [])]
    pj["fichiers_initiaux"] = [dict(f, modele="donnees/" + os.path.basename(f["modele"])) for f in projet.get("fichiers_initiaux", [])]
    ecrire_json(os.path.join(communs, "projet.json"), pj)
    for m in projet.get("mises_en_page_sans_theme", []):
        nom = os.path.basename(m["fichier"])
        t = px.extraire(lire_texte(os.path.join(comp, m["fichier"])), dossier_pictos, index_pictos, "communs/gabarits/" + nom)
        ecrire_texte(os.path.join(communs, "gabarits", nom), t)
    for f in projet.get("fichiers_initiaux", []):
        os.makedirs(os.path.join(communs, "donnees"), exist_ok=True)
        shutil.copy2(os.path.join(comp, f["modele"]), os.path.join(communs, "donnees", os.path.basename(f["modele"])))

    # images externes (non encapsulées) repérées dans les fichiers produits
    externes = {}
    for racine, _, fichiers in os.walk(sortie):
        for f in fichiers:
            if f.endswith((".qpt", ".qml")):
                t = lire_texte(os.path.join(racine, f))
                for m in re.finditer(r'(?:file|value|name)="([^"]+\.(?:svg|png|jpg))"', t):
                    if not m.group(1).startswith(("base64:", "{{picto:")):
                        externes.setdefault(m.group(1), set()).add(os.path.relpath(os.path.join(racine, f), sortie).replace(os.sep, "/"))
                for m in re.finditer(r"'([A-Za-z]:/[^']+\.svg)'", t):
                    externes.setdefault(m.group(1), set()).add(os.path.relpath(os.path.join(racine, f), sortie).replace(os.sep, "/"))
    ecrire_json(os.path.join(dossier_pictos, "pictos.json"), {
        "_lisez_moi": "Images encapsulées dédoublonnées : chaque image n'existe qu'une fois ici ; les fichiers de la "
                      "bibliothèque la désignent par {{picto:<id>}}. Le fichier .b64 est la référence exacte ; le fichier "
                      ".svg/.png est une copie pour l'aperçu.",
        "encapsules": index_pictos,
        "externes_a_recuperer": {k: sorted(v) for k, v in sorted(externes.items())},
    })

    # ---- volet.json
    codes_modele = {c["n_carte"] for c in index_cartes}
    absentes = [{"id_carte": c["id_carte"], "n_carte": c["n_carte"], "intitule": c["intitule"]}
                for c in lignes_cat if c["n_carte"] not in codes_modele and c.get("chapitre") == "03 - État initial"]
    ecrire_json(os.path.join(sortie, "volet.json"), {
        "volet": a.volet, "segment": a.segment, "produit": a.produit, "version_catalogue": a.version,
        "version_bibliotheque": (projet.get("variables") or {}).get("epes_modele_version"),
        "modele_de_conception": a.modele_conception,
        "migre_le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "migre_depuis": "composants du modèle (sortie de epes_decoupe.py) embarqués dans le plugin 0.5.0",
        "cartes": index_cartes,
        "cartes_du_catalogue_absentes_du_modele": absentes,
        "alertes": alertes,
    })
    return index_cartes, alertes, index_pictos, externes


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--composants", required=True)
    p.add_argument("--catalogue", required=True)
    p.add_argument("--version", help="version du catalogue suivie par le modèle (ex. « Nouvelle charte »)")
    p.add_argument("--produit", required=True)
    p.add_argument("--segment", required=True)
    p.add_argument("--volet", required=True)
    p.add_argument("--sortie", required=True)
    p.add_argument("--modele-conception", dest="modele_conception")
    a = p.parse_args()
    cartes, alertes, pict, ext = migrer(a)
    for c in cartes:
        print("%-12s %-55s %s" % (c["id_carte"], c["dossier"], c["etat"]))
    print("pictos encapsulés : %d ; images externes : %d" % (len(pict), len(ext)))
    for x in alertes:
        print("ALERTE", x)
