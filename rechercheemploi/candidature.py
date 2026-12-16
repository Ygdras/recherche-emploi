"""Lettre de motivation et envoi par e-mail (toujours après validation dans la fenêtre d'envoi)."""
import mimetypes
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from .models import Offre


class _Defaut(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def lettre(modele: str, o: Offre, reglages: dict) -> str:
    ville = o.lieu.split("-")[-1].strip().title() if o.lieu else ""
    valeurs = _Defaut(
        poste=o.titre or "proposé", entreprise=o.entreprise or "votre entreprise",
        ville=ville, ville_phrase=f" à {ville}" if ville else "", competences=reglages.get("competences") or "votre domaine",
        mots_communs=", ".join(o.mots_communs[:4]),
        nom=reglages.get("nom", ""), telephone=reglages.get("telephone", ""),
    )
    return modele.format_map(valeurs)


def objet(modele: str, o: Offre) -> str:
    return modele.format_map(_Defaut(poste=o.titre, entreprise=o.entreprise))


def envoyer(reglages: dict, destinataire: str, sujet: str, corps: str, pieces: list[str]) -> None:
    msg = EmailMessage()
    msg["From"] = reglages["smtp_email"]
    msg["To"] = destinataire
    msg["Subject"] = sujet
    msg.set_content(corps)
    for p in pieces:
        p = Path(p)
        if not p.exists():
            continue
        typ, _ = mimetypes.guess_type(p.name)
        maj, mineur = (typ or "application/octet-stream").split("/", 1)
        msg.add_attachment(p.read_bytes(), maintype=maj, subtype=mineur, filename=p.name)
    port = int(reglages.get("smtp_port") or 587)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(reglages["smtp_server"], port, context=ctx, timeout=30) as s:
            s.login(reglages["smtp_email"], reglages["smtp_password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(reglages["smtp_server"], port, timeout=30) as s:
            s.starttls(context=ctx)
            s.login(reglages["smtp_email"], reglages["smtp_password"])
            s.send_message(msg)


def lettre_docx(texte: str, chemin: str) -> None:
    import docx
    from docx.shared import Pt
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    for para in texte.split("\n"):
        d.add_paragraph(para)
    d.save(chemin)
