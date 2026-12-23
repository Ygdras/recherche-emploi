"""Base locale (SQLite) des offres et du suivi des candidatures."""
import json
import sqlite3
from datetime import date

from . import config
from .models import Offre

STATUTS = ["", "À postuler", "Envoyée", "Relancée", "Entretien", "Refus", "Acceptée"]
_CHAMPS = list(Offre.__dataclass_fields__.keys())


class Stockage:
    def __init__(self, chemin=None):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(chemin or config.DB_FILE), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS offres (
            cle TEXT PRIMARY KEY, data TEXT NOT NULL,
            ajoutee_le TEXT, en_ligne TEXT DEFAULT '', verifiee_le TEXT DEFAULT '',
            statut TEXT DEFAULT '', candidature_le TEXT DEFAULT '', relance_le TEXT DEFAULT '',
            notes TEXT DEFAULT '', masquee INTEGER DEFAULT 0, favori INTEGER DEFAULT 0)""")
        if "favori" not in {r["name"] for r in self.db.execute("PRAGMA table_info(offres)")}:  # base d'avant la 1.7
            self.db.execute("ALTER TABLE offres ADD COLUMN favori INTEGER DEFAULT 0")
        self.db.commit()

    def enregistrer(self, offres: list[Offre]) -> int:
        """Ajoute ou met à jour les offres ; garde le suivi existant. Renvoie le nombre de nouvelles."""
        nouvelles = 0
        aujourdhui = date.today().isoformat()
        for o in offres:
            data = json.dumps(o.to_dict(), ensure_ascii=False)
            cur = self.db.execute("UPDATE offres SET data=? WHERE cle=?", (data, o.cle))
            if cur.rowcount == 0:
                self.db.execute("INSERT INTO offres(cle, data, ajoutee_le, en_ligne) VALUES (?,?,?,?)",
                                (o.cle, data, aujourdhui, "Oui"))
                nouvelles += 1
        self.db.commit()
        return nouvelles

    def cles(self) -> set[str]:
        """Toutes les offres déjà connues, masquées comprises."""
        return {r[0] for r in self.db.execute("SELECT cle FROM offres")}

    def lister(self, avec_masquees=False) -> list[dict]:
        q = "SELECT * FROM offres" + ("" if avec_masquees else " WHERE masquee=0")
        lignes = []
        for r in self.db.execute(q):
            d = dict(r)
            d["offre"] = Offre(**{k: v for k, v in json.loads(d.pop("data")).items() if k in _CHAMPS})
            lignes.append(d)
        return lignes

    def avis_ia(self) -> dict:
        """Avis déjà donnés par l'IA : {clé: (pertinente, raison)}."""
        return {d["cle"]: (d["offre"].ia_pertinent, d["offre"].ia_raison)
                for d in self.lister(avec_masquees=True) if d["offre"].ia_pertinent is not None}

    def get(self, cle: str) -> dict | None:
        for d in self.lister(avec_masquees=True):
            if d["cle"] == cle:
                return d
        return None

    def maj(self, cle: str, **champs):
        if not champs:
            return
        cols = ", ".join(f"{k}=?" for k in champs)
        self.db.execute(f"UPDATE offres SET {cols} WHERE cle=?", (*champs.values(), cle))
        self.db.commit()

    def maj_offre(self, o: Offre):
        self.db.execute("UPDATE offres SET data=? WHERE cle=?", (json.dumps(o.to_dict(), ensure_ascii=False), o.cle))
        self.db.commit()

    def supprimer(self, cle: str):
        self.db.execute("DELETE FROM offres WHERE cle=?", (cle,))
        self.db.commit()
