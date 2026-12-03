# -*- coding: utf-8 -*-
"""
Source des modèles (plugin 0.6.0) : modèles publiés dans le dossier partagé, sinon copie interne du plugin.

Les modèles (dossiers de composants : couches, styles, mises en page, thèmes, configuration) sont publiés par la
chaîne (6-CODE/outils/chaine.py --publier, ou menu EPES › Publier les modèles…) dans
9-PUBLICATION/modeles/<volet> (dossier PROJET QGIS EPES), avec publication.json (écrit en dernier). Le plugin les lit à
l'ouverture de sa fenêtre : une modification de modèle arrive chez tout le monde sans réinstaller le plugin.

La publication n'est utilisée que si elle est complète et lisible par cette version du plugin :
  - publication.json présent, format connu (FORMATS_LUS), plugin_min ≤ version du plugin ;
  - chaque modèle : dossier présent, même nombre de fichiers et même signature (chemins + tailles) qu'à la
    publication (sinon synchronisation OneDrive en cours ou dossier modifié à la main).
Sinon le plugin utilise sa copie interne (modeles/) et l'indique dans la fenêtre.

Sources de téléchargement : la publication contient aussi sources.json (onglet « Plugin transcription » du Listing
données, converti et contrôlé par la chaîne). appliquer_sources() remplace en mémoire la configuration de
l'extracteur (extracteur/sources.py › DEFAULT_CONFIG, qui reste la copie de secours) ; une source d'un type que ce
plugin ne traite pas est ignorée et signalée.

editeurs.json (liste d'identifiants Windows) n'affiche le menu « Publier les modèles… » qu'aux personnes
désignées. Ce n'est pas un contrôle d'accès : les droits d'écriture du dossier partagé restent ceux de OneDrive /
SharePoint.
"""
import copy
import getpass
import hashlib
import json
import os
import re

ICI = os.path.dirname(os.path.abspath(__file__))
EMBARQUES = os.path.join(ICI, "modeles")
PROJET_DEFAUT = r"C:\1drv\INDDIGO\GEOMATIQUE - GEORAMA\02-DEVELOPPEMENT\PROJET QGIS EPES"
DOSSIER_DEFAUT = PROJET_DEFAUT + r"\9-PUBLICATION"
# 0.6.4 (27/11/2026) : dossier OUTIL SYNTHESE supprimé, 9-PUBLICATION est à la racine de PROJET QGIS EPES.
# Emplacements essayés dans l'ordre si le dossier mémorisé ne contient pas de publication.
ANCIEN_INTERMEDIAIRE = "OUTIL SYNTHESE"
# 0.6.17 (02/12/2026) : le SharePoint GEORAMA est synchronisé selon les postes dans C:\1drv\INDDIGO (resynchronisation)
# ou C:\INDDIGO (emplacement d'origine, à la racine de C:) ; les deux sont essayés.
PROJETS_DEFAUT = (PROJET_DEFAUT, r"C:\INDDIGO\GEOMATIQUE - GEORAMA\02-DEVELOPPEMENT\PROJET QGIS EPES")
CANDIDATS = tuple(p + r"\9-PUBLICATION" for p in PROJETS_DEFAUT) + tuple(
    p + "\\" + ANCIEN_INTERMEDIAIRE + r"\9-PUBLICATION" for p in PROJETS_DEFAUT)
CLE_DOSSIER = "epes_assembleur/dossier_publication"
CLE_INTERNE = "epes_assembleur/modeles_internes"       # "1" : forcer la copie interne (dépannage)
FORMATS_LUS = {1}
GROUPES = ("Communs", "Paysage", "EIE", "MNB")
# types traités par extracteur/connectors.py › fetch_source (même liste que outils/sources_listing.py)
TYPES_SOURCES = {"manual", "raster", "postgis", "wfs", "api_geojson", "api_datatourisme", "itineraires_merged",
                 "api_overpass", "api_csv_point", "api_arcgis", "api_adp_dynamic", "raster_ign", "raster_slope"}

_cache = {"cle": None, "etat": None}


def _reglages():
    from qgis.PyQt.QtCore import QSettings
    return QSettings()


def _a_publication(d):
    return bool(d) and os.path.isfile(os.path.join(d, "publication.json"))


def _variantes(d):
    """Le dossier mémorisé, puis le même sans / avec le dossier intermédiaire OUTIL SYNTHESE (déplacement du
    27/11/2026 ; utile quand le SharePoint est synchronisé ailleurs que dans C:\\1drv)."""
    if not d:
        return []
    d = os.path.normpath(d)
    res = [d]
    parent, nom = os.path.split(d)
    if os.path.basename(parent).upper() == ANCIEN_INTERMEDIAIRE:
        res.append(os.path.join(os.path.dirname(parent), nom))
    else:
        res.append(os.path.join(parent, ANCIEN_INTERMEDIAIRE, nom))
    return res


def dossier_publication():
    """Dossier de publication : le dossier mémorisé (« changer… ») s'il contient une publication, sinon le premier
    emplacement connu qui en contient une (nouveau puis ancien), sinon le dossier mémorisé ou le défaut."""
    try:
        d = _reglages().value(CLE_DOSSIER, "") or ""
    except Exception:
        d = ""
    for c in _variantes(d) + list(CANDIDATS):
        if _a_publication(c):
            return c
    return d or DOSSIER_DEFAUT


def definir_dossier_publication(d):
    _reglages().setValue(CLE_DOSSIER, d or "")
    invalider()


def forcer_interne():
    try:
        return str(_reglages().value(CLE_INTERNE, "0")) == "1"
    except Exception:
        return False


def definir_forcer_interne(on):
    _reglages().setValue(CLE_INTERNE, "1" if on else "0")
    invalider()


def version_plugin():
    try:
        # version.txt et non metadata.txt : un second metadata.txt casse l'installation de PluginsInddigoDG
        with open(os.path.join(ICI, "version.txt"), encoding="utf-8") as f:
            return next((l.split("=", 1)[1].strip() for l in f if l.startswith("version=")), "0")
    except OSError:
        return "0"


def _v(t):
    return [int(x) for x in re.findall(r"\d+", str(t or "0"))]


def signature(dossier):
    """Même calcul que chaine.signature : md5 des « chemin|taille » triés, nombre de fichiers."""
    lignes = []
    for d, _, fichiers in os.walk(dossier):
        for f in fichiers:
            ch = os.path.join(d, f)
            lignes.append("%s|%d" % (os.path.relpath(ch, dossier).replace(os.sep, "/"), os.path.getsize(ch)))
    return hashlib.md5("\n".join(sorted(lignes)).encode("utf-8")).hexdigest(), len(lignes)


def lire_publication(dossier=None):
    dossier = dossier or dossier_publication()
    try:
        with open(os.path.join(dossier, "publication.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def md5_fichier(chemin):
    h = hashlib.md5()
    with open(chemin, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _verifier(dossier):
    """(True, meta, "") si la publication est utilisable, sinon (False, meta ou None, raison)."""
    if not os.path.isdir(dossier):
        return False, None, "dossier de publication introuvable (%s)" % dossier
    meta = lire_publication(dossier)
    if meta is None:
        return False, None, "aucune publication (publication.json absent ou illisible)"
    if meta.get("format") not in FORMATS_LUS:
        return False, meta, "publication au format %s, non lu par ce plugin : installez la dernière version" % meta.get("format")
    if meta.get("plugin_min") and _v(meta["plugin_min"]) > _v(version_plugin()):
        return False, meta, ("publication prévue pour le plugin %s ou plus récent (installé : %s) : installez la "
                             "dernière version du plugin" % (meta["plugin_min"], version_plugin()))
    if not meta.get("modeles"):
        return False, meta, "publication sans modèle"
    for volet, m in meta["modeles"].items():
        d = os.path.join(dossier, "modeles", volet)
        if not os.path.exists(os.path.join(d, "couches.json")):
            return False, meta, "modèle %s absent de la publication (synchronisation en cours ?)" % volet
        sig, n = signature(d)
        if n != m.get("fichiers") or (m.get("signature") and sig != m["signature"]):
            return False, meta, ("modèle %s incomplet ou différent de la publication (%d fichier(s) sur %s) : "
                                 "synchronisation OneDrive en cours ?" % (volet, n, m.get("fichiers")))
    src = meta.get("sources")
    if src:
        ch = os.path.join(dossier, src.get("fichier", "sources.json"))
        if not os.path.exists(ch) or md5_fichier(ch) != src.get("md5"):
            return False, meta, "sources de téléchargement incomplètes ou différentes de la publication (synchronisation OneDrive en cours ?)"
    return True, meta, ""


def etat(rafraichir=False):
    """{"publie": bool, "dossier_modeles", "dossier_publication", "meta", "raison", "texte"}.
    Résultat gardé tant que publication.json ne change pas (une publication invalide est revérifiée à chaque appel)."""
    pub = dossier_publication()
    pj = os.path.join(pub, "publication.json")
    try:
        st = os.stat(pj)
        cle = (pub, st.st_mtime, st.st_size, forcer_interne())
    except OSError:
        cle = None
    if not rafraichir and cle and _cache["cle"] == cle:
        return _cache["etat"]
    if forcer_interne():
        ok, meta, raison = False, lire_publication(pub), "copie interne forcée (réglage de dépannage)"
    else:
        ok, meta, raison = _verifier(pub)
    e = {"publie": ok, "dossier_publication": pub, "meta": meta, "raison": raison,
         "dossier_modeles": os.path.join(pub, "modeles") if ok else EMBARQUES}
    if ok:
        e["texte"] = "modèles publiés le %s par %s" % (_date(meta.get("publie_le")), meta.get("par", "?"))
    else:
        e["texte"] = "copie interne du plugin %s (%s)" % (version_plugin(), raison)
    if ok:
        _cache.update(cle=cle, etat=e)
    else:
        _cache.update(cle=None, etat=None)
    return e


def _date(iso):
    if not iso:
        return "?"
    j, _, h = str(iso).partition("T")
    a, m, d = (j.split("-") + ["", "", ""])[:3]
    return "%s/%s/%s %s" % (d, m, a, h[:5])


_sources = {"embarquees": None}


def appliquer_sources(e=None):
    """Configuration de l'extracteur = sources publiées (si la publication est utilisée et en contient), sinon copie
    interne. Le dictionnaire DEFAULT_CONFIG est modifié en place (partagé par l'extracteur et extraction.py) ; les
    sources supplémentaires des modèles (extraction.json) sont ajoutées ensuite par le dialogue.
    Retourne {"origine": "publiees" | "interne", "nombre", "ignorees": [texte]}."""
    from .extracteur.sources import DEFAULT_CONFIG
    e = e or etat()
    if _sources["embarquees"] is None:
        _sources["embarquees"] = copy.deepcopy(DEFAULT_CONFIG)
    base, origine, ignorees = _sources["embarquees"], "interne", []
    meta = e.get("meta") or {}
    if e.get("publie") and meta.get("sources"):
        try:
            with open(os.path.join(e["dossier_publication"], meta["sources"].get("fichier", "sources.json")),
                      encoding="utf-8") as f:
                groupes = json.load(f)["groups"]
            propre = {}
            for g, d in groupes.items():
                garde = []
                for x in d.get("sources", []):
                    if x.get("type") in TYPES_SOURCES and x.get("id"):
                        garde.append(x)
                    else:
                        ignorees.append("%s (type « %s » non traité par le plugin %s)"
                                        % (x.get("id", "?"), x.get("type"), version_plugin()))
                propre[g] = {"sources": garde}
            base, origine = {"groups": propre}, "publiees"
        except Exception as err:  # publication illisible : copie interne
            ignorees.append("sources publiées illisibles (%s) : copie interne utilisée" % err)
    neuf = copy.deepcopy(base)
    for g in GROUPES:
        neuf["groups"].setdefault(g, {"sources": []})
    DEFAULT_CONFIG.clear()
    DEFAULT_CONFIG.update(neuf)
    res = {"origine": origine, "ignorees": ignorees,
           "nombre": sum(len(d["sources"]) for d in neuf["groups"].values())}
    e["sources"] = res
    return res


def dossier_modeles():
    """Dossier contenant un sous-dossier par modèle (volet)."""
    return etat()["dossier_modeles"]


def invalider():
    _cache.update(cle=None, etat=None)


# ------------------------------------------------------------------ éditeurs
def utilisateur():
    return (os.environ.get("USERNAME") or getpass.getuser() or "").strip()


def editeurs(dossier=None):
    try:
        with open(os.path.join(dossier or dossier_publication(), "editeurs.json"), encoding="utf-8") as f:
            return [str(x).strip().lower() for x in json.load(f).get("editeurs", [])]
    except Exception:
        return []


def est_editeur():
    return utilisateur().lower() in editeurs()


CLE_CHAINE = "epes_assembleur/chaine"     # 0.6.16 : chaine.py choisi par l'éditeur (code dans un dépôt Forgejo)


def chaine():
    """Chemin de chaine.py : celui choisi dans la fenêtre « Publier les modèles » (code rangé dans un dépôt Forgejo,
    0.6.16), sinon celui du dépôt quand le plugin y est lancé (<dépôt>/outils, 0.6.18), sinon à côté du dossier de
    publication (PROJET QGIS EPES/6-CODE/outils, organisation historique)."""
    choisi = str(_reglages().value(CLE_CHAINE, "") or "")
    if choisi and os.path.isfile(choisi):
        return choisi
    voisine = os.path.normpath(os.path.join(ICI, "..", "outils", "chaine.py"))
    if os.path.isfile(voisine):     # 0.6.18 : plugin lancé depuis le dépôt (ex. PluginsInddigoDG/Assembleur_epes)
        return voisine
    return os.path.join(os.path.dirname(os.path.normpath(dossier_publication())), "6-CODE", "outils", "chaine.py")


def choisir_chaine(chemin):
    """Mémorise l'emplacement de chaine.py (vide : retour à l'emplacement historique)."""
    _reglages().setValue(CLE_CHAINE, chemin or "")
