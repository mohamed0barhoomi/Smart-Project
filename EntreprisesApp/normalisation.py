"""
Mise en forme commune des données, quelle que soit la source.

Règle générale : une valeur illisible devient VIDE (avec un avertissement), elle n'est jamais devinée ni corrigée.
"""
import re
from urllib.parse import urlsplit, urlunsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .correspondance import normaliser_nom
from .pays import PAYS

# ---------------------------------------------------------------- Noms
FORMES_JURIDIQUES = {
    "sarl", "suarl", "eurl", "sa", "sas", "sasu", "sca", "snc", "scop", "spa", "srl", "gmbh", "ag", "kg", "ltd", "limited",
    "llc", "llp", "inc", "incorporated", "corp", "corporation", "plc", "bv", "nv", "ab", "oy", "pty",
}
_EQUIVALENTES = {"limited": "ltd", "incorporated": "inc", "corporation": "corp"}


def analyser_nom(nom):
    """(clé, formes juridiques) : « STE Telnet S.A. » -> ("telnet", {"sa"}).

    La clé sert à rapprocher deux écritures du même nom. Les formes sont rendues à part, car « X SA » et « X SARL »
    peuvent être deux sociétés différentes."""
    texte = re.sub(r"\b(?:\w\.){2,}", lambda m: m.group().replace(".", "") + " ", str(nom or ""))      # S.A.R.L. -> SARL
    mots, formes = normaliser_nom(texte.replace("&", " et ")).split(), set()
    mots = ["et" if m == "and" else m for m in mots]
    if len(mots) > 1 and mots[0] == "ste":                         # abréviation tunisienne de « société »
        mots = mots[1:]
    elif len(mots) > 2 and mots[0] == "societe":                   # mais « Société Générale » reste entier
        mots = mots[1:]
    while len(mots) > 1 and mots[-1] in FORMES_JURIDIQUES:
        formes.add(mots.pop())
    while len(mots) > 1 and mots[0] in FORMES_JURIDIQUES:
        formes.add(mots.pop(0))
    return " ".join(mots), {_EQUIVALENTES.get(f, f) for f in formes}


def cle_nom(nom):
    return analyser_nom(nom)[0]


def espaces(texte):
    return " ".join(str(texte or "").split())


def ville(texte):
    """« TUNIS » -> « Tunis » ; une écriture déjà mixte n'est pas touchée."""
    texte = espaces(texte)
    return texte.title() if texte.isupper() and len(texte) > 3 else texte


# ---------------------------------------------------------------- Pays
_PAYS_PAR_NOM = {normaliser_nom(nom): code for code, nom in PAYS.items()}
_PAYS_PAR_NOM.update({
    "uk": "GB", "united kingdom": "GB", "england": "GB", "usa": "US", "united states": "US", "united states of america": "US",
    "tunisia": "TN", "تونس": "TN", "germany": "DE", "morocco": "MA", "algeria": "DZ", "egypt": "EG", "spain": "ES", "italy": "IT",
    "netherlands": "NL", "the netherlands": "NL", "belgium": "BE", "switzerland": "CH", "united arab emirates": "AE",
    "saudi arabia": "SA", "india": "IN", "china": "CN", "japan": "JP", "ireland": "IE", "sweden": "SE",
})


def code_pays(texte):
    """Code ISO à deux lettres depuis un code ou un nom ; « » si le pays n'est pas reconnu."""
    texte = espaces(texte)
    return texte.upper() if texte.upper() in PAYS else _PAYS_PAR_NOM.get(normaliser_nom(texte), "")


# ---------------------------------------------------------------- Adresses web
_valider_url = URLValidator(schemes=["http", "https"])
# Une page sur ces sites n'identifie pas l'organisation : deux sociétés différentes y ont le même domaine
DOMAINES_PARTAGES = {
    "facebook.com", "linkedin.com", "instagram.com", "twitter.com", "x.com", "youtube.com", "github.com", "github.io",
    "google.com", "wikipedia.org", "wordpress.com", "blogspot.com", "wixsite.com", "linktr.ee",
}


def url(texte):
    """Adresse complète et propre (« Exemple.COM/ » -> « https://exemple.com »), ou « » si elle est invalide."""
    texte = str(texte or "").strip()
    if not texte or "@" in texte:
        return ""
    if "://" not in texte:
        texte = "https://" + texte
    try:
        p = urlsplit(texte)
        propre = urlunsplit((p.scheme.lower(), p.netloc.lower(), "" if p.path == "/" else p.path, p.query, ""))
        _valider_url(propre)
    except (ValueError, ValidationError):
        return ""
    return propre if len(propre) <= 500 else ""


def domaine(adresse):
    """« https://www.exemple.com/fr » -> « exemple.com » ; « » pour un site partagé (réseaux sociaux...)."""
    try:
        hote = (urlsplit(url(adresse)).hostname or "").removeprefix("www.")
    except ValueError:
        return ""
    return "" if any(hote == d or hote.endswith("." + d) for d in DOMAINES_PARTAGES) else hote


# ---------------------------------------------------------------- Identifiants officiels
def lei(texte):
    """LEI valide (20 caractères, clé de contrôle ISO 17442), ou « »."""
    texte = re.sub(r"\s", "", str(texte or "")).upper()
    if not re.fullmatch(r"[A-Z0-9]{18}[0-9]{2}", texte, re.ASCII):
        return ""
    return texte if int("".join(str(int(c, 36)) for c in texte)) % 97 == 1 else ""


def wikidata_id(texte):
    m = re.fullmatch(r"(?:https?://www\.wikidata\.org/(?:entity|wiki)/)?(Q[1-9][0-9]*)", str(texte or "").strip(), re.ASCII)
    return m.group(1) if m else ""


def ror_id(texte):
    m = re.fullmatch(r"(?:https?://ror\.org/)?(0[a-z0-9]{6}[0-9]{2})", str(texte or "").strip().lower(), re.ASCII)
    return m.group(1) if m else ""
