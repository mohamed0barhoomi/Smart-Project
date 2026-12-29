"""
Capacités PROPOSÉES par une organisation, lues dans des textes qui parlent d'elle.

Citer une technologie n'est pas la proposer : un client, une offre d'emploi, une politique de cookies ou « nous utilisons X »
ne prouvent rien. Une phrase n'est retenue que si elle dit que l'organisation PROPOSE la chose :
    EXPLICITE   la capacité est nommée dans une phrase d'offre, ou est l'intitulé d'un service
    DEDUITE     la phrase d'offre emploie une expression voisine (« chatbot » -> langage naturel) : à confirmer
Toutes les autres mentions sont rendues à part, avec la raison du refus.
"""
import re
from dataclasses import asdict, dataclass
from functools import lru_cache

from . import profil_projet as pp
from . import vocabulaire_projet as v
from .correspondance import normaliser
from .models import CapaciteEntreprise

EXPLICITE, DEDUITE = "explicite", "deduite"
METHODE_SITE, METHODE_DESCRIPTION = "site_officiel", "description"

# Dans un projet, « site web » demande du développement web. Chez une entreprise, « visitez notre site web » ne dit rien.
# Pour ces libellés, seules ces expressions (qui nomment une prestation) comptent ; liste vide : jamais une capacité.
PRESTATIONS = {
    "Développement web": ["developpement web", "developpement de site*", "creation de site*", "conception de site*", "refonte de site*",
                          "developpement d application* web", "web development", "website development", "website creation", "web design",
                          "web application development", "web app development", "web and mobile development", "developpement web et mobile"],
    "Développement mobile": ["developpement mobile", "developpement d application* mobile*", "creation d application* mobile*", "mobile development",
                             "mobile app* development", "mobile application* development", "web and mobile development", "developpement web et mobile"],
    "API et intégration": ["integration de systeme*", "system* integration", "integration logicielle*", "software integration", "api integration", "integration d api", "developpement d api", "api de paiement"],
    "UX": ["ux design", "design ux", "ui ux", "ux ui", "user experience design", "conception d interface*"],
    "Analyse de données": ["analyse de donnee", "analyse des donnee", "data analysis", "data analytic*", "business intelligence", "data science"],
    "Protection des données": ["conformite rgpd", "conformite au rgpd", "gdpr compliance", "audit rgpd", "dpo externalise"],
    "Messagerie et notifications": ["plateforme sms", "sms marketing", "bulk sms", "envoi de sms", "campagne sms"],
    "Cybersécurité": ["cybersecurite", "cyber securite", "cybersecurity", "cyber security", "securite informatique", "it security", "information security",
                      "test* d intrusion", "penetration test*", "pentest*", "detection de fraude", "fraud detection"],
    # « IA » et « AI » seuls : absents du vocabulaire des projets, ils sont la première cause d'oubli mesurée
    "Intelligence artificielle": ["intelligence artificielle", "artificial intelligence", "ia", "ai", "machine intelligence"],
    # « SaaS » décrit la vente du produit ; « Ajouter au panier », « carte bancaire » et « il est recommandé de » ne sont pas des offres
    "Cloud": ["cloud computing", "service* cloud", "cloud service*", "solution* cloud", "cloud solution*", "hebergement cloud", "cloud hosting",
              "migration cloud", "cloud migration", "migration vers le cloud", "infrastructure* cloud", "cloud infrastructure*", "cloud consulting", "cloud platform*", "plateforme* cloud"],
    "Paiement en ligne": ["paiement en ligne", "online payment*", "paiement mobile", "mobile payment*", "paiement electronique", "electronic payment*",
                          "passerelle de paiement", "payment gateway*", "e payment", "solution* de paiement", "payment solution*", "digital payment*",
                          "terminal de paiement", "terminaux de paiement", "api de paiement", "paiement digital"],
    "Systèmes de recommandation": ["systeme de recommandation", "moteur de recommandation", "recommendation engine", "recommendation system",
                                   "recommender system", "recommandation personnalisee", "personalized recommendation*", "ia de matching",
                                   "algorithme de matching", "matching ia", "matching algorithm*", "ai matching", "matching intelligent"],
    "Vision par ordinateur": ["vision par ordinateur", "computer vision", "reconnaissance d image*", "image recognition", "analyse d image*",
                              "image analysis", "segmentation d image*", "ocr", "reconnaissance faciale", "facial recognition"],
    "Gestion comptable et financière": ["comptabilite", "gestion comptable", "accounting software", "accounting service*", "facturation", "invoicing",
                                        "gestion budgetaire", "budget management", "expense management", "rapprochement bancaire"],
    "Commerce en ligne": ["e commerce", "ecommerce", "boutique* en ligne", "online store*", "online shop*", "marketplace*", "place de marche"],
    "Haute disponibilité": [],
    "Multilinguisme": [],
}
# Ces motifs s'appliquent à un texte passé par normaliser(), qui retire le « s » final des mots de plus de 3 lettres : « nous » -> « nou »
_NOUS = r"(?:nou|nos|notre|we|our|us)"
_POSSESSIF = re.compile(r"\b(?:notre|nos|our)(?: [a-z0-9]+){0,2} $")
_VERBES = (r"(?:propos\w*|offr(?:e|on|ent|ant)|offer(?:ing|ed)?|provid(?:e|ing|ed)|fourni\w*|developp(?:e|on|ent|er|ant)|develop(?:ing|ed)?|concev\w*|concoi\w*|concu\w*|realis\w*|cree\w*|create\w*|build\w*|deliver\w*|"
           r"design\w*|edit\w*|commercialis\w*|speciali[sz]\w*|assur\w*|deploi\w*|deploy\w*|accompagn\w*|help\w*|aid\w*|permet\w*|allow\w*|enabl\w*|"
           r"dedie\w*|dedicated|integr(?:on|ent|er)|implement\w*|mett\w* en place|met en place)")
_OFFRE = re.compile(rf"\b{_VERBES}\b")
_NATURE = re.compile(r"\b(?:est|is|are|sommes|somme)\b.{0,60}\b(?:plateforme|platform|solution|logiciel|software|application|app|service|editeur|provider|fournisseur|system|systeme|"
                     r"agence|agency|cabinet|studio|saa|outil|tool|assistant|marketplace|societe|entreprise|company|startup|start up)\b")
_EXPERTISE = re.compile(r"\b(?:expert\w*|maitris\w*|speciali[sz]\w*|competence\w*|certifi\w*|integrateur|integrator|developpement|development|consulting|conseil|formation|training)\b")
# Raisons de refus, dans l'ordre où elles sont examinées
_REFUS = [
    ("mention liée au fonctionnement du site", r"\b(?:cookie|navigateur|browser|newsletter|javascript|captcha|votre compte|your account|se connecter|mot de passe|password|"
                                                r"politique de confidentialite|privacy policy|donnee personnelle|personal data|personal information|copyright|tous droit)\b"),
    ("offre d'emploi ou équipe recherchée", r"\b(?:nou recherchon|nou cherchon|we are hiring|we are looking for|poste|stage|internship|alternance|cdi|cdd|h f|candidature|postulez|apply now)\b"),
    ("client, partenaire ou témoignage", r"\b(?:no client|our client|our customer|partenaire technologique|partner with|partenariat avec|partnership with|chez (?!vou)|"
                                         r"selected by|selectionne par|a choisi|chose u|transformed our|highly recommend|je recommande)\b"),
    ("équipe ou parcours d'une personne", r"\b(?:co ?founder|co ?fondat\w*|ceo|our team|team|equipe)\b"),
    ("citation d'une personne", r"^(?:il|elle|he|she) (?:a|said|declare)\b"),
    ("actualité ou événement", r"\b(?:lire la suite|read more|publie le|webinar|webinaire|conference|congre|salon|hackathon|award|prix de|interview|"
                               r"janvier 20\d\d|(?:january|february|march|april|june|july|august|september|october|november|december) \d)\b"),
]
_REFUS = [(raison, re.compile(motif)) for raison, motif in _REFUS]
_SECTION_REFUSEE = re.compile(r"^new$|\b(?:client|customer|partenaire|partner|reference|temoignage|testimonial|actualite|latest new|blog|article|carriere|career|emploi|job|appel d offre|"
                              r"nou recruton|nou rejoindre|join u|"
                              r"evenement|event|faq|question|cookie|confidentialite|privacy|presse|press|award|confiance|trusted|equipe|team|etude de ca|case stud\w*)\b")
_FACTURATION, _GESTION = re.compile(r"(?:facturation|invoicing)\b"), re.compile(r"\b(?:logiciel|software|application|plateforme|platform|erp|gestion|electronique|en ligne)\b")
_USAGE_IA = re.compile(r"\b(?:avec|with|par|by)(?: l| un| une| des| nos| our)? (?:ia|ai|intelligence)\b|\bai (?:powered|driven|native|enabled|assisted)\b|\bassistant\w* ia\b")
# « solutions pour l'IA », « helps eCommerce teams » : le terme désigne le marché visé
_CIBLE = re.compile(r"\b(?:for|pour|help|aid\w*|growth of|support)(?: [a-z0-9]+){0,2} $")
_CIBLES = {"Commerce en ligne", "Intelligence artificielle", "Cloud"}
_USAGE = re.compile(r"\b(?:utilis\w*|use|using|used|base sur|based on|repose\w*|s appui\w*|powered by|propulse\w*|grace a|thank to|built with|built on|via|avec l aide|"
                    r"tirant parti|leverag\w*|combin\w*|exploit\w*|harness\w*)\b")
# Un intitulé court n'est un service que s'il suit un titre comme « Nos services »
_SECTION_SERVICES = re.compile(r"\b(?:service|solution|expertise|prestation|offre|offering|metier|what we do|what we offer|competence|savoir faire|activite|activity|"
                               r"domaine d intervention|produit|product|capabilitie)\b")
_SECTION_TECHNIQUE = re.compile(r"\b(?:technolog\w*|technique|stack|environnement|expertise|competence)\b")
_METIER = re.compile(r"\b(?:logiciel|software|plateforme|platform|solution|application|app|saa|editeur|agence|agency|service|erp|crm|gmao|cmms|expert\w*|specialis\w*|outil|tool|"
                     r"integrateur|cabinet|system|systeme|provider|fournisseur|consulting|conseil|studio)\b")
_PRODUIT = re.compile(r"\b(?:logiciel|software|plateforme|platform|solution|application|app|saa|outil|tool|produit|product|erp|crm)\b")
LONGUEUR_INTITULE, LONGUEUR_PHRASE = 70, 320       # au-delà de 320 caractères : article ou liste, pas une offre
TITRES_PRESENTATION = 6                # premiers titres de l'accueil : le site s'y présente aussi
# Leurs textes parlent des technologies qu'ils enseignent, financent ou hébergent, pas de ce qu'ils savent faire
HORS_PERIMETRE = {"ENSEIGNEMENT", "INVESTISSEUR", "INCUBATEUR", "ASSOCIATION"}
PRESENTATION = "presentation"          # titre et description que le site donne de lui-même (balises de la page d'accueil)


@dataclass
class Trouvaille:
    libelle: str
    type: str                          # SERVICE, PRODUIT ou TECHNOLOGIE
    niveau: str                        # EXPLICITE ou DEDUITE ; « » si refusée
    phrase: str
    url: str
    page: str
    lue_le: str
    methode: str
    refus: str = ""

    dict = asdict


@lru_cache(maxsize=1)
def _motifs():
    """[(libellé, expression régulière, nomme(terme) -> bool)] ; les technologies sont cherchées dans le texte brut."""
    motifs = []
    for libelle, expressions in v.COMPETENCES.items():
        voulues = PRESTATIONS.get(libelle, expressions)
        if voulues:
            motifs.append((libelle, pp._regex(tuple(voulues)), libelle in PRESTATIONS))
    return motifs


def _phrase_offre(phrase, position, sujet, page):
    """La phrase dit-elle, AVANT le terme, que l'organisation propose quelque chose ? `sujet` : on sait déjà de qui elle parle."""
    avant = phrase[:position]
    if page in ("services", "solutions", "produits") and (nature := _NATURE.search(phrase)) and nature.start() < position:
        return True                                                        # « CloudNet est la solution cloud… » sur leur page de solutions
    if not (sujet or re.search(rf"\b{_NOUS}\b", phrase)):
        return False
    return bool(_OFFRE.search(avant) or _NATURE.search(phrase))


def presentation(page):
    """Blocs tirés du titre et de la description que la page d'accueil donne d'elle-même. Utile quand le reste exige JavaScript."""
    textes = [page["titre"], page["meta"].get("description", ""), page["meta"].get("og:description", "")]
    return [[PRESENTATION, "", t] for t in dict.fromkeys(textes) if t]


def _juger(libelle, phrase, position, nomme, genre, section, page, sujet, sous_services, technologie=False):
    """(niveau, raison du refus) pour un terme trouvé dans une phrase normalisée."""
    if pp._NEGATION.search(phrase[:position]):
        return "", "exclu par la phrase"
    if len(phrase) > LONGUEUR_PHRASE:
        return "", "phrase trop longue pour être une offre"
    if _FACTURATION.match(phrase[position:]) and not _GESTION.search(phrase):
        return "", "facturation de l'organisation elle-même"
    if libelle in _CIBLES and _CIBLE.search(phrase[:position]):
        return "", "marché visé, pas capacité"
    if libelle == "Intelligence artificielle" and _USAGE_IA.search(phrase):
        nomme = False                                                      # le produit s'appuie sur l'IA : à confirmer
    if _SECTION_REFUSEE.search(section):
        return "", "client, partenaire, équipe ou actualité (titre de la section)"
    for raison, motif in _REFUS:
        if motif.search(phrase):
            return "", raison
    if technologie and page in ("services", "solutions", "technologies") and _SECTION_TECHNIQUE.search(f"{section} {phrase}") and not _USAGE.search(phrase):
        return DEDUITE, ""                                                 # liste des technologies pratiquées
    if not technologie:
        if genre == PRESENTATION and (nomme or _METIER.search(phrase)):
            return (EXPLICITE if nomme and _METIER.search(phrase) and not _USAGE.search(phrase[:position]) else DEDUITE), ""
        if sous_services and genre in ("titre", "liste") and len(phrase) <= LONGUEUR_INTITULE and not re.search(r"\d{2,}$", phrase):
            return (EXPLICITE if nomme else DEDUITE), ""                   # intitulé sous « Nos services »
        if page in ("accueil", "services", "solutions", "produits") and genre in ("titre", "liste") and len(phrase) <= LONGUEUR_INTITULE and nomme and _METIER.search(phrase):
            return DEDUITE, ""                                             # « Solution ERP » sur leur page de produits
        if _POSSESSIF.search(phrase[:position]):
            return DEDUITE, ""                                             # « notre IA de matching compare… »
        if libelle == "Intelligence artificielle" and _USAGE_IA.search(phrase) and _PRODUIT.search(phrase) and (sujet or re.search(rf"\b{_NOUS}\b", phrase)):
            return DEDUITE, ""                                             # « notre solution, propulsée par l'IA, … »
    if not _phrase_offre(phrase, position, sujet, page):
        return "", "citée sans être proposée"
    if technologie:
        return (EXPLICITE, "") if _EXPERTISE.search(phrase) and not _USAGE.search(phrase[:position]) else ("", "technologie utilisée, pas proposée")
    if _USAGE.search(phrase[:position]):
        return DEDUITE, ""                                                 # « notre solution s'appuie sur l'IA »
    return (EXPLICITE if nomme else DEDUITE), ""


def _type(phrase, page, technologie):
    if technologie:
        return CapaciteEntreprise.TECHNOLOGIE
    return CapaciteEntreprise.PRODUIT if page in ("produits", "solutions") or _PRODUIT.search(phrase) else CapaciteEntreprise.SERVICE


def extraire(blocs, noms=(), methode=METHODE_SITE, url="", page="", lue_le=""):
    """Toutes les mentions du vocabulaire dans des blocs [genre, section, texte], retenues ou refusées."""
    noms = [n for n in (normaliser(nom) for nom in noms) if len(n) >= 3]
    trouvailles, dernier_titre_services, titres = [], -100, 0
    for rang, (genre, section, texte) in enumerate(blocs):
        section = normaliser(section)
        sous_services = rang - dernier_titre_services <= 12
        if genre == "titre":
            titres += 1
            if page == "accueil" and titres <= TITRES_PRESENTATION:
                genre = PRESENTATION
            titre = normaliser(texte)
            if _SECTION_REFUSEE.search(titre):
                dernier_titre_services = -100
            elif len(titre) <= LONGUEUR_INTITULE and _SECTION_SERVICES.search(titre):
                dernier_titre_services = rang
        for brute in pp._phrases(texte):
            if brute[0] in "«“\"":                                         # propos rapportés
                continue
            phrase = normaliser(brute)
            sujet = methode == METHODE_DESCRIPTION or genre == PRESENTATION or any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", phrase) for n in noms)
            for libelle, regex, prestation in _motifs():
                m = regex.search(phrase)
                if m and not (m.group(1) == "ai" and phrase[:m.start()].endswith("j ")):      # « j'ai »
                    nomme = prestation or CapaciteEntreprise.cle(m.group(1)) == CapaciteEntreprise.cle(libelle)
                    niveau, refus = _juger(libelle, phrase, m.start(), nomme, genre, section, page, sujet, sous_services)
                    trouvailles.append(Trouvaille(libelle, _type(phrase, page, False), niveau, brute, url, page, lue_le, methode, refus))
            for libelle, motif in v.TECHNOLOGIES.items():
                m = _technologie(motif).search(brute)
                if m:
                    niveau, refus = _juger(libelle, phrase, len(normaliser(brute[:m.start()])), True, genre, section, page, sujet, sous_services, True)
                    trouvailles.append(Trouvaille(libelle, _type(phrase, page, True), niveau, brute, url, page, lue_le, methode, refus))
    return trouvailles


@lru_cache(maxsize=None)
def _technologie(motif):
    return re.compile(motif)


def resumer(trouvailles):
    """(retenues, refusées) : une seule trouvaille par libellé, la mieux prouvée ; une phrase courte se relit plus vite."""
    ordre = {EXPLICITE: 0, DEDUITE: 1, "": 2}
    meilleures = {}
    for t in sorted(trouvailles, key=lambda t: (ordre[t.niveau], t.methode != METHODE_SITE, len(t.phrase))):
        meilleures.setdefault(CapaciteEntreprise.cle(t.libelle), t)
    return [t for t in meilleures.values() if t.niveau], [t for t in meilleures.values() if not t.niveau]


def mentions_brutes(blocs):
    """Référence de comparaison : le vocabulaire des projets appliqué tel quel. {libellé: phrase}"""
    trouves = {}
    for _, _, texte in blocs:
        for brute in pp._phrases(texte):
            phrase = normaliser(brute)
            for libelle, expressions in v.COMPETENCES.items():
                if libelle not in trouves and pp._termes(pp._regex(tuple(expressions)), phrase):
                    trouves[libelle] = brute
            for libelle, motif in v.TECHNOLOGIES.items():
                if libelle not in trouves and _technologie(motif).search(brute):
                    trouves[libelle] = brute
    return trouves
