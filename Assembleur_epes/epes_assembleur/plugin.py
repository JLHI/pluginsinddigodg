# -*- coding: utf-8 -*-
import os

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction

ICI = os.path.dirname(__file__)
MENU = "&EPES"


class EpesAssembleur:
    def __init__(self, iface):
        self.iface = iface
        self.actions = []
        self.dlg = None

    def initGui(self):  # noqa: N802
        a = QAction(QIcon(os.path.join(ICI, "icon.svg")), "Générer un projet de mission…", self.iface.mainWindow())
        a.triggered.connect(self.ouvrir)
        self.iface.addToolBarIcon(a)
        self.iface.addPluginToMenu(MENU, a)
        b = QAction("Aide (LISEZ-MOI)", self.iface.mainWindow())
        b.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(ICI, "LISEZ-MOI.md"))))
        self.iface.addPluginToMenu(MENU, b)
        self.actions = [a, b]

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
            self.iface.removeToolBarIcon(a)
        self.actions = []

    def ouvrir(self):
        from .dialogue import DialogueGeneration
        self.dlg = DialogueGeneration(self.iface, self.iface.mainWindow())
        self.dlg.show()
