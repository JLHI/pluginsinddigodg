# -*- coding: utf-8 -*-
"""Fenêtre « Mettre à jour depuis le modèle » : changements du modèle depuis la création du projet, à cocher."""
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)


class DialogueMajModele(QDialog):
    def __init__(self, analyse, parent=None):
        super().__init__(parent)
        self.setWindowTitle("EPES – Mettre à jour depuis le modèle")
        self.setMinimumSize(720, 480)
        self.analyse = analyse
        v = QVBoxLayout(self)
        aide = QLabel("Changements faits dans le modèle depuis la création du projet. Seuls les éléments cochés sont "
                      "appliqués ; un élément que le modèle n'a pas changé n'est jamais touché, même s'il a été "
                      "retouché dans le projet. Le style remplacé reste disponible comme style nommé de la couche "
                      "(« avant mise à jour du … »). Lignes grisées : pour information.")
        aide.setWordWrap(True)
        v.addWidget(aide)
        self.arbre = QTreeWidget()
        self.arbre.setHeaderHidden(True)
        v.addWidget(self.arbre, 1)
        self.items = []
        rien = True
        for m in analyse:
            titre = "%s – projet v%s, modèle v%s" % (m["libelle"], m["version_projet"] or "?", m["version_modele"] or "?")
            if not m["empreinte_connue"]:
                titre += " (projet créé avant la 0.5.22 : changements inconnus, éléments à réappliquer au choix)"
            top = QTreeWidgetItem([titre])
            top.setFlags(top.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            self.arbre.addTopLevelItem(top)
            if not m["propositions"]:
                top.addChild(QTreeWidgetItem(["Aucun changement du modèle depuis la création du projet."]))
            for p in m["propositions"]:
                it = QTreeWidgetItem([p["texte"]])
                if p["applicable"]:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(0, Qt.Checked if p["defaut"] else Qt.Unchecked)
                    self.items.append((m, p, it))
                    rien = False
                else:
                    it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
                    it.setForeground(0, Qt.gray)
                top.addChild(it)
            top.setExpanded(True)
        self.ck_copie = QCheckBox("Garder une copie des mises en page remplacées (« … (avant mise à jour du …) »)")
        self.ck_copie.setChecked(True)
        v.addWidget(self.ck_copie)
        self.ck_completer = QCheckBox("Ajouter aussi les couches nouvelles du modèle (donnée présente)")
        self.ck_completer.setToolTip("Même traitement que « Compléter le projet ».")
        self.ck_completer.setChecked(True)
        v.addWidget(self.ck_completer)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Appliquer")
        bb.button(QDialogButtonBox.Ok).setEnabled(not rien)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def choix(self):
        """{dossier du modèle: [identifiants cochés]}"""
        res = {}
        for m, p, it in self.items:
            if it.checkState(0) == Qt.Checked:
                res.setdefault(m["dossier"], []).append(p["id"])
        return res
