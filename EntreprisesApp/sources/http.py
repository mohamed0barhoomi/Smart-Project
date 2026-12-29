"""Appels HTTP aux sources : délais, nouvelles tentatives, respect des limites de débit.

Les messages d'erreur ne contiennent jamais l'adresse complète : elle peut contenir une clé d'API."""
import logging
import ssl
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter

logger = logging.getLogger(__name__)

# Nom générique : aucune donnée personnelle n'est envoyée aux sources
ENTETES = {"User-Agent": "SmartProjects/1.0"}
TENTATIVES = 4
ATTENTE_MAX = 60                       # au-delà, on s'arrête : l'import se reprend plus tard avec --reprendre
TAILLE_MAX = 30 * 1024 * 1024


class _CertificatsDuSysteme(HTTPAdapter):
    """Accepte aussi les autorités reconnues par le système : celle de data.gov.tn manque dans la liste de Python.
    Le certificat est toujours vérifié."""

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, ssl_context=ssl.create_default_context(), **kwargs)


_session = requests.Session()
_session.mount("https://", _CertificatsDuSysteme())


class SourceIndisponible(Exception):
    """Panne passagère (réseau, quota, serveur) : réessayer plus tard."""


class SourceRefusee(Exception):
    """Refus définitif (clé absente ou invalide, requête incorrecte) : réessayer ne sert à rien."""


def _attente(reponse, essai):
    valeur = reponse.headers.get("Retry-After", "") if reponse is not None else ""
    if valeur.isdigit():
        return int(valeur)
    if valeur:
        try:
            return max(0, parsedate_to_datetime(valeur).timestamp() - time.time())
        except (TypeError, ValueError):
            pass
    return 2 ** essai                  # 1, 2, 4 secondes


def _lire(url, params, entetes, delai, lire):
    hote = urlsplit(url).hostname
    for essai in range(TENTATIVES):
        reponse = None
        try:
            reponse = _session.get(url, params=params, headers={**ENTETES, **(entetes or {})}, timeout=delai)
            if reponse.status_code not in (429, 500, 502, 503, 504):
                if reponse.status_code >= 400:
                    raise SourceRefusee(f"{hote} a refusé la demande (code {reponse.status_code}).")
                if len(reponse.content) > TAILLE_MAX:
                    raise SourceRefusee(f"{hote} a renvoyé un fichier trop volumineux.")
                return lire(reponse)
            probleme = f"code {reponse.status_code}"
        except requests.RequestException as e:
            probleme = type(e).__name__
        except ValueError:                               # JSON coupé : Wikidata le fait quand une requête est trop longue
            probleme = "réponse illisible"
        attente = _attente(reponse, essai)
        logger.warning("%s : %s (essai %s/%s)", hote, probleme, essai + 1, TENTATIVES)
        if essai == TENTATIVES - 1 or attente > ATTENTE_MAX:
            break
        time.sleep(attente)
    raise SourceIndisponible(f"{hote} ne répond pas correctement ({probleme}).")


def lire_json(url, params=None, entetes=None, delai=30):
    return _lire(url, params, entetes, delai, lambda r: r.json())


def lire_octets(url, params=None, entetes=None, delai=60):
    return _lire(url, params, entetes, delai, lambda r: r.content)
