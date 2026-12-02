# -*- coding: utf-8 -*-
"""
Pictos partagés : les images encapsulées (base64) des mises en page et des styles sont stockées
une seule fois dans communs/pictos/ et remplacées dans les fichiers par un jeton {{picto:<id>}}.
L'assemblage remet l'image encapsulée dans le projet de la mission (projet autonome).

extraire(texte, dossier_pictos, index, fichier) -> texte avec jetons
restaurer(texte, dossier_pictos)                -> texte d'origine, à l'octet près
"""
import base64
import hashlib
import os
import re

MOTIF = re.compile(r"base64:([A-Za-z0-9+/=]{64,})")
JETON = re.compile(r"\{\{picto:([a-z0-9_]+)\}\}")


def _type(contenu_b64):
    try:
        tete = base64.b64decode(contenu_b64[:64] + "=" * (-len(contenu_b64[:64]) % 4))
    except Exception:
        return "bin"
    if tete.startswith(b"\x89PNG"):
        return "png"
    if tete.lstrip().startswith((b"<svg", b"<?xml")):
        return "svg"
    if tete.startswith(b"\xff\xd8"):
        return "jpg"
    return "bin"


def extraire(texte, dossier_pictos, index, fichier):
    os.makedirs(dossier_pictos, exist_ok=True)

    def remplacer(m):
        b64 = m.group(1)
        empreinte = hashlib.md5(b64.encode("ascii")).hexdigest()[:10]
        pid = "picto_" + empreinte
        ext = _type(b64)
        e = index.setdefault(pid, {"fichier": pid + "." + ext + ".b64", "type": ext, "taille_octets": len(b64) * 3 // 4,
                                    "utilise_par": []})
        chemin = os.path.join(dossier_pictos, e["fichier"])
        if not os.path.exists(chemin):
            with open(chemin, "w", encoding="ascii", newline="") as f:
                f.write(b64)                 # texte base64 exact, pour une restitution à l'octet près
            if ext in ("svg", "png", "jpg"):  # copie lisible pour l'aperçu
                with open(os.path.join(dossier_pictos, pid + "." + ext), "wb") as f:
                    f.write(base64.b64decode(b64 + "=" * (-len(b64) % 4)))
        if fichier not in e["utilise_par"]:
            e["utilise_par"].append(fichier)
        return "{{picto:%s}}" % pid

    return MOTIF.sub(remplacer, texte)


def restaurer(texte, dossier_pictos):
    def remettre(m):
        pid = m.group(1)
        cand = [f for f in os.listdir(dossier_pictos) if f.startswith(pid + ".") and f.endswith(".b64")]
        if not cand:
            raise KeyError("picto introuvable : %s" % pid)
        with open(os.path.join(dossier_pictos, cand[0]), encoding="ascii") as f:
            return "base64:" + f.read()
    return JETON.sub(remettre, texte)
