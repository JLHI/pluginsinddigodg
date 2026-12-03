# -*- coding: utf-8 -*-
"""
Chaîne de mise à jour de l'outil EPES (dossier PROJET QGIS EPES), en une commande.

  0. Fichiers renseignés à la main, tous dans 0-SAISIE (26/11/2026) : Carto-Catalogue_EPES.xlsx,
     catalogue_refonte_*.xlsx, Listing données.xlsx (ancien emplacement, racine de PROJET QGIS EPES : encore lu,
     signalé) ; modèles de conception dans 4-MODELES DE CONCEPTION.
  1. Export du carto-catalogue (Excel des experts + fichiers de refonte → 3-REGISTRE/catalogue_export.json ;
     la table technique est supprimée depuis le 26/11/2026)
  1b. Sources de téléchargement (Listing données › Plugin transcription → 3-REGISTRE/sources.json)
  2. Pour chaque volet de 6-CODE/config_transitoire/volets.json :
       découpage du modèle QGIS de conception → composants (dossier _travail, temporaire)
       + fichiers de configuration du volet (extraction, calculs, dérivations, GeoPackage vide)
       → rangement dans 2-BIBLIOTHEQUE/<volet> (remplacé seulement si tout s'est bien passé)
  3. Registre unique (3-REGISTRE/registre.json)
  4. Contrôle croisé → RAPPORT_CONTROLE.md

Suivi des modifications des modèles (0.5.22) : à chaque découpage, empreinte des composants comparée à celle du
passage précédent (3-REGISTRE/empreintes/<volet>.json) ; les différences sont ajoutées à
8-DOCUMENTATION/journal_modeles.md. Alertes reprises dans le rapport : modèle modifié sans changement de
@epes_modele_version, plugin de 7-DISTRIBUTION qui ne contient plus la version courante d'un modèle, archive de
modèle modifiée, projet QGIS de 4-MODELES DE CONCEPTION non déclaré dans volets.json.

Publication (0.6.0) : avec --publier, si le contrôle ne signale aucun BLOQUANT, les composants des modèles sont
publiés dans 9-PUBLICATION/modeles/<volet> (lus par le plugin, sans réinstallation) avec publication.json ; la
publication précédente est gardée dans 9-PUBLICATION/_precedentes/. --restaurer remet la publication précédente.
Sources de téléchargement : l'onglet « Plugin transcription » du Listing données est la référence (étape 1b,
sources_listing.py → 3-REGISTRE/sources.json) ; elles sont publiées avec les modèles (9-PUBLICATION/sources.json).
La copie interne du plugin (extracteur/sources.py) ne sert plus que de secours.
Le plugin lance la chaîne dans QGIS (menu EPES › Publier les modèles…, réservé aux personnes de
9-PUBLICATION/editeurs.json) : les scripts sont alors exécutés dans le même processus (EN_PROCESSUS).

Usage (depuis n'importe quel dossier) :
    python chaine.py                    tout refaire (sans publier)
    python chaine.py --publier          tout refaire puis publier les modèles si aucun BLOQUANT
    python chaine.py --restaurer        revenir à la publication précédente
    python chaine.py --sans-decoupage   catalogue + registre + contrôle (la bibliothèque n'est pas touchée)

Les chemins par défaut sont relatifs à PROJET QGIS EPES (27/11/2026 : le dossier intermédiaire OUTIL SYNTHESE est
supprimé, ses dossiers 0-SAISIE … 9-PUBLICATION sont à la racine de PROJET QGIS EPES).
02/12/2026 : le code (dépôt Forgejo) peut être ailleurs que PROJET QGIS EPES (GEORAMA) ; les chemins sont réglés
dans chemins.json / chemins.local.json à la racine du dépôt (outils/epes_chemins.py). --chemins les affiche.
Les modèles QGIS, le catalogue Excel et le Listing ne sont jamais modifiés.
"""
import argparse
import datetime
import getpass
import glob
import hashlib
import importlib.util
import json
import re
import runpy
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import epes_chemins as CH      # noqa: E402  (02/12/2026 : code et GEORAMA séparables, voir chemins.json)
CODE = CH.CODE                 # racine du dépôt (ex. 6-CODE) : outils/, epes_assembleur/, config_transitoire/
RACINE = CH.RACINE             # PROJET QGIS EPES sur GEORAMA
PROJET = RACINE        # 27/11/2026 : plus de dossier OUTIL SYNTHESE (chemins de volets.json relatifs à la racine)
CONFIG = os.path.join(CODE, "config_transitoire")
SOURCES = os.path.join(CODE, "epes_assembleur", "extracteur", "sources.py")   # copie interne du plugin
REGISTRE = CH.dossier("registre")
BIBLIOTHEQUE = CH.dossier("bibliotheque")
SOURCES_JSON = os.path.join(REGISTRE, "sources.json")    # Listing données › Plugin transcription
SUIVI = os.path.join(REGISTRE, "empreintes")
PUBLICATION = CH.dossier("publication")
SAISIE = CH.dossier("saisie")     # fichiers renseignés à la main : carto-catalogue, refontes, Listing
FORMAT_COMPOSANTS = 1          # format des composants lu par le plugin (modeles_source.FORMATS_LUS)
# version minimale du plugin pour lire une publication : à augmenter SEULEMENT quand les modèles utilisent une
# fonction apparue dans une version plus récente (sinon chaque nouvelle version forcerait la réinstallation)
PLUGIN_MIN = "0.6.2"     # 0.6.2 : sources « decoupage » (Géorisques) ; une version antérieure les tronquerait
GARDER_PRECEDENTES = 5
EN_PROCESSUS = os.environ.get("EPES_EN_PROCESSUS") == "1"    # lancé depuis QGIS : pas de sous-processus
JOURNAL = os.path.join(CH.dossier("documentation"), "journal_modeles.md")
_spec = importlib.util.spec_from_file_location(
    "empreintes", os.path.join(CODE, "epes_assembleur", "empreintes.py"))
EMP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(EMP)


def md5(chemin):
    with open(chemin, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def lire_suivi(nom, defaut=None):
    try:
        with open(os.path.join(SUIVI, nom), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def ecrire_suivi(nom, contenu):
    os.makedirs(SUIVI, exist_ok=True)
    with open(os.path.join(SUIVI, nom), "w", encoding="utf-8") as f:
        json.dump(contenu, f, ensure_ascii=False, indent=1)


def journaliser(volet, modele, avant, apres, diffs):
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    neuf = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        if neuf:
            f.write("# Journal des modifications des modèles de conception\n\n"
                    "Écrit par la chaîne (LANCER_MISE_A_JOUR.bat) : à chaque passage, ce qui a changé dans chaque modèle "
                    "depuis le passage précédent.\n")
        f.write("\n## %s – %s (v%s%s)\n\n" % (datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), volet,
                                               apres.get("version"), "" if not avant or avant.get("version") == apres.get("version")
                                               else ", précédente v%s" % avant.get("version")))
        f.write("Modèle : `%s`\n\n" % modele)
        for x in diffs or ["empreinte initiale enregistrée (premier passage du suivi)"]:
            f.write("- %s\n" % x)


def suivre_modele(v, comp, modele, alertes):
    """Compare l'empreinte du modèle découpé à celle du passage précédent. Retourne la nouvelle empreinte."""
    e = EMP.empreinte(comp)
    prec = lire_suivi(v["volet"] + ".json") or {}
    avant = prec.get("empreinte")
    diffs = EMP.comparer(avant, e)
    if avant is None or diffs:
        journaliser(v["volet"], v["modele_conception"], avant, e, diffs)
    if diffs:
        print("Modifications depuis le passage précédent (%d) :" % len(diffs))
        for x in diffs:
            print("   - " + x)
        if avant.get("version") == e.get("version"):
            alertes.append({"niveau": "A_FAIRE", "objet": v["volet"],
                            "message": "modèle modifié (%d changement(s), voir 8-DOCUMENTATION/journal_modeles.md) sans "
                                       "changement de @epes_modele_version (v%s) : incrémenter la version dans les "
                                       "variables du projet de référence" % (len(diffs), e.get("version"))})
    elif avant is not None:
        print("Modèle inchangé depuis le passage précédent.")
    return {"date": datetime.datetime.now().isoformat(timespec="seconds"), "modele": v["modele_conception"],
            "md5_modele": md5(modele), "empreinte": e}


def _module_sources():
    spec = importlib.util.spec_from_file_location("epes_sources_listing", os.path.join(ICI, "sources_listing.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fichier_saisie(nom, alertes):
    """Fichier de saisie : 0-SAISIE, sinon ancien emplacement (racine de PROJET QGIS EPES, signalé)."""
    nouveau, ancien = os.path.join(SAISIE, nom), os.path.join(PROJET, nom)
    if os.path.exists(nouveau):
        if os.path.exists(ancien):
            alertes.append({"niveau": "A_FAIRE", "objet": nom,
                            "message": "deux exemplaires : celui de 0-SAISIE est utilisé ; supprimer celui de la "
                                       "racine de PROJET QGIS EPES pour éviter les confusions"})
        return nouveau
    if os.path.exists(ancien):
        alertes.append({"niveau": "A_FAIRE", "objet": nom,
                        "message": "lu à l'ancien emplacement (racine de PROJET QGIS EPES) : le déplacer dans "
                                   "0-SAISIE"})
        return ancien
    return nouveau


def fichiers_refonte(alertes):
    """Fichiers de refonte : 0-SAISIE, sinon ancien emplacement 1-CATALOGUE (dossier supprimé le 26/11/2026, signalé)."""
    nouveaux = sorted(glob.glob(os.path.join(SAISIE, "catalogue_refonte_*.xlsx")))
    if nouveaux:
        return nouveaux
    anciens = sorted(glob.glob(os.path.join(RACINE, "1-CATALOGUE", "catalogue_refonte_*.xlsx")))
    for f in anciens:
        alertes.append({"niveau": "A_FAIRE", "objet": os.path.basename(f),
                        "message": "lu à l'ancien emplacement (1-CATALOGUE) : le déplacer dans 0-SAISIE"})
    return anciens


def preparer_sources(listing, alertes):
    """Listing données › Plugin transcription → 3-REGISTRE/sources.json. Retourne le fichier de sources à utiliser
    (sources.json, sinon la copie interne du plugin si le Listing est absent)."""
    if not os.path.exists(listing):
        alertes.append({"niveau": "A_FAIRE", "objet": "Listing données",
                        "message": "Listing données introuvable : sources lues dans la copie interne du plugin, "
                                   "non publiées"})
        return SOURCES
    if lancer("sources_listing.py", listing, SOURCES_JSON, "--comparer", SOURCES):
        alertes.append({"niveau": "BLOQUANT", "objet": "Listing données › Plugin transcription",
                        "message": "sources de téléchargement invalides (voir la sortie de la chaîne, étape 1b) : "
                                   "publication impossible"})
        if os.path.exists(SOURCES_JSON):
            os.remove(SOURCES_JSON)     # pas de sources.json périmé
        return SOURCES
    return SOURCES_JSON


def controler_publication(volets, empreintes, alertes, publier):
    """Les modèles publiés (9-PUBLICATION, lus par le plugin) sont-ils ceux de la bibliothèque ?
    La copie interne du plugin de 7-DISTRIBUTION (secours si la publication est inaccessible) est signalée en INFO."""
    if not empreintes:
        return
    pub = os.path.join(PUBLICATION, "modeles")
    for v in volets:
        if v["volet"] not in empreintes or publier:
            continue
        d = os.path.join(pub, v["volet"])
        if not os.path.isdir(d):
            alertes.append({"niveau": "A_FAIRE", "objet": "9-PUBLICATION",
                            "message": "modèle %s non publié : EPES › Publier les modèles… dans QGIS "
                                       "(ou chaine.py --publier)" % v["volet"]})
            continue
        diffs = EMP.comparer(EMP.empreinte(d), empreintes[v["volet"]])
        if diffs:
            alertes.append({"niveau": "A_FAIRE", "objet": "9-PUBLICATION",
                            "message": "modèle %s modifié depuis la dernière publication (%d écart(s), ex. %s) : "
                                       "EPES › Publier les modèles… dans QGIS" % (v["volet"], len(diffs), " ; ".join(diffs[:2]))})
    if os.path.exists(SOURCES_JSON):
        sl = _module_sources()
        actuelles = json.load(open(SOURCES_JSON, encoding="utf-8"))
        pub_src = os.path.join(PUBLICATION, "sources.json")
        if not publier:
            if not os.path.exists(pub_src):
                alertes.append({"niveau": "A_FAIRE", "objet": "9-PUBLICATION",
                                "message": "sources de téléchargement du Listing non publiées : EPES › Publier les modèles…"})
            elif json.load(open(pub_src, encoding="utf-8")).get("groups") != actuelles.get("groups"):
                alertes.append({"niveau": "A_FAIRE", "objet": "9-PUBLICATION",
                                "message": "sources de téléchargement modifiées dans le Listing depuis la dernière "
                                           "publication : EPES › Publier les modèles…"})
        ecarts = sl.comparer(actuelles, SOURCES)
        if ecarts:
            alertes.append({"niveau": "INFO", "objet": "extracteur/sources.py",
                            "message": "copie interne du plugin (secours) différente du Listing : %d source(s) (ex. %s)"
                                       % (len(ecarts), " ; ".join(ecarts[:3]))})
    zips = sorted(glob.glob(os.path.join(CH.dossier("distribution"), "epes_assembleur_*.zip")),
                  key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"[._]", os.path.basename(p))])
    if not zips:
        return
    tmp = tempfile.mkdtemp(prefix="epes_plugin_")
    try:
        with zipfile.ZipFile(zips[-1]) as zf:
            ecarts = []
            for v in volets:
                pref = "epes_assembleur/modeles/%s/" % v["volet"]
                noms = [n for n in zf.namelist() if n.startswith(pref) and not n.endswith("/")]
                if v["volet"] in empreintes and noms:
                    zf.extractall(tmp, noms)
                    if EMP.comparer(EMP.empreinte(os.path.join(tmp, pref)), empreintes[v["volet"]]):
                        ecarts.append(v["volet"])
            if ecarts:
                alertes.append({"niveau": "INFO", "objet": os.path.basename(zips[-1]),
                                "message": "copie interne du plugin (utilisée seulement si 9-PUBLICATION est "
                                           "inaccessible) plus ancienne pour : %s" % ", ".join(ecarts)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def signature(dossier):
    """Empreinte légère d'un dossier publié (chemins et tailles) : le plugin la recalcule pour ne pas lire une
    publication incomplète (synchronisation OneDrive en cours). Même calcul que modeles_source.signature."""
    lignes = []
    for d, _, fichiers in os.walk(dossier):
        for f in fichiers:
            ch = os.path.join(d, f)
            lignes.append("%s|%d" % (os.path.relpath(ch, dossier).replace(os.sep, "/"), os.path.getsize(ch)))
    return hashlib.md5("\n".join(sorted(lignes)).encode("utf-8")).hexdigest(), len(lignes)


def version_plugin_source():
    """Version du plugin de 6-CODE (epes_assembleur/version.txt) : version minimale pour lire cette publication."""
    try:
        with open(os.path.join(CODE, "epes_assembleur", "version.txt"), encoding="utf-8") as f:
            return next((l.split("=", 1)[1].strip() for l in f if l.startswith("version=")), None)
    except OSError:
        return None


def _id_publication(dossier):
    try:
        with open(os.path.join(dossier, "publication.json"), encoding="utf-8") as f:
            return str(json.load(f).get("id") or "")
    except (OSError, ValueError):
        return ""


def _garder_actuelle():
    """Range la publication actuelle dans _precedentes/<id de la publication>."""
    ident = _id_publication(PUBLICATION) or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    vers = os.path.join(PUBLICATION, "_precedentes", ident)
    if os.path.exists(vers):
        shutil.rmtree(_long(vers))
    os.makedirs(vers)
    for n in ("modeles", "sources.json", "publication.json"):
        src = os.path.join(PUBLICATION, n)
        if os.path.exists(src):
            shutil.move(_long(src), _long(os.path.join(vers, n)))


def publier(volets, comps, empreintes, sources):
    """Publie les composants dans 9-PUBLICATION (le plugin les lit à l'ouverture de sa fenêtre)."""
    etape("6. Publication des modèles (9-PUBLICATION)")
    os.makedirs(PUBLICATION, exist_ok=True)
    utilisateur = os.environ.get("USERNAME") or getpass.getuser()
    editeurs = os.path.join(PUBLICATION, "editeurs.json")
    if not os.path.exists(editeurs):
        with open(editeurs, "w", encoding="utf-8") as f:
            json.dump({"note": "Identifiants Windows (variable USERNAME) des personnes autorisées à publier les "
                               "modèles depuis QGIS (menu EPES › Publier les modèles…).",
                       "editeurs": [utilisateur]}, f, ensure_ascii=False, indent=1)
    cours = os.path.join(PUBLICATION, "_en_cours")
    shutil.rmtree(_long(cours), ignore_errors=True)
    maintenant = datetime.datetime.now()
    meta = {"format": FORMAT_COMPOSANTS, "id": maintenant.strftime("%Y%m%d_%H%M%S"),
            "publie_le": maintenant.isoformat(timespec="seconds"), "par": utilisateur,
            "plugin_min": PLUGIN_MIN, "plugin_source": version_plugin_source(), "modeles": {}}
    for v in volets:
        if v["volet"] not in comps:
            continue
        cible = os.path.join(cours, "modeles", v["volet"])
        shutil.copytree(comps[v["volet"]], cible)
        sig, n = signature(cible)
        meta["modeles"][v["volet"]] = {"version": empreintes[v["volet"]].get("version"), "fichiers": n,
                                       "signature": sig, "modele_conception": v["modele_conception"]}
        print("   %s : v%s (%d fichiers)" % (v["volet"], empreintes[v["volet"]].get("version"), n))
    if sources == SOURCES_JSON:
        shutil.copy2(SOURCES_JSON, os.path.join(cours, "sources.json"))
        conf = json.load(open(SOURCES_JSON, encoding="utf-8"))
        meta["sources"] = {"fichier": "sources.json", "md5": md5(SOURCES_JSON),
                           "nombre": sum(len(g["sources"]) for g in conf["groups"].values())}
        print("   sources de téléchargement : %d (Listing données)" % meta["sources"]["nombre"])
    else:
        print("   sources de téléchargement : non publiées (le plugin garde sa copie interne)")
    with open(os.path.join(cours, "publication.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    if os.path.exists(os.path.join(PUBLICATION, "publication.json")):
        _garder_actuelle()
    shutil.move(os.path.join(cours, "modeles"), os.path.join(PUBLICATION, "modeles"))
    if os.path.exists(os.path.join(cours, "sources.json")):
        shutil.move(os.path.join(cours, "sources.json"), os.path.join(PUBLICATION, "sources.json"))
    shutil.move(os.path.join(cours, "publication.json"), os.path.join(PUBLICATION, "publication.json"))  # en dernier
    shutil.rmtree(_long(cours), ignore_errors=True)
    prec = sorted(glob.glob(os.path.join(PUBLICATION, "_precedentes", "*")))
    for d in prec[:-GARDER_PRECEDENTES]:
        shutil.rmtree(_long(d), ignore_errors=True)
    print("Modèles publiés le %s par %s : ils sont utilisés à la prochaine ouverture de la fenêtre EPES."
          % (meta["publie_le"].replace("T", " "), utilisateur))


def restaurer():
    """Remet la publication précédente : la plus récente des publications gardées qui soit antérieure à la
    publication actuelle (la publication actuelle est gardée dans _precedentes)."""
    actuelle = _id_publication(PUBLICATION)
    prec = sorted(d for d in glob.glob(os.path.join(PUBLICATION, "_precedentes", "*"))
                  if os.path.exists(os.path.join(d, "publication.json")))
    anterieures = [d for d in prec if not actuelle or os.path.basename(d) < actuelle]
    if not anterieures:
        sys.exit("Aucune publication antérieure à la publication actuelle dans 9-PUBLICATION/_precedentes.")
    derniere = anterieures[-1]
    if actuelle:
        _garder_actuelle()
    for n in ("modeles", "sources.json", "publication.json"):
        if os.path.exists(os.path.join(derniere, n)):
            shutil.move(os.path.join(derniere, n), os.path.join(PUBLICATION, n))
    shutil.rmtree(_long(derniere), ignore_errors=True)
    meta = json.load(open(os.path.join(PUBLICATION, "publication.json"), encoding="utf-8"))
    print("Publication du %s (par %s) remise en place ; la publication %s est gardée dans 9-PUBLICATION/_precedentes."
          % (meta.get("publie_le", "?").replace("T", " "), meta.get("par", "?"), actuelle or "?"))


def controler_fichiers_modeles(volets, alertes):
    """Archives de modèles modifiées et projets QGIS non déclarés dans 4-MODELES DE CONCEPTION."""
    base = CH.dossier("modeles_conception")
    declares = {os.path.normcase(os.path.normpath(CH.depuis_racine(v["modele_conception"]))) for v in volets}
    connues = lire_suivi("archives.json", {})
    vues = {}
    for p in sorted(glob.glob(os.path.join(base, "**", "*.qgz"), recursive=True) +
                    glob.glob(os.path.join(base, "**", "*.qgs"), recursive=True)):
        rel = os.path.relpath(p, base).replace("\\", "/")
        if "_archives" in rel.split("/"):
            h = md5(p)
            vues[rel] = h
            if rel in connues and connues[rel] != h:
                quand = datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d/%m/%Y %H:%M")
                alertes.append({"niveau": "A_FAIRE", "objet": rel,
                                "message": "archive de modèle modifiée (enregistrée le %s) : ces changements ne sont pas "
                                           "pris en compte ; les reporter dans le modèle actif s'ils doivent l'être "
                                           "(alerte répétée tant que l'archive diffère de son état d'archivage)" % quand})
        elif os.path.normcase(os.path.normpath(p)) not in declares:
            alertes.append({"niveau": "A_FAIRE", "objet": rel,
                            "message": "projet QGIS non déclaré dans 6-CODE/config_transitoire/volets.json : il n'est pas "
                                       "découpé (archive à ranger dans _archives, ou modèle à déclarer)"})
    # une archive modifiée reste signalée tant qu'elle n'est pas revenue à son état connu
    ecrire_suivi("archives.json", {k: connues.get(k, h) for k, h in vues.items()})


LIMITE_CHEMIN = 250      # Windows : 260 caractères au plus (MAX_PATH), marge pour d'autres postes


def _long(p):
    """Chemin utilisable même au-delà de 260 caractères sous Windows (préfixe \\\\?\\), pour supprimer ou déplacer
    des dossiers contenant des chemins longs (ex. bibliothèque écrite avant le 27/11/2026)."""
    if os.name != "nt":
        return p
    p = os.path.abspath(p)
    if p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def controler_longueurs(volet, dossier_volet, alertes):
    """Chemins les plus longs du volet, une fois rangé dans 2-BIBLIOTHEQUE et gardé dans 9-PUBLICATION/_precedentes."""
    pire = (0, "")
    for base, _, fichiers in os.walk(dossier_volet):
        for n in fichiers:
            rel = os.path.relpath(os.path.join(base, n), dossier_volet)
            pire = max(pire, (len(rel), rel))
    if not pire[1]:
        return
    longueurs = {"2-BIBLIOTHEQUE": len(os.path.join(BIBLIOTHEQUE, volet)) + 1 + pire[0],
                 "9-PUBLICATION": len(os.path.join(PUBLICATION, "_precedentes", "20000101_000000", "modeles",
                                                   volet)) + 1 + pire[0]}
    trop = {k: v for k, v in longueurs.items() if v > LIMITE_CHEMIN}
    if trop:
        alertes.append({"niveau": "A_FAIRE", "objet": volet,
                        "message": "chemin long (%s) : %s ; limite Windows 260 caractères (raccourcir le nom de la "
                                   "couche ou de la carte dans le modèle)"
                                   % (", ".join("%s %d car." % kv for kv in sorted(trop.items())), pire[1])})


# Champs lus par le code des calculs du plugin, en plus de ceux des styles (vérifiés quand le Listing limite les
# champs d'une donnée, colonne « champs »). bdtopo_route : epes_assembleur/reseau.py (réseau routier, villes-carrefours,
# étiquettes de routes).
CHAMPS_CODE = {"bdtopo_route": ("cleabs", "nature", "importance", "cpx_numero", "vitesse_moyenne_vl")}
# parties d'un style qui listent les champs sans les utiliser (configuration de la table, alias, formulaires…)
SANS_USAGE = {"fieldConfiguration", "aliases", "defaults", "constraints", "constraintExpressions",
              "attributetableconfig", "excludeAttributesWMS", "excludeAttributesWFS", "editform", "editforminit",
              "editable", "labelOnTop", "reuseLastValue", "widgets", "attributeactions", "conditionalstyles",
              "storedexpressions", "editorlayout", "attributeEditorForm", "dataDefinedFieldProperties",
              "previewExpression", "mapTip"}
TOUJOURS_GARDES = {"fid", "geom", "geometrie", "the_geom", "geometry"}


def champs_donnee(source_racine):
    """Champs réels de la donnée du modèle de conception (GeoPackage de 4-MODELES DE CONCEPTION), ou None."""
    import sqlite3
    if not source_racine:
        return None
    chemin, _, reste = source_racine.partition("|")
    p = os.path.join(CH.dossier("modeles_conception"), chemin)
    if not p.lower().endswith(".gpkg") or not os.path.exists(p):
        return None
    m = re.search(r"layername=([^|]+)", reste)
    try:
        from pathlib import Path
        c = sqlite3.connect(Path(os.path.abspath(p)).as_uri() + "?mode=ro", uri=True)   # lecture seule
        couche = m.group(1) if m else c.execute(
            "select table_name from gpkg_contents where data_type='features'").fetchone()[0]
        noms = [r[1] for r in c.execute('pragma table_info("%s")' % couche.replace('"', '""'))]
        c.close()
        return noms or None
    except Exception:
        return None


def _usages_du_style(r):
    """Retire du style ce qui cite des champs sans les utiliser sur la carte : configuration de la table, aperçu,
    champs virtuels (calculés par QGIS, pas téléchargés), diagrammes désactivés."""
    for e in list(r.iter()):
        if not isinstance(e.tag, str) or e.getparent() is None:
            continue
        if e.tag in SANS_USAGE or e.tag == "expressionfields" or (e.tag == "Option" and e.get("name") == "dualview/previewExpressions"):
            e.getparent().remove(e)
    if not any(d.get("enabled") == "1" for d in r.iter("DiagramCategory")):
        for e in list(r):
            if isinstance(e.tag, str) and "Diagram" in e.tag:
                r.remove(e)


def champs_utilises(comps, nomenclature):
    """{champ: {« volet : couche »}} : champs d'une donnée utilisés par les modèles découpés (symbologie, règles,
    étiquettes, propriétés par expression, jointures, champs calculés) et par le code des calculs (CHAMPS_CODE)."""
    from lxml import etree as ET
    sys.path.insert(0, ICI)
    import generer_registre as gr
    res = {}
    for volet, comp in comps.items():
        couches = json.load(open(os.path.join(comp, "couches.json"), encoding="utf-8"))
        calc = ""
        if os.path.exists(os.path.join(comp, "calculs.json")):
            calc = open(os.path.join(comp, "calculs.json"), encoding="utf-8").read()
        for c in couches:
            if gr.base_fichier(c.get("source_racine") or c.get("source_modele"))[0] != nomenclature:
                continue
            reels = champs_donnee(c.get("source_racine"))
            noms, textes = set(reels or []), [json.dumps(c.get("jointures") or [], ensure_ascii=False)]
            if c["cle"] in calc:
                textes.append(calc)
            for s in [c.get("style")] + list((c.get("variantes") or {}).values()):
                p = os.path.join(comp, s or "")
                if not s or not os.path.exists(p):
                    continue
                r = ET.parse(p).getroot()
                if reels is None:          # donnée du modèle introuvable : champs déclarés par le style (hors virtuels)
                    virtuels = {x.get("name") for e in r.iter("expressionfields") for x in e.iter("field")}
                    noms |= {x.get("name") for x in r.iter("field") if x.get("name") and x.get("name") not in virtuels}
                _usages_du_style(r)
                textes.append(ET.tostring(r, encoding="unicode"))
            txt = "\n".join(textes)
            for n in noms:
                if n.lower() not in TOUJOURS_GARDES and re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(n), txt,
                                                                  re.IGNORECASE):
                    res.setdefault(n, set()).add("%s : %s" % (volet, c["cle"]))
    for n in CHAMPS_CODE.get(nomenclature, ()):
        res.setdefault(n, set()).add("calculs du plugin")
    return res


def controler_champs(sources, comps, alertes):
    """Listing › colonne « champs » : chaque champ utilisé par un modèle doit être gardé (sinon BLOQUANT)."""
    if not comps:
        return
    if str(sources).lower().endswith(".json"):
        conf = json.load(open(sources, encoding="utf-8"))
    else:
        conf = runpy.run_path(sources)["DEFAULT_CONFIG"]
    for g in conf["groups"].values():
        for s in g["sources"]:
            garder = (s.get("conn") or {}).get("champs")
            if not garder:
                continue
            if isinstance(garder, str):
                garder = [x.strip() for x in garder.split("|") if x.strip()]
            utilises = champs_utilises(comps, s["nomenclature"])
            gardes = {x.lower() for x in garder}
            manquants = sorted(n for n in utilises if n.lower() not in gardes)
            if manquants:
                alertes.append({"niveau": "BLOQUANT", "objet": s["nomenclature"],
                                "message": "Listing › colonne « champs » : champ(s) utilisé(s) par les modèles mais "
                                           "non gardé(s) : %s (%s) ; les ajouter à la liste ou modifier les styles"
                                           % (", ".join(manquants), " ; ".join("%s → %s" % (n, ", ".join(sorted(utilises[n])))
                                                                              for n in manquants))})
            else:
                print("   %s : %d champ(s) gardé(s), dont les %d utilisé(s) par les modèles (%s)"
                      % (s["nomenclature"], len(garder), len(utilises), ", ".join(sorted(utilises)) or "aucun"))


def lire_volets():
    """volets.json ; un chemin de modèle écrit avant le 27/11/2026 (préfixe « OUTIL SYNTHESE/ ») est ramené à la racine."""
    volets = json.load(open(os.path.join(CONFIG, "volets.json"), encoding="utf-8"))
    for v in volets:
        v["modele_conception"] = re.sub(r"^OUTIL SYNTHESE[/\\]", "", v["modele_conception"].replace("\\", "/"))
    return volets


def etape(titre):
    print("\n=== %s" % titre, flush=True)


def lancer(*args):
    if not EN_PROCESSUS:
        r = subprocess.run([sys.executable] + list(args), cwd=ICI)
        return r.returncode
    # dans QGIS, sys.executable n'est pas Python : le script est exécuté dans ce processus
    script = os.path.join(ICI, args[0])
    ancien_argv, ancien_path = sys.argv[:], sys.path[:]
    sys.argv = [script] + [str(x) for x in args[1:]]
    sys.path.insert(0, ICI)
    try:
        runpy.run_path(script, run_name="__main__")
        return 0
    except SystemExit as e:
        if e.code in (None, 0):
            return 0
        if not isinstance(e.code, int):
            print(e.code)
            return 1
        return e.code
    except Exception as e:      # erreur d'un outil : trace dans le journal, la chaîne s'arrête proprement
        traceback.print_exc()
        nom = getattr(e, "filename", None)
        if isinstance(e, OSError) and nom and len(str(nom)) >= 248:
            print("\nERREUR : chemin trop long pour Windows (%d caractères, limite 260) : %s"
                  % (len(str(nom)), str(nom)))
        else:
            print("\nERREUR dans %s : %s: %s" % (args[0], type(e).__name__, e))
        return 2
    finally:
        sys.argv, sys.path[:] = ancien_argv, ancien_path


def verifier_modules():
    manquants = []
    for m in ("openpyxl", "lxml"):
        try:
            __import__(m)
        except ImportError:
            manquants.append(m)
    if manquants:
        if EN_PROCESSUS:     # dans QGIS : sys.executable est QGIS, pas Python
            sys.exit("Module(s) Python manquant(s) dans QGIS : %s. Installer depuis l'OSGeo4W Shell : "
                     "python -m pip install %s" % (", ".join(manquants), " ".join(manquants)))
        sys.exit("Module(s) Python manquant(s) : %s. Installer : %s -m pip install --user %s"
                 % (", ".join(manquants), sys.executable, " ".join(manquants)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--catalogue", help="carto-catalogue des experts (lu tel quel) ; défaut : "
                                       "0-SAISIE/Carto-Catalogue_EPES.xlsx (fichiers de refonte : 0-SAISIE)")
    p.add_argument("--listing", help="défaut : 0-SAISIE/Listing données.xlsx")
    p.add_argument("--sans-decoupage", action="store_true")
    p.add_argument("--modele", help="remplace le chemin du modèle de conception (un seul volet)")
    p.add_argument("--publier", action="store_true", help="publier les modèles dans 9-PUBLICATION si aucun BLOQUANT")
    p.add_argument("--restaurer", action="store_true", help="remettre la publication précédente")
    p.add_argument("--chemins", action="store_true", help="afficher les chemins retenus (chemins.json) et s'arrêter")
    a = p.parse_args()
    if a.chemins:
        print(CH.decrire())
        return
    if a.restaurer:
        return restaurer()
    if a.publier and a.sans_decoupage:
        sys.exit("--publier demande le découpage des modèles (sans --sans-decoupage)")
    verifier_modules()
    volets = lire_volets()
    export = os.path.join(REGISTRE, "catalogue_export.json")
    registre = os.path.join(REGISTRE, "registre.json")

    alertes, empreintes, comps = [], {}, {}
    etape("1. Export du catalogue")
    a.catalogue = a.catalogue or fichier_saisie("Carto-Catalogue_EPES.xlsx", alertes)
    a.listing = a.listing or fichier_saisie("Listing données.xlsx", alertes)
    if not os.path.exists(a.catalogue):
        sys.exit("Catalogue introuvable : %s" % a.catalogue)
    print("catalogue : %s" % os.path.relpath(a.catalogue, PROJET))
    args = ["exporter_catalogue.py", a.catalogue, export]
    for r in fichiers_refonte(alertes):
        args += ["--refonte", r]
    if lancer(*args):
        sys.exit("échec de l'export du catalogue")

    etape("1b. Sources de téléchargement (Listing données › Plugin transcription)")
    sources = preparer_sources(a.listing, alertes)

    composants_volets = []
    for v in volets:
        cfg_v = os.path.join(CONFIG, v["volet"])
        if a.sans_decoupage:
            continue
        modele = a.modele or CH.depuis_racine(v["modele_conception"])
        etape("2. Volet %s : découpage de %s" % (v["volet"], os.path.relpath(modele, PROJET)))
        if not os.path.exists(modele):
            sys.exit("Modèle de conception introuvable : %s" % modele)
        travail = tempfile.mkdtemp(prefix="epes_")
        comp = os.path.join(travail, "composants")
        args = ["epes_decoupe.py", modele, "-o", comp, "--sources", sources, "--dossier-modele", v["dossier_modele"]]
        if v.get("nom_projet"):
            args += ["--nom-projet", v["nom_projet"]]
        for f in v.get("fichiers_initiaux", []):
            args += ["--fichier-initial", "%s=%s" % (f["modele"], f["cible"])]
        if lancer(*args):
            sys.exit("échec du découpage")
        if v.get("libelle"):      # libellé affiché par le plugin (0.6.7), ex. « Paysage éolien – Nouvelle charte »
            pj = os.path.join(comp, "projet.json")
            with open(pj, encoding="utf-8") as f:
                contenu = json.load(f)
            contenu["libelle"] = v["libelle"]
            with open(pj, "w", encoding="utf-8") as f:
                json.dump(contenu, f, ensure_ascii=False, indent=1)
        for f in ("extraction.json", "calculs.json", "derivations.json"):
            if os.path.exists(os.path.join(cfg_v, f)):
                shutil.copy2(os.path.join(cfg_v, f), os.path.join(comp, f))
        if os.path.isdir(os.path.join(cfg_v, "donnees")):
            shutil.copytree(os.path.join(cfg_v, "donnees"), os.path.join(comp, "donnees"), dirs_exist_ok=True)
        refs = os.path.join(REGISTRE, "references")
        if os.path.isdir(refs):
            shutil.copytree(refs, os.path.join(comp, "references"), dirs_exist_ok=True)
        if lancer("verif_decoupe.py", modele, comp):
            print("ATTENTION : la vérification du découpage signale des écarts (voir ci-dessus)")
        etape("2. Volet %s : modifications depuis le passage précédent" % v["volet"])
        suivi = suivre_modele(v, comp, modele, alertes)
        etape("2. Volet %s : rangement par carte" % v["volet"])
        biblio_tmp = os.path.join(travail, "bibliotheque")
        if lancer("migrer_vers_bibliotheque.py", "--composants", comp, "--catalogue", export,
                  "--produit", v["produit"], "--segment", v["segment"], "--volet", v["volet"],
                  "--sortie", biblio_tmp, "--modele-conception", v["modele_conception"],
                  *(["--version", v["version_catalogue"]] if v.get("version_catalogue") else [])):
            sys.exit("échec du rangement : la bibliothèque existante n'a pas été modifiée")
        controler_longueurs(v["volet"], os.path.join(biblio_tmp, v["volet"]), alertes)
        cible = os.path.join(BIBLIOTHEQUE, v["volet"])
        try:
            if os.path.exists(cible):
                shutil.rmtree(_long(cible))
            shutil.move(_long(os.path.join(biblio_tmp, v["volet"])), _long(cible))
        except OSError as e:
            sys.exit("échec du remplacement de 2-BIBLIOTHEQUE/%s : %s\n(fichier ouvert ou verrouillé ? fermer le "
                     "fichier, attendre la fin de la synchronisation OneDrive puis relancer)" % (v["volet"], e))
        ecrire_suivi(v["volet"] + ".json", suivi)        # seulement si la bibliothèque a bien été remplacée
        empreintes[v["volet"]] = suivi["empreinte"]
        comps[v["volet"]] = comp
        composants_volets.append(comp)
        print("bibliothèque remplacée : 2-BIBLIOTHEQUE/%s" % v["volet"])

    if comps:
        etape("2b. Champs gardés au téléchargement (Listing › colonne « champs »)")
        controler_champs(sources, comps, alertes)

    etape("3. Registre unique")
    if not composants_volets:
        # sans découpage : la liste des couches de chaque volet est relue dans la bibliothèque
        for v in volets:
            bib = os.path.join(BIBLIOTHEQUE, v["volet"])
            if not os.path.isdir(bib):
                continue
            comp_reg = tempfile.mkdtemp(prefix="epes_reg_")
            for f in ("extraction.json", "calculs.json", "derivations.json"):
                src = os.path.join(CONFIG, v["volet"], f)
                if os.path.exists(src):
                    shutil.copy2(src, comp_reg)
            couches = json.load(open(os.path.join(bib, "communs", "couches_communes.json"), encoding="utf-8"))
            for d in sorted(os.listdir(os.path.join(bib, "cartes"))):
                couches += json.load(open(os.path.join(bib, "cartes", d, "carte.json"), encoding="utf-8"))["couches"]
            json.dump(couches, open(os.path.join(comp_reg, "couches.json"), "w", encoding="utf-8"), ensure_ascii=False)
            composants_volets.append(comp_reg)
    args = ["generer_registre.py", "--extracteur", sources, "--sortie", registre,
            "--bibliotheque", BIBLIOTHEQUE]
    for c in composants_volets:
        args += ["--modele", c]
    if os.path.exists(a.listing):
        args += ["--listing", a.listing]
    if lancer(*args):
        sys.exit("échec du registre")

    etape("4. Suivi des modèles et du plugin")
    controler_fichiers_modeles(volets, alertes)
    controler_publication(volets, empreintes, alertes, a.publier)
    ecrire_suivi("alertes.json", alertes)
    print("%d alerte(s) de suivi" % len(alertes))

    etape("5. Contrôle croisé")
    code = lancer("controler_referentiels.py", RACINE)
    print("\nRapport : %s" % CH.dossier("rapport_controle"))
    if a.publier:
        if code:
            print("\nPUBLICATION ANNULÉE : le contrôle signale au moins un BLOQUANT (voir le rapport). "
                  "Les modèles publiés n'ont pas changé.")
        else:
            publier(volets, comps, empreintes, sources)
    sys.exit(code)


if __name__ == "__main__":
    main()
