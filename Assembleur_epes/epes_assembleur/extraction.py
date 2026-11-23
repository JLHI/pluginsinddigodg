# -*- coding: utf-8 -*-
"""Pilotage de l'extracteur EPES intégré (téléchargement des données sur ZIP + périmètre)."""
import os

from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.core import (
    QgsProcessingAlgRunnerTask, QgsProcessingContext, QgsProcessingFeedback, QgsProject,
)

from .extracteur.epes_data_extractor import AutoDataPrepAlgorithm, _sorted_sources
from .extracteur.sources import DEFAULT_CONFIG

GROUPES = [("Communs", "GROUP_COMMUNS", "LAYERS_COMMUNS"), ("Paysage", "GROUP_PAYSAGE", "LAYERS_PAYSAGE"),
           ("EIE", "GROUP_EIE", "LAYERS_EIE"), ("MNB", "GROUP_MNB", "LAYERS_MNB")]
DISTANCE_MIN_KM = 0.5   # minimum accepté par l'extracteur
TABLES = []             # tables PostgreSQL sans géométrie déclarées par le modèle (extraction.json)


def ajouter_tables(tables):
    for t in tables or []:
        if t.get("id") and not any(x["id"] == t["id"] for x in TABLES):
            TABLES.append(dict(t))


def ajouter_sources(supplementaires):
    """Ajoute à la configuration de l'extracteur (en mémoire) les sources propres au modèle.
    Le fichier sources.py n'est pas modifié. Sans effet si l'identifiant existe déjà."""
    ajoutees = []
    for e in supplementaires or []:
        g, src = e.get("groupe"), e.get("source", {})
        if g not in DEFAULT_CONFIG["groups"] or not src.get("id"):
            continue
        lst = DEFAULT_CONFIG["groups"][g]["sources"]
        if not any(s["id"] == src["id"] for s in lst):
            lst.append(dict(src))
            ajoutees.append(src.get("name", src["id"]))
    return ajoutees


def sources_disponibles():
    """Sources de l'extracteur, dans l'ordre (et avec l'indice) attendu par ses paramètres."""
    res = []
    for g, _, _ in GROUPES:
        if g not in DEFAULT_CONFIG["groups"]:
            continue
        for i, s in enumerate(_sorted_sources(g)):
            res.append({"groupe": g, "index": i, "nom": s.get("name", s["id"]),
                        "nomenclature": s.get("nomenclature", s["id"]), "type": s.get("type", ""),
                        "dossier": s.get("target", {}).get("folder", "")})
    for t in TABLES:
        res.append({"groupe": "Tables", "index": None, "nom": t.get("name", t["id"]),
                    "nomenclature": t["nomenclature"], "type": "table_postgres",
                    "dossier": t["dossier"], "def": t})
    return res


def identifiants_manquants():
    """Mêmes contrôles que le plugin PluginsInddigoDG au démarrage (variables globales QGIS)."""
    from .extracteur.connectors import check_required_credentials
    try:
        return check_required_credentials()
    except Exception as e:
        return ["Vérification des identifiants impossible : %s" % e]


def nomenclatures_du_modele(couches, derivations=None):
    """Sources de l'extracteur dont le modèle a besoin (directement ou via une couche dérivée)."""
    res = {c["origine"].split(":", 1)[1] for c in couches if c["origine"].startswith("extracteur:")}
    res |= {d["nomenclature_extracteur"] for d in (derivations or []) if d.get("nomenclature_extracteur")}
    return res


def fichier_cible(racine, s):
    ext = ".tif" if s["type"].startswith("raster") else ".gpkg"
    return os.path.join(racine, s["dossier"], s["nomenclature"] + ext)


def etat_dernier_lancement(racine):
    """Lit les journaux de l'extracteur : {nom de source: 'ok' | 'echec' | 'ignore'} (dernier état connu)."""
    etat = {}
    for dossier in ("4-DATA VECTEUR", "3-DATA RASTER", "2-DATA TABLEUR"):
        chemin = os.path.join(racine, dossier, "EpesDataExtractorLogs.log")
        if not os.path.exists(chemin):
            continue
        try:
            with open(chemin, encoding="utf-8") as f:
                blocs = f.read().split("=== EpesDataExtractor")
        except Exception:
            continue
        for ligne in "\n".join(blocs[1:]).splitlines():   # tous les lancements : le plus récent l'emporte
            ligne = ligne.strip()
            if ligne.startswith("✓ "):
                etat[ligne[2:].split(" : ")[0].strip()] = "ok"
            elif ligne.startswith("✗ "):
                etat[ligne[2:].split(" — ")[0].strip()] = "echec"
            elif ligne.startswith("— ") and ligne.endswith("(ignoré)"):
                etat[ligne[2:-len("(ignoré)")].strip()] = "ignore"
    return etat


def fichier_douteux(chemin):
    """Fichier présent mais illisible ou sans aucune entité (téléchargement probablement raté)."""
    from qgis.core import QgsRasterLayer, QgsVectorLayer
    if chemin.lower().endswith(".tif"):
        return not QgsRasterLayer(chemin, "t", "gdal").isValid()
    lyr = QgsVectorLayer(chemin, "t", "ogr")
    return (not lyr.isValid()) or lyr.featureCount() == 0


def mettre_de_cote(chemin):
    """Renomme un fichier douteux (jamais supprimé ni écrasé) pour permettre un nouveau téléchargement."""
    import datetime
    dest = "%s.ancien_%s" % (chemin, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.rename(chemin, dest)
    return dest


def parametres(zip_source, km, racine, selection):
    # garde-fou : une donnée déjà présente n'est jamais confiée à l'extracteur (il écraserait le fichier)
    selection = [s for s in selection if not os.path.exists(fichier_cible(racine, s))]
    p = {"INPUT_POLYGON": zip_source, "BUFFER_DISTANCE": km, "OUTPUT_FOLDER": racine,
         "VERBOSE_LOGS": True, "WRITE_LOGS": True}   # détail complet : on voit pourquoi une source est « ignorée »
    for g, pg, pl in GROUPES:
        idx = sorted(s["index"] for s in selection if s["groupe"] == g)
        p[pg] = bool(idx)
        p[pl] = idx
    return p


class Relais(QObject):
    """Transmet les messages du fil de l'extraction vers l'interface."""
    message = pyqtSignal(str)


class RetourExtraction(QgsProcessingFeedback):
    def __init__(self, relais):
        super().__init__()
        self.relais = relais

    def pushInfo(self, m):  # noqa: N802
        self.relais.message.emit(m)

    def pushWarning(self, m):  # noqa: N802
        self.relais.message.emit("ATTENTION : " + m)

    def reportError(self, m, fatalError=False):  # noqa: N802
        self.relais.message.emit("ERREUR : " + m)

    def pushCommandInfo(self, m):  # noqa: N802
        pass

    def pushDebugInfo(self, m):  # noqa: N802
        pass

    def pushConsoleInfo(self, m):  # noqa: N802
        pass


class Extraction:
    """Lance l'extracteur en tâche de fond ; `fin(ok)` est appelé à la fin (fil principal)."""

    def __init__(self, params, journal, fin):
        self.relais = Relais()
        self.relais.message.connect(journal)
        self.feedback = RetourExtraction(self.relais)
        self.context = QgsProcessingContext()
        self.context.setProject(QgsProject.instance())
        self.alg = AutoDataPrepAlgorithm().create({})
        self.tache = QgsProcessingAlgRunnerTask(self.alg, params, self.context, self.feedback)
        self.tache.executed.connect(lambda ok, res: fin(ok))

    def lancer(self):
        from qgis.core import QgsApplication
        # le cache de l'Atlas des patrimoines est global au module : un échec ne doit pas être réutilisé
        from .extracteur import connectors
        connectors._adp_rss_cache.clear()
        QgsApplication.taskManager().addTask(self.tache)

    def annuler(self):
        self.feedback.cancel()
