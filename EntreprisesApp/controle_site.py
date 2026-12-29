"""
Ce site appartient-il bien à cette organisation ? Répondre avant d'en tirer la moindre information.

    CONFIRME      le site se présente sous ce nom ET un indice indépendant le confirme : extraction permise
    A_CONFIRMER   des indices, mais pas assez : une personne doit regarder ; rien n'est extrait
    NON_CONFIRME  rien ne relie le site à l'organisation ; rien n'est extrait
"""
import re
from urllib.parse import urlsplit

from . import normalisation
from .correspondance import normaliser_nom

CONFIRME, A_CONFIRMER, NON_CONFIRME = "confirme", "a_confirmer", "non_confirme"
# Sources dont l'adresse a été relue par une personne ou déclarée à un organisme officiel. Wikidata est modifiable par tous.
SOURCES_SURES = {"saisie_manuelle", "fichier", "ror", "startup_tunisia", "gleif"}
_TUNISIE = re.compile(r"(?:\+|00) ?\(?216\)?|\btunisi[ea]\b|\btunis\b|\bsfax\b|\bsousse\b|\bariana\b|\bmonastir\b|\bbizerte\b|\bnabeul\b|\bgabes\b|تونس", re.I)
_SANS_NOM = {"www", "com", "org", "net", "gov", "gouv", "edu", "rnu", "nat", "mincom", "about", "info", "groupe", "group", "tunisie", "tunisia"}
# Un domaine abandonné est souvent racheté : le nom reste dans l'adresse, le contenu n'a plus rien à voir
_DETOURNE = re.compile(r"\b(?:casinos?|paris sportifs?|betting|slots?|poker|togel|judi|viagra|cialis|porno?|escorts?)\b", re.I)
_GENERIQUES = {"de", "la", "le", "les", "des", "du", "et", "en", "d", "l", "the", "of", "and", "pour", "a"}


def _colle(texte):
    return normaliser_nom(texte).replace(" ", "")


def _contient(texte, nom):
    """Nom court : mot entier. Nom long : les espaces ne comptent pas (« Tech Corp » = « TechCorp »)."""
    simple = normaliser_nom(nom)
    if len(simple.replace(" ", "")) < 3:
        return False
    if len(simple.replace(" ", "")) < 6:
        return re.search(rf"(?<!\w){re.escape(simple)}(?!\w)", normaliser_nom(texte)) is not None
    return simple.replace(" ", "") in _colle(texte)


def _sigle(nom):
    mots = [m for m in normaliser_nom(nom).split() if m not in _GENERIQUES]
    return "".join(m[0] for m in mots) if len(mots) >= 3 else ""


def _domaine_parle(hote, noms):
    for etiquette in {_colle(p) for p in (hote or "").split(".")} - _SANS_NOM:
        for nom in noms:
            colle = _colle(nom)
            if len(etiquette) >= 3 and (etiquette == colle or etiquette == _sigle(nom) or
                                        (len(etiquette) >= 5 and etiquette in colle) or (len(colle) >= 5 and colle in etiquette)):
                return True
    return False


def _racines(texte):
    return {m[:5] for m in normaliser_nom(texte).split() if len(m) >= 6}


def _meme_sujet(description, texte):
    """Faux si la description connue et le site n'ont presque aucun mot en commun (racines de 5 lettres : français et anglais se rejoignent)."""
    attendues = _racines(description)
    return len(attendues) < 5 or not texte.strip() or len(attendues & _racines(texte)) / len(attendues) >= 0.35


def controler(site, entreprise, sources, partage=False):
    """(décision, indices en clair). `sources` : les SourceEntreprise ; `partage` : plusieurs organisations donnent ce domaine."""
    if entreprise.site_signale:
        return NON_CONFIRME, ["adresse signalée : le domaine n'appartient plus à l'organisation"]
    page = site["pages"][0]
    # Sans la forme juridique : « Uvey SARL » se présente comme « Uvey »
    noms = [n for nom in [entreprise.nom, *entreprise.autres_noms] for n in (nom, normalisation.cle_nom(nom)) if n]
    identite = " | ".join([page["titre"], page["meta"].get("og:site_name", ""), page["meta"].get("og:title", ""), *page["jsonld"], *page["alts"], page["pied"]])
    corps = " ".join(b[2] for p in site["pages"] for b in p["blocs"])
    hote, depart = urlsplit(site["finale"]).hostname or "", normalisation.domaine(site["adresse"])
    sigles = [s for s in map(_sigle, noms) if len(s) >= 3]
    presente = any(_contient(identite, n) for n in noms) or any(re.search(rf"(?<!\w){s}(?!\w)", normaliser_nom(identite)) for s in sigles)
    cite = presente or any(_contient(corps, n) for n in noms)
    domaine = _domaine_parle(hote, noms)
    tunisien = hote.endswith(".tn") or bool(_TUNISIE.search(identite + " " + corps))
    sure = any(s.source in SOURCES_SURES and normalisation.domaine(s.champs.get("site_web", "")) == depart for s in sources)
    redirige = normalisation.domaine(site["finale"]) != depart
    indices = [texte for vrai, texte in (
        (presente, "le site se présente sous ce nom"), (cite and not presente, "le nom est cité dans le texte"),
        (domaine, "le nom de domaine correspond"), (sure, "adresse donnée par une source officielle ou relue"),
        (entreprise.pays == "TN" and tunisien, "coordonnées ou mention tunisiennes"),
        (redirige, f"redirigé vers {hote}"), (partage, "adresse partagée par plusieurs organisations")) if vrai]
    if _DETOURNE.search(f"{page['titre']} {page['meta'].get('description', '')}") and not _DETOURNE.search(f"{entreprise.nom} {entreprise.description}"):
        return NON_CONFIRME, indices + ["le contenu fait penser à un domaine racheté"]
    if not cite and not domaine:
        return NON_CONFIRME, indices
    if not presente or partage or (redirige and not domaine):
        return A_CONFIRMER, indices
    if entreprise.pays == "TN" and not tunisien and not sure:        # homonyme étranger possible
        return A_CONFIRMER, indices + ["aucune trace de la Tunisie"]
    if entreprise.pays == "TN" and not tunisien and not _meme_sujet(entreprise.description, f"{identite} {page['meta'].get('description', '')} {corps}"):
        return A_CONFIRMER, indices + ["le site ne parle pas de l'activité décrite, et rien n'indique la Tunisie"]
    return (CONFIRME if domaine or sure or (entreprise.pays == "TN" and tunisien) else A_CONFIRMER), indices
