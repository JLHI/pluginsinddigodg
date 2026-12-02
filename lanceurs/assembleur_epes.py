# -*- coding: utf-8 -*-
"""
Lanceur de l'Assembleur EPES (outil de création des projets QGIS de mission EPES, dossier Assembleur_epes).

  - Boîte à outils de traitements › PluginsInddigoDG › Outils › « Assembleur EPES » : ouvre la fenêtre complète
    de l'outil (onglets « Créer un projet » et « Mettre à jour le projet ouvert »). Aucun traitement n'est exécuté :
    le formulaire standard est remplacé par la fenêtre (createCustomParametersWidget, comme « Modéliser des flux »).
  - Menu Extensions › EPES (créer un projet, mettre à jour le projet ouvert, publier les modèles pour les éditeurs,
    aide) et barre d'outils EPES : chargés par PluginsInddigoDG (charger / decharger).

Une seule fenêtre : le menu et la boîte à outils ouvrent la même. La fenêtre reste non modale (la carte QGIS reste
utilisable, ce que demande l'option « Vue de la carte QGIS ») : la boîte à outils ouvre en modal la fenêtre que
renvoie createCustomParametersWidget ; on lui renvoie donc un relais invisible qui ouvre la fenêtre EPES puis se
ferme aussitôt.

Si le plugin « epes_assembleur » installé séparément est aussi actif, c'est sa fenêtre qui est ouverte (pas de
seconde fenêtre) ; désinstaller ce plugin séparé évite d'avoir deux menus EPES.
"""
import os

from qgis.core import QgsProcessingAlgorithm
from qgis.PyQt.QtCore import QCoreApplication, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QDialog

ICONE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "Assembleur_epes", "epes_assembleur", "icon.svg")
_EPES = {"plugin": None}      # instance EpesAssembleur (menu EPES + fenêtre unique)


def _iface():
    from qgis.utils import iface
    return iface


def charger(iface):
    """Menu et barre d'outils EPES (appelé par PluginsInddigoDG.initGui)."""
    if iface is None or _EPES["plugin"] is not None:
        return
    from ..Assembleur_epes.epes_assembleur.plugin import EpesAssembleur
    p = EpesAssembleur(iface)
    p.initGui()
    _EPES["plugin"] = p


def decharger():
    """Retire le menu et la barre d'outils EPES (appelé par PluginsInddigoDG.unload)."""
    p, _EPES["plugin"] = _EPES["plugin"], None
    if p is not None:
        try:
            if p.dlg is not None:
                p.dlg.close()
        except Exception:
            pass
        p.unload()


def instance():
    """Instance qui porte la fenêtre : plugin epes_assembleur séparé s'il est actif, sinon celle de
    PluginsInddigoDG (créée sans menu si charger n'a pas été appelé)."""
    try:
        from qgis.utils import plugins
        separe = plugins.get("epes_assembleur")
        if separe is not None and hasattr(separe, "ouvrir"):
            return separe
    except Exception:
        pass
    if _EPES["plugin"] is None:
        from ..Assembleur_epes.epes_assembleur.plugin import EpesAssembleur
        _EPES["plugin"] = EpesAssembleur(_iface())      # sans initGui : pas de menu, fenêtre seulement
    return _EPES["plugin"]


def ouvrir(onglet=0):
    instance().ouvrir(onglet)


class _Relais(QDialog):
    """Fenêtre invisible renvoyée à la boîte à outils : ouvre la fenêtre EPES (non modale) puis se ferme."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowOpacity(0.0)
        self.resize(1, 1)
        QTimer.singleShot(0, self._ouvrir)

    def _ouvrir(self):
        try:
            ouvrir(0)
        finally:
            self.done(0)


class AssembleurEpesAlgorithm(QgsProcessingAlgorithm):
    """Entrée « Assembleur EPES » du groupe « Outils » : ouvre la fenêtre de l'outil EPES."""

    def tr(self, texte):
        return QCoreApplication.translate("AssembleurEpes", texte)

    def createInstance(self):
        return AssembleurEpesAlgorithm()

    def name(self):
        return "assembleur_epes"

    def displayName(self):
        return self.tr("Assembleur EPES")

    def group(self):
        return self.tr("Outils")

    def groupId(self):
        return "outils"

    def icon(self):
        return QIcon(ICONE) if os.path.exists(ICONE) else super().icon()

    def shortHelpString(self):
        return self.tr(
            "Ouvre la fenêtre de l'Assembleur EPES : création du projet QGIS d'une mission à partir des modèles "
            "publiés (EIE, Paysage), « À la carte », « À la donnée », téléchargement des données sur la ZIP ou la "
            "vue de la carte, mise à jour du projet ouvert. Même fenêtre que le menu Extensions › EPES.")

    def flags(self):
        # pas d'exécution en tâche de fond : processAlgorithm ouvre une fenêtre (thread principal) ; absent du
        # modeleur (rien à enchaîner). Noms des drapeaux selon la version de QGIS (Qgis.ProcessingAlgorithmFlag
        # depuis 3.36, QgsProcessingAlgorithm.Flag* avant).
        try:
            from qgis.core import Qgis
            f = Qgis.ProcessingAlgorithmFlag
            return super().flags() | f.NoThreading | f.HideFromModeler
        except AttributeError:
            return super().flags() | QgsProcessingAlgorithm.FlagNoThreading | QgsProcessingAlgorithm.FlagHideFromModeler

    def initAlgorithm(self, config=None):
        pass

    def createCustomParametersWidget(self, parent=None):
        return _Relais(parent)

    def processAlgorithm(self, parameters, context, feedback):
        # appel par processing.run("PluginsInddigoDG:assembleur_epes") : ouvre la fenêtre, ne calcule rien
        ouvrir(0)
        return {}
