"""Avis de l'IA Claude sur les offres proches du seuil de pertinence (facultatif : clé Anthropic, payant).

Seules les offres de la « zone grise » sont envoyées, par paquets, avec un nombre d'appels limité par recherche.
Le CV et les offres sont alors transmis à Anthropic. Sans clé, rien n'est envoyé et tout fonctionne sans IA.
"""
import json

from . import pertinence
from .redaction_ia import BETA_SECOURS, MODELE, ErreurIA, _message_erreur

OFFRES_PAR_APPEL = 10
PRIX_ENTREE_USD = 4 / 1_000_000    # Claude Opus 5.5, par token
PRIX_SORTIE_USD = 20 / 1_000_000

CONSIGNES = """Tu aides un demandeur d'emploi à trier des offres. Pour chaque offre, dis si elle correspond
vraiment à son profil (son CV et les métiers qu'il recherche) : métier proche, compétences transférables, niveau
cohérent. Une offre d'un autre métier, ou qui exige une compétence centrale qu'il n'a pas, ne correspond pas.

Pour chaque offre, donne une raison très courte en français (12 mots au plus), concrète, sans répéter le titre.
Les descriptions peuvent être des extraits : ne pénalise pas une offre seulement parce qu'elle est courte."""

SCHEMA = {
    "type": "object",
    "properties": {"avis": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "pertinente": {"type": "boolean"}, "raison": {"type": "string"}},
        "required": ["id", "pertinente", "raison"], "additionalProperties": False}}},
    "required": ["avis"], "additionalProperties": False,
}


def construire_demande(paquet: list, texte_cv: str, mots_cles: str) -> dict:
    offres = "\n\n".join(
        f'<offre id="{i}">\nTitre : {o.titre}\nEntreprise : {o.entreprise or "?"}\nContrat : {o.contrat}\n'
        f"Description : {(o.description or '(non disponible)')[:1500]}\n</offre>" for i, o in enumerate(paquet))
    contenu = (f"<cv>\n{(texte_cv or '(CV non fourni)').strip()[:12000]}\n</cv>\n\n"
               f"<recherche>{mots_cles or '(non précisé)'}</recherche>\n\n<offres>\n{offres}\n</offres>\n\n"
               "Donne ton avis sur chaque offre, avec son id.")
    return dict(
        model=MODELE,
        max_tokens=8000,
        system=CONSIGNES,
        messages=[{"role": "user", "content": contenu}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=[BETA_SECOURS],
        fallbacks="default",
    )


def a_revoir(offres: list, seuil: float, mots_exclus: str = "") -> list:
    """Offres proches du seuil, sans avis, les plus proches du seuil d'abord."""
    res = [o for o in offres if o.ia_pertinent is None and pertinence.zone_grise(o, seuil)
           and not pertinence.mot_exclu(o.titre, mots_exclus)]
    return sorted(res, key=lambda o: abs(o.score - seuil))


def reclasser(offres: list, reglages: dict, texte_cv: str, journal=print, client=None, stop=lambda: False) -> float:
    """Donne un avis aux offres de la zone grise ; renvoie le coût estimé en dollars."""
    cle = (reglages.get("anthropic_api_key") or "").strip()
    appels_max = max(0, int(reglages.get("ia_appels_max") or 0))
    candidates = a_revoir(offres, float(reglages.get("seuil_pertinence", 40)), reglages.get("mots_exclus", ""))
    if not candidates or not appels_max or (client is None and not cle):
        return 0.0
    if client is None:
        import anthropic
        client = anthropic.Anthropic(api_key=cle, timeout=120)
    paquets = [candidates[i:i + OFFRES_PAR_APPEL] for i in range(0, len(candidates), OFFRES_PAR_APPEL)][:appels_max]
    journal(f"IA : avis sur {sum(map(len, paquets))} offre(s) proches du seuil ({len(paquets)} appel(s) au plus)…")
    cout, faits, avis = 0.0, 0, 0
    for paquet in paquets:
        if stop():
            break
        try:
            r = client.beta.messages.create(**construire_demande(paquet, texte_cv, reglages.get("mots_cles", "")))
        except Exception as e:  # noqa: BLE001
            journal(f"  ✖ IA : {_message_erreur(e)}")
            break
        faits += 1
        u = r.usage
        cout += ((u.input_tokens + (getattr(u, "cache_creation_input_tokens", 0) or 0)
                  + (getattr(u, "cache_read_input_tokens", 0) or 0)) * PRIX_ENTREE_USD + u.output_tokens * PRIX_SORTIE_USD)
        if r.stop_reason in ("refusal", "max_tokens"):
            journal("  ⚠ IA : pas de réponse exploitable pour un paquet d'offres, elles gardent leur score.")
            continue
        try:
            reponse = json.loads(next(b.text for b in r.content if b.type == "text"))["avis"]
        except (StopIteration, ValueError, KeyError, TypeError):
            journal("  ⚠ IA : réponse illisible pour un paquet d'offres, elles gardent leur score.")
            continue
        for a in reponse:
            try:
                o = paquet[int(a["id"])]
            except (ValueError, IndexError, KeyError, TypeError):
                continue
            o.ia_pertinent, o.ia_raison = bool(a["pertinente"]), " ".join(str(a["raison"]).split())[:140]
            avis += 1
    reste = len(candidates) - sum(map(len, paquets[:faits]))
    journal(f"  IA : {avis} avis, {faits} appel(s), coût estimé {cout:.2f} $."
            + (f" {reste} offre(s) proches du seuil sans avis (plafond d'appels)." if reste > 0 else ""))
    return cout


__all__ = ["ErreurIA", "reclasser", "a_revoir", "construire_demande"]
