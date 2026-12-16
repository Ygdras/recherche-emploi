"""Offres LinkedIn sans robot : on lit les alertes emploi reçues par mail (.eml) ou des liens collés.

LinkedIn interdit l'extraction automatisée et bannit les comptes qui la pratiquent.
Ce module ne se connecte donc jamais à votre compte : il lit seulement ce que vous lui donnez.
"""
import email
import html
import re
from email import policy
from html.parser import HTMLParser

from ..models import Offre

_ID = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?\s\"']*-)?(\d{6,})", re.I)


class _Liens(HTMLParser):
    def __init__(self):
        super().__init__()
        self.liens: list[tuple[str, str]] = []
        self._href = None
        self._texte = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href", "")
            self._texte = []

    def handle_data(self, data):
        if self._href is not None:
            self._texte.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.liens.append((self._href, " ".join(" ".join(self._texte).split())))
            self._href = None


def depuis_texte(texte: str) -> list[Offre]:
    """Liens collés (un par ligne) ou contenu HTML/texte d'une alerte."""
    trouves: dict[str, Offre] = {}
    if "<a " in texte.lower():
        p = _Liens()
        p.feed(texte)
        for href, libelle in p.liens:
            m = _ID.search(html.unescape(href))
            if m:
                jid = m.group(1)
                o = trouves.get(jid)
                if o is None or (libelle and len(libelle) > len(o.titre) and not o.titre.startswith("Offre")):
                    trouves[jid] = _offre(jid, libelle)
                elif o.titre.startswith("Offre LinkedIn") and libelle:
                    trouves[jid] = _offre(jid, libelle)
    for m in _ID.finditer(texte):
        trouves.setdefault(m.group(1), _offre(m.group(1), ""))
    return list(trouves.values())


def depuis_eml(chemin: str) -> list[Offre]:
    with open(chemin, "rb") as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    morceaux = []
    for part in msg.walk():
        if part.get_content_type() in ("text/html", "text/plain"):
            try:
                morceaux.append(part.get_content())
            except Exception:
                pass
    return depuis_texte("\n".join(morceaux))


def _offre(jid: str, libelle: str) -> Offre:
    libelle = (libelle or "").strip()
    if len(libelle) < 3 or libelle.lower() in ("voir l'offre", "view job", "postuler", "apply"):
        libelle = ""
    return Offre(source="LinkedIn", source_id=jid, titre=libelle or f"Offre LinkedIn {jid}",
                 url=f"https://www.linkedin.com/jobs/view/{jid}/")
