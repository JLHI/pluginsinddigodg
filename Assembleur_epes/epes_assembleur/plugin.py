# -*- coding: utf-8 -*-
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction

ICI = os.path.dirname(__file__)
MENU = "&EPES"


class EpesAssembleur:
    """Une seule fenêtre, deux onglets : « Créer un projet » et « Mettre à jour le projet ouvert »
    (données manquantes, compléter le projet, calculs après saisie des aires, statistiques, labels)."""

    def __init__(self, iface):
        self.iface = iface
        self.actions = []
        self.dlg = None
        self.dlg_pub = None
        self.barre = None
        self.act_publier = None

    def initGui(self):  # noqa: N802
        fen = self.iface.mainWindow()
        a = QAction(QIcon(os.path.join(ICI, "icon.svg")), "Créer un projet de mission…", fen)
        a.triggered.connect(lambda: self.ouvrir(0))
        m = QAction(QgsApplication.getThemeIcon("/mActionRefresh.svg"), "Mettre à jour le projet ouvert…", fen)
        m.setToolTip("Données manquantes, compléter le projet, calculs après saisie des aires d'étude, "
                     "statistiques, labels des communes")
        m.triggered.connect(lambda: self.ouvrir(1))
        b = QAction("Aide (LISEZ-MOI)", fen)
        b.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(ICI, "LISEZ-MOI.md"))))
        # réservé aux personnes de 9-PUBLICATION/editeurs.json (affichage seulement : voir modeles_source)
        pub = QAction(QgsApplication.getThemeIcon("/mActionSharingExport.svg"), "Publier les modèles…", fen)
        pub.setToolTip("Refaire la chaîne de l'outil de synthèse et publier les modèles pour tous les utilisateurs")
        pub.triggered.connect(self.publier)
        self.act_publier = pub
        for x in (a, m, pub, b):
            self.iface.addPluginToMenu(MENU, x)
        self.verifier_editeur()
        self.barre = self.iface.addToolBar("EPES")
        self.barre.setObjectName("EPESBarre")
        self.barre.addAction(a)
        self.barre.addAction(m)
        self.actions = [a, m, pub, b]

    def verifier_editeur(self):
        try:
            from .modeles_source import est_editeur
            on = est_editeur()
        except Exception:
            on = False
        if self.act_publier is not None:
            self.act_publier.setVisible(on)

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
        self.actions = []
        if self.barre is not None:
            self.barre.deleteLater()
            self.barre = None

    def publier(self):
        from .dialogue_publication import DialoguePublication
        if self.dlg_pub is not None and self.dlg_pub.isVisible():
            self.dlg_pub.raise_()
            self.dlg_pub.activateWindow()
            return
        self.dlg_pub = DialoguePublication(self.iface.mainWindow(), apres_publication=self._apres_publication)
        self.dlg_pub.show()

    def _apres_publication(self):
        # fenêtre EPES ouverte : liste des modèles relue (sauf traitement en cours)
        if self.dlg is not None and self.dlg.isVisible() and not getattr(self.dlg, "en_cours", False):
            try:
                self.dlg._charger_modeles()
            except Exception:
                pass

    def ouvrir(self, onglet=0):
        self.verifier_editeur()
        from .dialogue import DialogueGeneration
        if self.dlg is not None and self.dlg.isVisible():
            self.dlg.onglets.setCurrentIndex(onglet)
            self.dlg.raise_()
            self.dlg.activateWindow()
            return
        self.dlg = DialogueGeneration(self.iface, self.iface.mainWindow(), onglet)
        self.dlg.show()
