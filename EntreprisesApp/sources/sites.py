"""
Contrôle d'un site web : répond-il, et parle-t-il bien de cette organisation ?

Une adresse inscrite dans un registre peut être morte ou rachetée. On lit seulement la page d'accueil, une fois, et
seulement si robots.txt l'autorise.
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

from ..correspondance import normaliser_nom
from .http import ENTETES, _CertificatsDuSysteme

DELAIS = (5, 8)                                          # connexion, lecture (secondes)
OCTETS_LUS = 300_000
SIMULTANES = 32                                          # chaque adresse est un serveur différent
_A_VENDRE = re.compile(r"domain (?:name )?(?:is |may be )?for sale|buy this domain|hugedomains|sedoparking|domain parking|"
                       r"domaine (?:est )?à vendre", re.I)


def _texte(session, adresse):
    with session.get(adresse, headers=ENTETES, timeout=DELAIS, stream=True) as r:
        contenu = r.raw.read(OCTETS_LUS, decode_content=True).decode("utf-8", "replace")
        return r.status_code, r.url, contenu


def _colle(texte):
    return normaliser_nom(texte).replace(" ", "")


@lru_cache(maxsize=None)
def probleme(adresse, nom):
    """« » si la page d'accueil répond et contient le nom ; sinon la raison, en clair."""
    session = requests.Session()
    session.mount("https://", _CertificatsDuSysteme())
    parties = urlsplit(adresse)
    try:
        code, _, regles = _texte(session, f"{parties.scheme}://{parties.netloc}/robots.txt")
        if code == 200 and "<html" not in regles[:500].lower():
            robots = RobotFileParser()
            robots.parse(regles.splitlines())
            if not robots.can_fetch(ENTETES["User-Agent"], adresse):
                return "site non contrôlé : robots.txt l'interdit"
        code, finale, page = _texte(session, adresse)
    except (requests.RequestException, OSError, ValueError) as e:
        return f"site web sans réponse ({type(e).__name__})"
    except Exception as e:                               # urllib3 : flux coupé pendant la lecture directe
        if type(e).__module__.startswith("urllib3"):
            return f"site web sans réponse ({type(e).__name__})"
        raise
    if code >= 400:
        return f"site web en erreur (code {code})"
    if _A_VENDRE.search(page):
        return "nom de domaine à vendre"
    # Le nom doit apparaître ailleurs que dans l'adresse : une page d'attente répète souvent le nom de domaine
    page = html.unescape(page)
    for hote in {parties.hostname, urlsplit(finale).hostname}:
        page = re.sub(re.escape((hote or "").removeprefix("www.")), " ", page, flags=re.I)
    return "" if _colle(nom) and _colle(nom) in _colle(page) else "le site ne mentionne pas ce nom"


def problemes(couples):
    """[(adresse, nom)] -> liste des problèmes, dans le même ordre."""
    with ThreadPoolExecutor(SIMULTANES) as executeur:
        return list(executeur.map(lambda c: probleme(*c), couples))
