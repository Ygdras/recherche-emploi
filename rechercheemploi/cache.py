"""Petit cache sur disque (SQLite) : évite de redemander aux sites ce qui a déjà été lu."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import date

from . import config


def _ouvrir() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(config.DATA_DIR / "cache.sqlite"), timeout=15)  # une connexion par appel : sûr entre threads
    db.execute("CREATE TABLE IF NOT EXISTS cache (cle TEXT PRIMARY KEY, le REAL, contenu TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS compteurs (nom TEXT, jour TEXT, n INTEGER, PRIMARY KEY (nom, jour))")
    return db


def lire(cle: str, age_max_s: float):
    with closing(_ouvrir()) as db:
        r = db.execute("SELECT contenu FROM cache WHERE cle=? AND le>?", (cle, time.time() - age_max_s)).fetchone()
    return json.loads(r[0]) if r else None


def ecrire(cle: str, contenu) -> None:
    with closing(_ouvrir()) as db, db:
        db.execute("DELETE FROM cache WHERE le<?", (time.time() - 60 * 86400,))
        db.execute("REPLACE INTO cache VALUES (?,?,?)", (cle, time.time(), json.dumps(contenu, ensure_ascii=False)))


def compter(nom: str, limite: int) -> bool:
    """Note un appel du jour. Faux (et rien n'est noté) si la limite est atteinte."""
    jour = date.today().isoformat()
    with closing(_ouvrir()) as db, db:
        db.execute("DELETE FROM compteurs WHERE jour<>?", (jour,))
        db.execute("INSERT OR IGNORE INTO compteurs VALUES (?,?,0)", (nom, jour))
        return db.execute("UPDATE compteurs SET n=n+1 WHERE nom=? AND jour=? AND n<?", (nom, jour, limite)).rowcount == 1
