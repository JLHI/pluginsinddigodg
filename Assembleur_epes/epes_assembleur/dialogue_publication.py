# -*- coding: utf-8 -*-
"""
Fenêtre « Publier les modèles » (plugin 0.6.0), réservée aux personnes de 9-PUBLICATION/editeurs.json.

Lance la chaîne de l'outil de synthèse (PROJET QGIS EPES/6-CODE/outils/chaine.py) dans QGIS :
export du carto-catalogue, découpage des modèles de conception, bibliothèque, registre, contrôle croisé, puis
publication des modèles dans 9-PUBLICATION si le contrôle ne signale aucun BLOQUANT. Les autres postes utilisent
les modèles publiés à la prochaine ouverture de la fenêtre EPES (après synchronisation OneDrive).
« Revenir à la publication précédente » remet la publication gardée dans 9-PUBLICATION/_precedentes.

La chaîne est exécutée dans le processus de QGIS (pas d'interpréteur Python séparé sous Windows) : sa sortie est
affichée dans le journal ; la fenêtre ne peut pas être fermée pendant l'exécution.
"""
import glob
import io
import os
import queue
import runpy
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout

from qgis.PyQt.QtCore import QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QFont
from qgis.PyQt.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)
from qgis.core import QgsApplication, QgsTask

from . import modeles_source as ms

MODULES_CHAINE = ("openpyxl", "lxml")


class _Flux(io.TextIOBase):
    def __init__(self, file_attente):
        super().__init__()
        self.q = file_attente

    def write(self, t):
        if t:
            self.q.put(t)
        return len(t)

    def flush(self):
        pass


class TacheChaine(QgsTask):
    """Exécute chaine.py avec les arguments donnés ; sortie dans la file `q`, code de retour dans `code`."""

    def __init__(self, chaine, args, q):
        super().__init__("EPES – chaîne de l'outil de synthèse", QgsTask.Flags())
        self.chaine, self.args, self.q, self.code = chaine, list(args), q, None

    def run(self):
        flux = _Flux(self.q)
        dossier = os.path.dirname(self.chaine)
        ancien_argv, ancien_path = list(getattr(sys, "argv", [])), sys.path[:]
        avant = set(sys.modules)
        os.environ["EPES_EN_PROCESSUS"] = "1"
        sys.argv = [self.chaine] + self.args
        sys.path.insert(0, dossier)
        try:
            with redirect_stdout(flux), redirect_stderr(flux):
                try:
                    runpy.run_path(self.chaine, run_name="__main__")
                    self.code = 0
                except SystemExit as e:
                    if e.code in (None, 0):
                        self.code = 0
                    elif isinstance(e.code, int):
                        self.code = e.code
                    else:
                        print(e.code)
                        self.code = 1
                except Exception:
                    traceback.print_exc()
                    self.code = 2
        finally:
            sys.argv, sys.path[:] = ancien_argv, ancien_path
            os.environ.pop("EPES_EN_PROCESSUS", None)
            # modules des outils (epes_decoupe, epes_projet…) : relus au prochain lancement
            racine = os.path.normcase(os.path.abspath(dossier))
            for n in list(set(sys.modules) - avant):
                f = getattr(sys.modules.get(n), "__file__", None) or ""
                if os.path.normcase(os.path.abspath(f)).startswith(racine):
                    sys.modules.pop(n, None)
        return True


class DialoguePublication(QDialog):

    def __init__(self, parent=None, apres_publication=None):
        super().__init__(parent)
        self.setWindowTitle("EPES – Publier les modèles")
        self.resize(820, 620)
        self.apres_publication = apres_publication
        self.tache = None
        self.action = None
        self.q = queue.Queue()
        lay = QVBoxLayout(self)
        self.lb_etat = QLabel()
        self.lb_etat.setWordWrap(True)
        lay.addWidget(self.lb_etat)
        aide = QLabel(
            "« Publier » refait la chaîne de l'outil de synthèse (export du carto-catalogue, découpage des modèles de "
            "conception, bibliothèque, registre, contrôle croisé) puis, si le contrôle ne signale aucun BLOQUANT, "
            "publie les modèles dans le dossier partagé. Les autres postes les utilisent à la prochaine ouverture de "
            "la fenêtre EPES, une fois OneDrive synchronisé. La durée dépend du nombre de modèles (plusieurs minutes).")
        aide.setWordWrap(True)
        lay.addWidget(aide)
        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setFont(QFont("Consolas", 9))
        lay.addWidget(self.journal, 1)
        h = QHBoxLayout()
        self.bt_publier = QPushButton("Publier les modèles")
        self.bt_publier.clicked.connect(self._publier)
        self.bt_restaurer = QPushButton("Revenir à la publication précédente…")
        self.bt_restaurer.clicked.connect(self._restaurer)
        self.bt_rapport = QPushButton("Rapport de contrôle")
        self.bt_rapport.clicked.connect(lambda: self._ouvrir("RAPPORT_CONTROLE.md"))
        self.bt_journal = QPushButton("Journal des modèles")
        self.bt_journal.clicked.connect(lambda: self._ouvrir(os.path.join("8-DOCUMENTATION", "journal_modeles.md")))
        self.bt_code = QPushButton("Emplacement du code…")     # 0.6.16 : chaine.py rangé dans un dépôt Forgejo
        self.bt_code.setToolTip("Choisir le fichier outils/chaine.py du dépôt du code (Forgejo), quand le code n'est "
                                "plus dans PROJET QGIS EPES/6-CODE. Les chemins de GEORAMA se règlent dans "
                                "chemins.json / chemins.local.json à la racine du dépôt.")
        self.bt_code.clicked.connect(self._choisir_code)
        self.bt_fermer = QPushButton("Fermer")
        self.bt_fermer.clicked.connect(self.close)
        for b in (self.bt_publier, self.bt_restaurer, self.bt_rapport, self.bt_journal, self.bt_code):
            h.addWidget(b)
        h.addStretch(1)
        h.addWidget(self.bt_fermer)
        lay.addLayout(h)
        self.minuteur = QTimer(self)
        self.minuteur.setInterval(200)
        self.minuteur.timeout.connect(self._vider)
        self._rafraichir()

    # ------------------------------------------------------------------ état
    def _racine(self):
        return os.path.dirname(os.path.normpath(ms.dossier_publication()))

    def _precedentes(self):
        """Publications gardées antérieures à la publication actuelle (même règle que chaine.py --restaurer)."""
        actuelle = str((ms.lire_publication() or {}).get("id") or "")
        return sorted(d for d in glob.glob(os.path.join(ms.dossier_publication(), "_precedentes", "*"))
                      if os.path.exists(os.path.join(d, "publication.json"))
                      and (not actuelle or os.path.basename(d) < actuelle))

    def _manquants(self):
        res = []
        for m in MODULES_CHAINE:
            try:
                __import__(m)
            except ImportError:
                res.append(m)
        return res

    def _rafraichir(self):
        e = ms.etat(rafraichir=True)
        meta = ms.lire_publication()
        lignes = ["<b>Utilisateur :</b> %s%s" % (ms.utilisateur(), "" if ms.est_editeur() else
                                                  " <span style='color:#b00'>(absent de editeurs.json)</span>"),
                  "<b>Dossier de publication :</b> %s" % e["dossier_publication"]]
        if meta:
            lignes.append("<b>Publication actuelle :</b> %s par %s – %s" % (
                ms._date(meta.get("publie_le")), meta.get("par", "?"),
                ", ".join("%s v%s" % (v, m.get("version", "?")) for v, m in sorted(meta.get("modeles", {}).items()))))
        else:
            lignes.append("<b>Publication actuelle :</b> aucune")
        if not e["publie"]:
            lignes.append("<span style='color:#b35900'>Sur ce poste : %s</span>" % e["texte"])
        prec = self._precedentes()
        lignes.append("<b>Publications antérieures gardées :</b> %d" % len(prec))
        chaine = ms.chaine()
        manquants = self._manquants()
        if not os.path.exists(chaine):
            lignes.append("<span style='color:#b00'>Chaîne introuvable : %s – bouton « Emplacement du code… » "
                          "pour choisir outils/chaine.py du dépôt</span>" % chaine)
        else:
            lignes.append("<b>Chaîne :</b> %s" % chaine)
        if manquants:
            lignes.append("<span style='color:#b00'>Module(s) Python manquant(s) dans QGIS : %s. Installation : "
                          "OSGeo4W Shell → <code>python -m pip install %s</code> (droits selon votre poste ; "
                          "voir le support informatique si refusé).</span>" % (", ".join(manquants), " ".join(manquants)))
        self.lb_etat.setText("<br>".join(lignes))
        libre = self.tache is None
        self.bt_publier.setEnabled(libre and ms.est_editeur() and os.path.exists(chaine) and not manquants)
        self.bt_restaurer.setEnabled(libre and ms.est_editeur() and os.path.exists(chaine) and bool(prec))
        self.bt_fermer.setEnabled(libre)

    def _choisir_code(self):
        ch, _ = QFileDialog.getOpenFileName(self, "chaine.py du dépôt du code (dossier outils)",
                                            os.path.dirname(ms.chaine()), "chaine.py (chaine.py)")
        if ch:
            ms.choisir_chaine(ch)
            self._rafraichir()

    def _ouvrir(self, rel):
        ch = os.path.join(self._racine(), rel)
        if os.path.exists(ch):
            QDesktopServices.openUrl(QUrl.fromLocalFile(ch))
        else:
            QMessageBox.information(self, "EPES", "Fichier introuvable : %s" % ch)

    # ------------------------------------------------------------------ actions
    def _publier(self):
        r = QMessageBox.question(
            self, "EPES – Publier les modèles",
            "Refaire la chaîne et publier les modèles pour tous les utilisateurs si le contrôle ne signale aucun "
            "BLOQUANT ?\n\nLa bibliothèque (2-BIBLIOTHEQUE), le registre et le rapport de contrôle sont régénérés. "
            "La publication actuelle est gardée et peut être remise en place.")
        if r == QMessageBox.Yes:
            self._lancer(["--publier"], "publier")

    def _restaurer(self):
        prec = self._precedentes()
        m = ms.lire_publication(prec[-1]) or {}
        r = QMessageBox.question(
            self, "EPES – Publication précédente",
            "Remettre la publication du %s (par %s) ?\n\nLa publication actuelle est gardée dans _precedentes."
            % (ms._date(m.get("publie_le")), m.get("par", "?")))
        if r == QMessageBox.Yes:
            self._lancer(["--restaurer"], "restaurer")

    def _lancer(self, args, action):
        self.journal.clear()
        self.action = action
        self.tache = TacheChaine(ms.chaine(), args, self.q)
        self.tache.taskCompleted.connect(self._fini)
        self.tache.taskTerminated.connect(self._fini)
        self._rafraichir()
        self.journal.appendPlainText("chaine.py %s …\n" % " ".join(args))
        QgsApplication.taskManager().addTask(self.tache)
        self.minuteur.start()

    def _vider(self):
        morceaux = []
        while True:
            try:
                morceaux.append(self.q.get_nowait())
            except queue.Empty:
                break
        if morceaux:
            self.journal.moveCursor(self.journal.textCursor().End)
            self.journal.insertPlainText("".join(morceaux))
            self.journal.ensureCursorVisible()

    def _fini(self):
        self._vider()
        self.minuteur.stop()
        code = self.tache.code if self.tache else None
        self.tache = None
        ms.invalider()
        texte = self.journal.toPlainText()
        if self.action == "publier" and code == 0 and "Modèles publiés le" in texte:
            msg = "Modèles publiés. Ils sont utilisés à la prochaine ouverture de la fenêtre EPES."
        elif self.action == "restaurer" and code == 0:
            msg = "Publication précédente remise en place."
        elif self.action == "publier" and code == 1 and "PUBLICATION ANNULÉE" in texte:
            msg = ("Publication annulée : le contrôle signale au moins un BLOQUANT (bouton « Rapport de contrôle »). "
                   "Les modèles publiés n'ont pas changé.")
        else:
            msg = "La chaîne s'est arrêtée (code %s) : voir le journal. Les modèles publiés n'ont pas changé." % code
        self.journal.appendPlainText("\n" + msg)
        self._rafraichir()
        if self.apres_publication and code == 0:
            self.apres_publication()
        QMessageBox.information(self, "EPES", msg)

    def closeEvent(self, ev):  # noqa: N802
        if self.tache is not None:
            QMessageBox.information(self, "EPES", "La chaîne est en cours : attendez la fin avant de fermer.")
            ev.ignore()
            return
        super().closeEvent(ev)

    def reject(self):
        if self.tache is None:
            super().reject()
