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
        fen = self.iface.mainWindow()
        a = QAction(QIcon(os.path.join(ICI, "icon.svg")), "Créer un projet de mission…", fen)
        a.triggered.connect(self.ouvrir)
        c = QAction("Mettre à jour après saisie des aires d'étude (relief, points haut et bas, villes, étiquettes de "
                    "routes, statistiques, étiquettes limitées aux aires)", fen)
        c.setIconText("Aires d'étude")
        c.setToolTip("À lancer une fois les aires d'étude dessinées ou modifiées : recalcule tout ce qui en dépend "
                     "et limite les étiquettes aux entités situées dans les aires d'étude (sauf départements)")
        c.triggered.connect(lambda: self.lancer("mettre_a_jour_calculs"))
        s = QAction("Mettre à jour les statistiques par aire d'étude", fen)
        s.setToolTip("Recalcule ZVI, monuments historiques et sites par aire d'étude (tableaux 2-3-06 et 2-3-07) "
                     "une fois les aires d'étude dessinées")
        s.triggered.connect(lambda: self.lancer("mettre_a_jour_statistiques"))
        l = QAction("Actualiser le tableau des labels des communes", fen)
        l.setToolTip("Recalcule les labels des communes (2-3-05) : listes de référence et Atlas des patrimoines")
        l.triggered.connect(lambda: self.lancer("actualiser_labels_communes"))
        k = QAction("Compléter le projet (couches dont la donnée est arrivée depuis la création)", fen)
        k.setIconText("Compléter")
        k.setToolTip("Ajoute au projet ouvert les couches du modèle dont la donnée est maintenant présente dans le "
                     "dossier de mission (ex. MNT téléchargé après la création), avec style, groupe, thèmes, "
                     "légendes et calculs ; rien n'est retiré ni écrasé")
        k.triggered.connect(lambda: self.lancer("completer_projet"))
        b = QAction("Aide (LISEZ-MOI)", fen)
        b.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(ICI, "LISEZ-MOI.md"))))
        for x in (a, k, c, s, l, b):
            self.iface.addPluginToMenu(MENU, x)
        # barre d'outils « EPES » : création + deux boutons de mise à jour
        self.barre = self.iface.addToolBar("EPES")
        self.barre.setObjectName("EPESBarre")
        s.setIconText("Stats aires")
        l.setIconText("Labels communes")
        for x in (a, k, c, s, l):
            self.barre.addAction(x)
        self.actions = [a, k, c, s, l, b]

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
        self.actions = []
        if getattr(self, "barre", None) is not None:
            self.barre.deleteLater()
            self.barre = None

    def lancer(self, quoi):
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication, QMessageBox
        from . import mise_a_jour
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok, msgs = getattr(mise_a_jour, quoi)()
        except Exception as e:
            ok, msgs = False, ["Erreur : %s" % e]
        finally:
            QApplication.restoreOverrideCursor()
        (QMessageBox.information if ok else QMessageBox.warning)(self.iface.mainWindow(), "EPES", "\n".join(msgs))

    def ouvrir(self):
        from .dialogue import DialogueGeneration
        self.dlg = DialogueGeneration(self.iface, self.iface.mainWindow())
        self.dlg.show()
