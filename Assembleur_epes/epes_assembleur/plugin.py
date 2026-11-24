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
        self.barre = None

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
        for x in (a, m, b):
            self.iface.addPluginToMenu(MENU, x)
        self.barre = self.iface.addToolBar("EPES")
        self.barre.setObjectName("EPESBarre")
        self.barre.addAction(a)
        self.barre.addAction(m)
        self.actions = [a, m, b]

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
        self.actions = []
        if self.barre is not None:
            self.barre.deleteLater()
            self.barre = None

    def ouvrir(self, onglet=0):
        from .dialogue import DialogueGeneration
        if self.dlg is not None and self.dlg.isVisible():
            self.dlg.onglets.setCurrentIndex(onglet)
            self.dlg.raise_()
            self.dlg.activateWindow()
            return
        self.dlg = DialogueGeneration(self.iface, self.iface.mainWindow(), onglet)
        self.dlg.show()
