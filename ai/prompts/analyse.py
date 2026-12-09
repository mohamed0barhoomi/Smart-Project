"""Étape 1 : analyse du prompt -> JSON structuré (schéma ai.schemas.Analyse)."""
from .exemples import CABINET, EXEMPLE_VAGUE, compact
from .systeme import ROLE

CONSIGNE = """ÉTAPE 1 : ANALYSE DU PROMPT
Extrais du texte : le domaine, les acteurs, les entités métier, les actions (qui fait quoi sur quelle entité) et les contraintes.

Format JSON attendu :
{
  "domaine": "...", "resume": "1 phrase",
  "acteurs": [{"nom": "Acteur", "description": "..."}],
  "entites": [{"nom": "Entite", "description": "...", "attributs": ["..."]}],
  "actions": [{"acteur": "Acteur", "action": "verbe à l'infinitif + complément", "entite": "Entite"}],
  "contraintes": ["contraintes explicites : sécurité, volumétrie, légal, plateformes..."],
  "suffisant": true,
  "questions_clarification": []
}

SI LA DESCRIPTION EST TROP VAGUE (impossible d'identifier au moins un acteur, deux entités et une action sans les inventer) :
mets "suffisant": false, laisse acteurs/entites/actions vides et pose 2 à 4 questions précises dans "questions_clarification".
Ne devine pas. Si la description est exploitable, "suffisant" vaut true et "questions_clarification" est vide."""


def construire_messages(texte_projet):
    """Messages (system + exemples few-shot + demande) pour l'analyse."""
    messages = [{"role": "system", "content": ROLE + "\n\n" + CONSIGNE}]
    for ex in (CABINET, EXEMPLE_VAGUE):     # un exemple complet + un exemple vague : économise des tokens
        messages.append({"role": "user", "content": ex["entree"]})
        messages.append({"role": "assistant", "content": compact(ex["analyse"])})
    messages.append({"role": "user", "content": texte_projet})
    return messages
