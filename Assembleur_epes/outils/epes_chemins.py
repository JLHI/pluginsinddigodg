# -*- coding: utf-8 -*-
"""
Chemins de l'outil EPES (02/12/2026) : le code (dépôt Forgejo) et les fichiers partagés (GEORAMA) peuvent être
à deux endroits différents.

  - CODE : dossier qui contient outils/, epes_assembleur/, config_transitoire/ (racine du dépôt) ; déduit de
    l'emplacement de ce fichier, rien à régler.
  - RACINE : dossier « PROJET QGIS EPES » sur GEORAMA (0-SAISIE, 2-BIBLIOTHEQUE, 3-REGISTRE,
    4-MODELES DE CONCEPTION, 7-DISTRIBUTION, 8-DOCUMENTATION, 9-PUBLICATION, RAPPORT_CONTROLE.md).

RACINE est cherchée dans cet ordre (le premier dossier qui existe et contient 0-SAISIE est retenu) :
  1. variable d'environnement EPES_RACINE ;
  2. chemins.local.json à la racine du dépôt (propre à chaque poste, jamais versionné : le SharePoint n'est pas
     synchronisé au même endroit chez tout le monde) ;
  3. dossier parent du code (organisation historique : 6-CODE rangé dans PROJET QGIS EPES) ;
  4. chemins.json à la racine du dépôt (valeur commune, versionnée).
racine_georama accepte un chemin ou une liste de chemins (02/12/2026 : le SharePoint GEORAMA est synchronisé selon
les postes dans C:/1drv/INDDIGO/… ou C:/INDDIGO/…) : le premier qui existe est retenu. EPES_RACINE peut aussi en
contenir plusieurs, séparés par « ; ».
Les noms des sous-dossiers sont lus dans chemins.json (« dossiers »), éventuellement remplacés par ceux de
chemins.local.json ; un chemin absolu y est accepté.

Commande de contrôle : python chaine.py --chemins (affiche les chemins retenus, ne modifie rien).
"""
import json
import os

CODE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FICHIER = os.path.join(CODE, "chemins.json")
FICHIER_LOCAL = os.path.join(CODE, "chemins.local.json")
DOSSIERS_DEFAUT = {
    "saisie": "0-SAISIE",
    "bibliotheque": "2-BIBLIOTHEQUE",
    "registre": "3-REGISTRE",
    "modeles_conception": "4-MODELES DE CONCEPTION",
    "distribution": "7-DISTRIBUTION",
    "documentation": "8-DOCUMENTATION",
    "publication": "9-PUBLICATION",
    "rapport_controle": "RAPPORT_CONTROLE.md",
}


def _lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError as e:
        raise SystemExit("ERREUR : %s illisible (JSON) : %s" % (chemin, e))


CONF = _lire(FICHIER)
CONF_LOCALE = _lire(FICHIER_LOCAL)
DOSSIERS = dict(DOSSIERS_DEFAUT)
DOSSIERS.update(CONF.get("dossiers") or {})
DOSSIERS.update(CONF_LOCALE.get("dossiers") or {})


def _valide(d):
    return bool(d) and os.path.isdir(d) and os.path.isdir(os.path.join(d, DOSSIERS["saisie"]))


def _liste(v):
    """racine_georama : chemin seul ou liste de chemins."""
    if not v:
        return []
    return [str(x) for x in v if x] if isinstance(v, (list, tuple)) else [str(v)]


def candidats():
    """[(origine, chemin)] dans l'ordre de recherche."""
    res = []

    def ajouter(origine, valeurs):
        for i, c in enumerate(valeurs):
            res.append((origine if len(valeurs) == 1 else "%s (%d/%d)" % (origine, i + 1, len(valeurs)), c))
    ajouter("variable EPES_RACINE", [x for x in os.environ.get("EPES_RACINE", "").split(";") if x.strip()])
    ajouter("chemins.local.json", _liste(CONF_LOCALE.get("racine_georama")))
    res.append(("dossier parent du code", os.path.dirname(CODE)))
    ajouter("chemins.json", _liste(CONF.get("racine_georama")))
    return [(o, os.path.abspath(os.path.expanduser(c.strip()))) for o, c in res]


def trouver_racine():
    """(chemin, origine) du dossier PROJET QGIS EPES, ou SystemExit avec la marche à suivre."""
    essais = candidats()
    for origine, c in essais:
        if _valide(c):
            return c, origine
    raise SystemExit(
        "ERREUR : dossier « PROJET QGIS EPES » (GEORAMA) introuvable. Essayés :\n%s\n"
        "Indiquez-le dans %s : {\"racine_georama\": \"C:/…/PROJET QGIS EPES\"} ou une liste "
        "[\"C:/…\", \"D:/…\"] (ou variable EPES_RACINE)."
        % ("\n".join("  - %s : %s" % e for e in essais), FICHIER_LOCAL))


RACINE, ORIGINE = trouver_racine()


def dossier(cle):
    """Chemin d'un dossier ou fichier partagé (clé de DOSSIERS), relatif à RACINE sauf s'il est absolu."""
    v = DOSSIERS[cle]
    return v if os.path.isabs(v) else os.path.join(RACINE, v)


def depuis_racine(rel):
    """Chemin écrit relativement à PROJET QGIS EPES (ex. volets.json › modele_conception
    « 4-MODELES DE CONCEPTION/8-PROJETS QGIS/… ») : le premier dossier suit DOSSIERS s'il a été déplacé."""
    rel = rel.replace("\\", "/")
    tete, _, reste = rel.partition("/")
    for cle, defaut in DOSSIERS_DEFAUT.items():
        if tete == defaut:
            return os.path.join(dossier(cle), reste) if reste else dossier(cle)
    return os.path.join(RACINE, rel)


def decrire():
    lignes = ["Code (dépôt)       : %s" % CODE,
              "PROJET QGIS EPES   : %s   (trouvé par : %s)" % (RACINE, ORIGINE)]
    for cle in DOSSIERS:
        p = dossier(cle)
        lignes.append("  %-18s : %s%s" % (cle, p, "" if os.path.exists(p) else "   [ABSENT]"))
    return "\n".join(lignes)
