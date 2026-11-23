# -*- coding: utf-8 -*-
"""Fenêtre « Générer un projet de mission EPES »."""
import json
import os
import re

from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QToolButton,
    QVBoxLayout,
)
from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsMapLayerProxyModel, QgsProject,
    QgsVectorLayer,
)
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox

from .assembleur import Assembleur

ICI = os.path.dirname(__file__)
DOSSIER_MODELES = os.path.join(ICI, "modeles")
CLE_REGLAGES = "epes_assembleur/"
NOM_ALGO_EXTRACTEUR = "autodataprep"


def trouver_extracteur():
    for alg in QgsApplication.processingRegistry().algorithms():
        if alg.name() == NOM_ALGO_EXTRACTEUR:
            return alg.id()
    return None


def lire_distance(txt):
    """Champ libre : accepte « 20 », « 20,5 », « 20.5 km »…"""
    m = re.search(r"\d+(?:[.,]\d+)?", txt or "")
    return float(m.group(0).replace(",", ".")) if m else None


class DialogueGeneration(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.setWindowTitle("EPES – Générer un projet de mission")
        self.setMinimumWidth(640)
        self.reglages = QSettings()
        self.id_extracteur = trouver_extracteur()
        self._construire()
        self._charger_modeles()
        self._zip_change()

    # ------------------------------------------------------------- interface
    def _construire(self):
        lay = QVBoxLayout(self)

        g1 = QGroupBox("Entrée")
        f1 = QFormLayout(g1)
        self.cb_zip = QgsMapLayerComboBox()
        self.cb_zip.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.cb_zip.layerChanged.connect(self._zip_change)
        f1.addRow("ZIP (couche polygone) :", self.cb_zip)
        self.le_distance = QLineEdit(self.reglages.value(CLE_REGLAGES + "distance", ""))
        self.le_distance.setPlaceholderText("saisie libre, en km (ex. 20)")
        f1.addRow("Périmètre autour de la ZIP (km) :", self.le_distance)
        lay.addWidget(g1)

        g2 = QGroupBox("Mission")
        f2 = QFormLayout(g2)
        h = QHBoxLayout()
        self.cb_modele = QComboBox()
        self.bt_modele = QToolButton()
        self.bt_modele.setText("…")
        self.bt_modele.setToolTip("Utiliser un autre dossier de composants")
        self.bt_modele.clicked.connect(self._autre_modele)
        h.addWidget(self.cb_modele, 1)
        h.addWidget(self.bt_modele)
        f2.addRow("Modèle :", h)
        self.fw_racine = QgsFileWidget()
        self.fw_racine.setStorageMode(QgsFileWidget.GetDirectory)
        self.fw_racine.fileChanged.connect(self._proposer_sortie)
        f2.addRow("Dossier de la mission :", self.fw_racine)
        self.le_code = QLineEdit()
        self.le_code.setPlaceholderText("ex. 10014563")
        self.le_code.textChanged.connect(self._proposer_sortie)
        f2.addRow("Code mission :", self.le_code)
        self.le_nom = QLineEdit()
        f2.addRow("Nom du projet :", self.le_nom)
        self.le_client = QLineEdit()
        f2.addRow("Client :", self.le_client)
        self.fw_sortie = QgsFileWidget()
        self.fw_sortie.setStorageMode(QgsFileWidget.SaveFile)
        self.fw_sortie.setFilter("Projet QGIS (*.qgz)")
        f2.addRow("Projet à créer :", self.fw_sortie)
        lay.addWidget(g2)

        self.ck_extraction = QCheckBox("Lancer d'abord l'extraction des données (extracteur EPES)")
        if self.id_extracteur:
            self.ck_extraction.setToolTip("Ouvre l'extracteur pré-rempli avec la ZIP, le périmètre et le dossier de la mission.")
        else:
            self.ck_extraction.setEnabled(False)
            self.ck_extraction.setToolTip("Extracteur EPES non trouvé dans la boîte à outils de traitements.")
        lay.addWidget(self.ck_extraction)

        note = QLabel("Le projet courant sera fermé (il n'est pas enregistré automatiquement). "
                      "Un projet existant n'est jamais écrasé ; aucune donnée n'est modifiée.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #555;")
        lay.addWidget(note)

        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setMinimumHeight(160)
        lay.addWidget(self.journal)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.bt_go = QPushButton("Générer le projet")
        self.bt_go.setDefault(True)
        bb.addButton(self.bt_go, QDialogButtonBox.AcceptRole)
        self.bt_go.clicked.connect(self.generer)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def log(self, m):
        self.journal.appendPlainText(m)
        QgsApplication.processEvents()

    def _charger_modeles(self):
        self.cb_modele.clear()
        if os.path.isdir(DOSSIER_MODELES):
            for d in sorted(os.listdir(DOSSIER_MODELES)):
                chemin = os.path.join(DOSSIER_MODELES, d)
                if os.path.exists(os.path.join(chemin, "couches.json")):
                    self.cb_modele.addItem(self._libelle(chemin, d), chemin)
        autre = self.reglages.value(CLE_REGLAGES + "autre_modele", "")
        if autre and os.path.exists(os.path.join(autre, "couches.json")):
            self.cb_modele.addItem(self._libelle(autre, os.path.basename(autre)) + " (dossier externe)", autre)

    @staticmethod
    def _libelle(chemin, defaut):
        try:
            with open(os.path.join(chemin, "projet.json"), encoding="utf-8") as f:
                v = json.load(f).get("variables", {})
            return "%s – v%s" % (v.get("epes_modele", defaut), v.get("epes_modele_version", "?"))
        except Exception:
            return defaut

    def _autre_modele(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de composants (couches.json, styles, mises_en_page…)")
        if d and os.path.exists(os.path.join(d, "couches.json")):
            self.reglages.setValue(CLE_REGLAGES + "autre_modele", d)
            self._charger_modeles()
            self.cb_modele.setCurrentIndex(self.cb_modele.count() - 1)
        elif d:
            QMessageBox.warning(self, "EPES", "Ce dossier ne contient pas de composants (couches.json absent).")

    def _conf_modele(self):
        try:
            with open(os.path.join(self.cb_modele.currentData(), "projet.json"), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _zip_change(self, *a):
        lyr = self.cb_zip.currentLayer()
        if lyr is None:
            return
        chemin = lyr.source().split("|")[0]
        d = os.path.dirname(chemin)
        for _ in range(6):  # remonter jusqu'au dossier qui contient « 4-DATA VECTEUR »
            if os.path.isdir(os.path.join(d, "4-DATA VECTEUR")):
                self.fw_racine.setFilePath(d)
                m = re.search(r"(\d{8})", os.path.basename(d))
                if m and not self.le_code.text():
                    self.le_code.setText(m.group(1))
                break
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent

    def _proposer_sortie(self, *a):
        racine = self.fw_racine.filePath()
        if not racine:
            return
        conf = self._conf_modele()
        code = self.le_code.text().strip() or "100xxxxx"
        nom = conf.get("nom_projet", "_{code_mission}_projet.qgz").replace("{code_mission}", code)
        self.fw_sortie.setFilePath(os.path.join(racine, conf.get("dossier_projet", ""), nom))

    # ------------------------------------------------------------ génération
    def _erreur(self, m):
        QMessageBox.warning(self, "EPES", m)
        return False

    def generer(self):
        zip_l = self.cb_zip.currentLayer()
        km = lire_distance(self.le_distance.text())
        racine = self.fw_racine.filePath()
        sortie = self.fw_sortie.filePath()
        composants = self.cb_modele.currentData()
        if zip_l is None:
            return self._erreur("Choisissez la couche de la ZIP (ajoutez-la d'abord au projet).")
        if zip_l.providerType() == "memory":
            return self._erreur("La ZIP est une couche temporaire : enregistrez-la dans un fichier.")
        if km is None or km <= 0:
            return self._erreur("Indiquez le périmètre autour de la ZIP, en km.")
        if not racine or not os.path.isdir(racine):
            return self._erreur("Indiquez le dossier de la mission.")
        if not composants:
            return self._erreur("Aucun modèle disponible.")
        if not sortie:
            return self._erreur("Indiquez le projet à créer.")
        if not sortie.lower().endswith(".qgz"):
            sortie += ".qgz"
        if os.path.exists(sortie):
            return self._erreur("Le projet existe déjà :\n%s\n\nIl n'est jamais écrasé. Choisissez un autre nom." % sortie)
        self.reglages.setValue(CLE_REGLAGES + "distance", self.le_distance.text())

        # copie de la ZIP : le projet courant va être fermé
        zip_source = zip_l.source()
        zip_copie = QgsVectorLayer(zip_l.source(), zip_l.name(), zip_l.providerType())
        if not zip_copie.isValid():
            return self._erreur("La source de la ZIP n'est pas lisible.")

        if self.ck_extraction.isChecked() and self.id_extracteur:
            self.log("Ouverture de l'extracteur (ZIP, %s km, dossier de la mission)…" % km)
            import processing
            processing.execAlgorithmDialog(self.id_extracteur, {
                "INPUT_POLYGON": zip_l.source(), "BUFFER_DISTANCE": km, "OUTPUT_FOLDER": racine})
            self.log("Extracteur fermé.")

        prj = QgsProject.instance()
        if prj.isDirty():
            rep = QMessageBox.question(self, "EPES", "Le projet courant a des modifications non enregistrées.\n"
                                       "Le fermer sans enregistrer et générer le projet de mission ?")
            if rep != QMessageBox.Yes:
                return False

        self.bt_go.setEnabled(False)
        self.setCursor(Qt.WaitCursor)
        try:
            prj.clear()
            prj.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
            os.makedirs(os.path.dirname(sortie), exist_ok=True)
            prj.setFileName(sortie)
            valeurs = {"code_mission": self.le_code.text().strip(),
                       "nom_projet_epes": self.le_nom.text().strip(),
                       "nom_client": self.le_client.text().strip()}
            self.log("Génération à partir de : %s" % self.cb_modele.currentText())
            rapport = Assembleur(prj, composants, racine, zip_copie, km, valeurs, journal=self.log).executer()
            ok = prj.write()
            chemin_rapport = os.path.join(os.path.dirname(sortie), "_rapport_generation_EPES.txt")
            with open(chemin_rapport, "w", encoding="utf-8") as f:
                f.write("Projet : %s\nModèle : %s\nZIP : %s\nPérimètre : %s km\n\n"
                        % (sortie, self.cb_modele.currentText(), zip_source, km))
                f.write(rapport.texte())
            self.journal.setPlainText(rapport.texte())
            self.log("\nProjet %s : %s" % ("enregistré" if ok else "NON ENREGISTRÉ", sortie))
            self.log("Rapport : %s" % chemin_rapport)
            if self.iface:
                zl = prj.mapLayersByName(zip_copie.name())
                if zl:
                    self.iface.mapCanvas().setExtent(zl[0].extent().buffered(km * 1000.0))
                    self.iface.mapCanvas().refresh()
        except Exception as e:  # le journal garde la trace, le projet n'est pas enregistré
            self.log("ERREUR : %s" % e)
            QMessageBox.critical(self, "EPES", "Erreur pendant la génération :\n%s" % e)
        finally:
            self.unsetCursor()
            self.bt_go.setEnabled(True)
        return True
