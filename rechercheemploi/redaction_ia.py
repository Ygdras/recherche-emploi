"""Lettre de motivation rédigée par l'IA Claude (facultatif : il faut une clé API Anthropic, payante à l'usage).

Le texte de l'offre, le CV et le profil sont envoyés à Anthropic. La lettre revient dans la fenêtre de
candidature, modifiable, et n'est jamais envoyée sans la confirmation habituelle.
"""
from .models import Offre

MODELE = "claude-opus-5-5"
BETA_SECOURS = "server-side-fallback-2026-07-01"  # si le modèle refuse, l'API repasse sur un autre modèle

CONSIGNES = """Tu rédiges des lettres de motivation en français pour un candidat qui postule à une offre d'emploi.

Règles :
- N'utilise que des faits présents dans le CV ou le profil : n'invente ni diplôme, ni expérience, ni chiffre.
- Relie concrètement les expériences du CV aux missions de l'offre ; cite l'entreprise et le poste.
- Ton professionnel, simple et chaleureux, sans formules creuses ni superlatifs.
- 200 à 300 mots, en 3 ou 4 paragraphes. Commence par « Madame, Monsieur, » et termine par une formule de
  politesse puis le nom et le téléphone du candidat.
- Réponds uniquement avec le texte de la lettre, sans titre, sans commentaire et sans mise en forme Markdown.
- S'il manque une information (nom, téléphone), ne mets pas de crochets : omets-la."""


class ErreurIA(Exception):
    """Erreur affichable telle quelle à l'utilisateur."""


def construire_demande(o: Offre, reglages: dict, texte_cv: str) -> dict:
    offre = "\n".join(f"{k} : {v}" for k, v in [
        ("Poste", o.titre), ("Entreprise", o.entreprise), ("Lieu", o.lieu),
        ("Contrat", f"{o.contrat} {o.contrat_detail}".strip()), ("Salaire", o.salaire_texte),
    ] if v)
    profil = "\n".join(f"{k} : {v}" for k, v in [
        ("Nom", reglages.get("nom")), ("Téléphone", reglages.get("telephone")),
        ("Compétences mises en avant", reglages.get("competences")),
    ] if v)
    contenu = (f"<offre>\n{offre}\n\nDescription :\n{o.description or '(non disponible : appuie-toi sur le titre)'}\n</offre>\n\n"
               f"<cv>\n{texte_cv.strip() or '(CV non fourni)'}\n</cv>\n\n"
               f"<profil>\n{profil or '(non renseigné)'}\n</profil>\n\n"
               "Rédige la lettre de motivation pour cette offre.")
    return dict(
        model=MODELE,
        max_tokens=16000,
        system=CONSIGNES,
        messages=[{"role": "user", "content": contenu}],
        output_config={"effort": "medium"},
        betas=[BETA_SECOURS],
        fallbacks="default",
    )


def rediger(o: Offre, reglages: dict, texte_cv: str, client=None) -> str:
    cle = (reglages.get("anthropic_api_key") or "").strip()
    if client is None:
        if not cle:
            raise ErreurIA("Ajoutez votre clé Anthropic dans Paramètres > Lettre rédigée par l'IA.")
        import anthropic
        client = anthropic.Anthropic(api_key=cle, timeout=120)
    try:
        reponse = client.beta.messages.create(**construire_demande(o, reglages, texte_cv))
    except Exception as e:  # noqa: BLE001
        raise ErreurIA(_message_erreur(e)) from e
    if reponse.stop_reason == "refusal":
        raise ErreurIA("L'IA n'a pas pu rédiger cette lettre. Utilisez le modèle habituel.")
    texte = "".join(b.text for b in reponse.content if b.type == "text").strip()
    if not texte:
        raise ErreurIA("L'IA n'a renvoyé aucun texte. Réessayez dans un instant.")
    return texte


def _message_erreur(e: Exception) -> str:
    try:
        import anthropic
    except ImportError:
        return "Module « anthropic » manquant : relancez installer.bat."
    if isinstance(e, anthropic.AuthenticationError):
        return "Clé Anthropic refusée : vérifiez-la dans Paramètres."
    if isinstance(e, anthropic.PermissionDeniedError):
        return "Cette clé Anthropic n'a pas l'autorisation d'utiliser l'IA."
    if isinstance(e, anthropic.RateLimitError):
        return "Trop de demandes d'un coup ou limite de dépenses atteinte. Réessayez plus tard."
    if isinstance(e, anthropic.APITimeoutError):
        return "L'IA met trop de temps à répondre. Réessayez dans un instant."
    if isinstance(e, anthropic.APIConnectionError):
        return "Impossible de joindre l'IA : vérifiez votre connexion Internet."
    if isinstance(e, anthropic.BadRequestError):
        texte = str(getattr(e, "message", e))
        if "credit" in texte.lower() or "billing" in texte.lower():
            return "Crédit Anthropic épuisé : ajoutez du crédit sur console.anthropic.com (Billing)."
        return f"Demande refusée par l'IA : {texte}"
    if isinstance(e, anthropic.APIStatusError):
        if e.status_code >= 500:
            return "Le service d'IA est momentanément indisponible. Réessayez plus tard."
        return f"Erreur du service d'IA ({e.status_code})."
    return f"Erreur inattendue de l'IA : {e}"
