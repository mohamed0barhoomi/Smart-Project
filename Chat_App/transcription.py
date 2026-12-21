"""
Dictée vocale du chat (speech to text).

Le navigateur affiche le texte en direct pendant que l'utilisateur parle (Web Speech API, voir static/js/dictee.js),
puis envoie l'enregistrement ici : Whisper (via l'API Groq, compatible OpenAI) renvoie une transcription
plus précise et ponctuée, qui remplace le texte provisoire.

Optimisations :
- modèles essayés dans l'ordre (settings.GROQ_STT_MODELS) : whisper-large-v3-turbo (rapide) puis whisper-large-v3 ;
- langue fixée (settings.STT_LANGUE, « fr » par défaut) : moins d'erreurs et réponse plus rapide qu'une détection automatique ;
- « prompt » Whisper : nom et description du projet + vocabulaire UML/Scrum, pour bien orthographier les termes métier ;
- température 0 ; filtre des phrases « fantômes » que Whisper invente parfois sur du silence.
"""
import logging
import re

import requests
from django.conf import settings

from .groq_client import ErreurLLM, _message_erreur

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
logger = logging.getLogger(__name__)

VOCABULAIRE = ("SmartProjects, besoins fonctionnels, besoins non fonctionnels, cas d'utilisation, diagramme de classes, "
               "acteur, UML, Scrum, sprint, backlog, administrateur.")

# Phrases que Whisper produit parfois sur du silence ou du bruit (sous-titres appris pendant son entraînement)
PHRASES_FANTOMES = [
    r"sous-titr\w* (réalisés? )?(par|pour) .*",
    r"sous-titrage .*",
    r"merci d'avoir regardé.*",
    r"abonnez-vous.*",
    r"thanks? (you )?for watching.*",
    r"amara\.org.*",
]


def nettoyer_transcription(texte):
    """Supprime les phrases fantômes et les espaces superflus."""
    texte = (texte or "").strip()
    for motif in PHRASES_FANTOMES:
        texte = re.sub(motif, "", texte, flags=re.IGNORECASE).strip()
    return re.sub(r"\s+", " ", texte).strip()


def contexte_whisper(projet):
    """Texte d'amorce envoyé à Whisper (limité : Whisper ne lit que ~224 tokens)."""
    description = (projet.description or "")[:240]
    return f"Projet « {projet.nom} ». {description} {VOCABULAIRE}".strip()[:600]


def transcrire_audio(fichier, nom_fichier, type_mime, contexte=""):
    """Envoie l'audio à Whisper et renvoie (texte, modele). Lève ErreurLLM si aucun modèle n'a répondu."""
    if not settings.GROQ_API_KEY:
        raise ErreurLLM("Clé GROQ_API_KEY manquante : ajoutez-la dans le fichier .env")

    erreurs = []
    for modele in settings.GROQ_STT_MODELS:
        donnees = {"model": modele, "response_format": "json", "temperature": "0"}
        if settings.STT_LANGUE:
            donnees["language"] = settings.STT_LANGUE
        if contexte:
            donnees["prompt"] = contexte
        try:
            fichier.seek(0)
            reponse = requests.post(
                GROQ_STT_URL,
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                data=donnees,
                files={"file": (nom_fichier, fichier, type_mime or "audio/webm")},
                timeout=settings.GROQ_TIMEOUT,
            )
            reponse.raise_for_status()
            return nettoyer_transcription(reponse.json().get("text", "")), modele
        except (requests.RequestException, KeyError, ValueError) as e:
            erreurs.append(f"{modele} : {_message_erreur(e)}")
            logger.warning("[Groq STT] échec avec %s -> %s", modele, e)
    raise ErreurLLM("Transcription impossible. " + " | ".join(erreurs))
