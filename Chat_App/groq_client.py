"""
Client Groq très simple, avec fallback entre plusieurs modèles.

Groq propose une API compatible avec celle d'OpenAI : on envoie une requête
HTTP POST avec la liste des messages, et on reçoit la réponse du modèle en JSON.
On utilise la bibliothèque « requests » pour faire cette requête HTTP.

Fallback : settings.GROQ_MODELS contient plusieurs modèles. On essaie le premier ;
s'il échoue (erreur réseau, quota dépassé, modèle retiré, réponse illisible...),
on passe automatiquement au suivant.
"""

import json
import logging
import re
import threading
import time

import requests
from django.conf import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

logger = logging.getLogger(__name__)


class ErreurLLM(Exception):
    """Erreur levée quand AUCUN modèle n'a pu répondre."""


def extraire_json(texte):
    """Récupère l'objet JSON contenu dans la réponse du modèle.
    Certains modèles ajoutent du texte ou des ``` autour : on garde
    uniquement ce qui se trouve entre la première { et la dernière }."""
    debut = texte.find("{")
    fin = texte.rfind("}")
    if debut == -1 or fin == -1:
        raise ValueError("Pas de JSON dans la réponse")
    return json.loads(texte[debut : fin + 1])


_local = threading.local()


def definir_signal_attente(fonction):
    """Enregistre (pour le thread courant) une fonction appelée chaque seconde pendant l'attente du quota,
    avec le nombre de secondes restantes : elle sert à afficher un compte à rebours dans la barre de progression.
    Passer None pour la retirer."""
    _local.signal = fonction


def _attendre(secondes):
    """Attend `secondes` ; si un signal est enregistré, avance seconde par seconde et le prévient à chaque pas."""
    signal = getattr(_local, "signal", None)
    if not signal:
        time.sleep(secondes)
        return
    restant = int(secondes)
    while restant > 0:
        signal(restant)
        time.sleep(1)
        restant -= 1


DELAI_MAX_QUOTA = 60       # on n'attend jamais plus d'une minute la réinitialisation du quota


def _delai_attente(reponse):
    """Secondes avant que le quota se réinitialise (en-tête retry-after, sinon x-ratelimit-reset-tokens)."""
    try:
        return float(reponse.headers.get("retry-after", ""))
    except ValueError:
        pass
    texte = reponse.headers.get("x-ratelimit-reset-tokens", "")      # ex. « 1m4.5s » ou « 42.3s »
    secondes = 0.0
    for nombre, unite in re.findall(r"([\d.]+)(ms|m|s)", texte):
        secondes += float(nombre) * {"m": 60, "s": 1, "ms": 0.001}[unite]
    return secondes or 20.0


def _message_erreur(e):
    """Message court et compréhensible pour l'utilisateur."""
    if isinstance(e, requests.Timeout):
        return f"délai dépassé ({settings.GROQ_TIMEOUT} s)"
    if isinstance(e, requests.HTTPError) and e.response is not None:
        if e.response.status_code == 429:
            return "limite de requêtes atteinte (réessayez dans un instant)"
        if e.response.status_code in (401, 403):
            return "clé API refusée"
        if e.response.status_code == 400:      # souvent : le modèle n'a pas produit un JSON valide (json_validate_failed)
            return f"requête refusée (400) : {e.response.text[:200]}"
    return str(e)


def appeler_llm(messages, format_json=False):
    """Envoie la conversation au LLM et renvoie (reponse, nom_du_modele).

    - messages : liste de dictionnaires {"role": "system"|"user"|"assistant", "content": "..."}
    - format_json : si True, on demande un JSON et on renvoie directement un dict Python.
    """
    if not settings.GROQ_API_KEY:
        raise ErreurLLM("Clé GROQ_API_KEY manquante : ajoutez-la dans le fichier .env")

    erreurs = []
    # Deux tours maximum : si aucun modèle n'a répondu et qu'au moins un a refusé pour limite de débit (quota gratuit : quelques milliers
    # de tokens par minute et par modèle), on attend la réinitialisation du quota puis on réessaie une fois.
    for tour in range(2):
        attentes = []                      # délais de réinitialisation annoncés par les réponses 429
        for modele in settings.GROQ_MODELS:
            donnees = {
                "model": modele,
                "messages": messages,
                "temperature": 0.3,       # faible = réponses plus stables
            }
            if modele.startswith("openai/gpt-oss"):
                # Modèles « raisonneurs » : un effort faible réduit fortement les tokens consommés (quota par minute)
                donnees["reasoning_effort"] = settings.GROQ_REASONING_EFFORT
            if format_json:
                # Mode JSON de l'API : le modèle est obligé de répondre en JSON valide
                donnees["response_format"] = {"type": "json_object"}

            try:
                reponse = requests.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                    json=donnees,
                    timeout=settings.GROQ_TIMEOUT,
                )
                if reponse.status_code == 429:
                    attentes.append(_delai_attente(reponse))
                reponse.raise_for_status()   # lève une erreur si le code HTTP n'est pas 2xx
                texte = reponse.json()["choices"][0]["message"]["content"]

                if format_json:
                    return extraire_json(texte), modele   # ValueError si JSON invalide -> modèle suivant
                return texte.strip(), modele

            except (requests.RequestException, KeyError, ValueError) as e:
                # On note l'erreur et on passe au modèle suivant (c'est ça, le fallback)
                erreurs.append(f"{modele} : {_message_erreur(e)}")
                logger.warning("[Groq] échec avec %s -> %s", modele, e)
                continue

        if tour == 0 and attentes:
            _attendre(min(min(attentes) + 1, DELAI_MAX_QUOTA))
            erreurs.append("(attente du quota puis nouvel essai)")
            continue
        break

    raise ErreurLLM("Aucun modèle n'a répondu. " + " | ".join(erreurs))
