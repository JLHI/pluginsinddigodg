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
        a = QAction(QIcon(os.path.join(ICI, "icon.svg")), "Créer un projet de mission…", self.iface.mainWindow())
        a.triggered.connect(self.ouvrir)
        self.iface.addToolBarIcon(a)
        self.iface.addPluginToMenu(MENU, a)
        c = QAction("Mettre à jour les calculs (relief, points haut et bas, villes et temps d'accès, statistiques par aire)", self.iface.mainWindow())
        c.triggered.connect(self.mettre_a_jour)
        self.iface.addPluginToMenu(MENU, c)
        b = QAction("Aide (LISEZ-MOI)", self.iface.mainWindow())
        b.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(ICI, "LISEZ-MOI.md"))))
        self.iface.addPluginToMenu(MENU, b)
        self.actions = [a, c, b]

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
            self.iface.removeToolBarIcon(a)
        self.actions = []

    def mettre_a_jour(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        from .mise_a_jour import mettre_a_jour_calculs
        try:
            ok, msgs = mettre_a_jour_calculs()
        except Exception as e:
            ok, msgs = False, ["Erreur : %s" % e]
        (QMessageBox.information if ok else QMessageBox.warning)(self.iface.mainWindow(), "EPES", "\n".join(msgs))

    def ouvrir(self):
        from .dialogue import DialogueGeneration
        self.dlg = DialogueGeneration(self.iface, self.iface.mainWindow())
        self.dlg.show()
