"""
Ce qu'une organisation FAIT, lu dans sa fiche : son rôle face à la technologie, ses fonctions, son marché.

Travailler avec une technologie ne veut pas dire la fournir. On distingue :
    PRESTATAIRE   réalise des logiciels ou des services techniques pour ses clients
    EDITEUR       vend ou propose son propre logiciel
    OPERATEUR     exploite une plateforme ou une place de marché pour ses utilisateurs
    FABRICANT     fabrique des produits physiques
    UTILISATEUR   exerce un autre métier (banque, hôpital, transport…) et utilise la technologie
Aucun rôle reconnu : la fiche n'en dit pas assez, et on ne suppose rien.
"""
import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import extraction_capacites, profil_projet as pp, specialites, vocabulaire_besoins as vb, vocabulaire_projet as v, vocabulaire_relations as r
from .correspondance import normaliser
from .models import CapaciteEntreprise

PRESTATAIRE, EDITEUR, OPERATEUR, FABRICANT, UTILISATEUR = "PRESTATAIRE", "EDITEUR", "OPERATEUR", "FABRICANT", "UTILISATEUR"
ROLES = {PRESTATAIRE: "réalise des services techniques pour ses clients", EDITEUR: "propose son propre logiciel", OPERATEUR: "exploite une plateforme",
         FABRICANT: "fabrique des produits", UTILISATEUR: "exerce un autre métier et utilise la technologie"}

# Appliqués à un texte passé par normaliser() (« saas » -> « saa », « services » -> « service »)
_ROLES = [
    (OPERATEUR, r"\b(?:marketplace|place de marche|online (?:sale|auction|trading|marketplace)|vente en ligne|commerce electronique|site marchand|magasin en ligne|virtual shopping|"
                r"site (?:web )?d emploi|site d offre|site de recrutement|portail|job (?:search|listing)|annuaire|directory|plateforme de cour|plateforme (?:\w+ )?de garde|"
                r"connect(?:s|ing)? .{0,60}\bwith|connecting|that connect|relie|matching platform|comparateur|reseau social|fan based sale)\b"),
    (PRESTATAIRE, r"\b(?:integrateur|prestataire|esn|infogerance|service informatique|service numerique|software development|developpement (?:de )?logiciel|ingenierie (?:produit|logicielle)|"
                  r"developpement (?:web|mobile|d application)|conception de site|engineering solution|conseil en technologie|develop\w* (?:ai|ia|cloud|software)\b|service managed|service manage|specialized in software|it solution|technological solution)\b"),
    (EDITEUR, r"\b(?:saa|logiciel|software|plateforme|platform|application|app|apps|api|erp|mes|qmes?|cmms?|gmao|tms|editeur|outil|tool|scada|digital solution|ai solution|solution de paiement|"
              r"intelligence artificielle|artificial intelligence|web et mobile|compte bancaire digital|service cloud|cloud computing)\b"),
    (FABRICANT, r"\b(?:manufactur\w*|fabricant|fabrication de|design and manufacture|mass production|production and packaging|breeding|industrie (?:chimique|papetiere)|cimenterie)\b"),
    (UTILISATEUR, r"\b(?:banque|bank|bancaire|compagnie aerienne|hopital|hopitaux|hospital|clinic|clinique|reassurance|entreprise publique|commerce de detail|grande distribution|"
                  r"agroalimentaire|exploitation miniere|construction|leasing|lease|managed care|pharmacy shop|ciment|transport de marchandise|secteur energetique)\b"),
]
_ROLES = [(role, re.compile(motif)) for role, motif in _ROLES]
_SECTEUR_ROLE = [("logiciel", EDITEUR), ("services informatiques", PRESTATAIRE), ("conseil en technologie", PRESTATAIRE), ("ingénierie", PRESTATAIRE), ("sécurité", EDITEUR),
                 ("services financiers numériques", EDITEUR), ("paiement en ligne", EDITEUR), ("commerce en ligne", OPERATEUR)]

# Groupes d'organisations qui correspondent aux publics d'un projet (voir vocabulaire_relations.CLIENTELES)
_GROUPES = {
    "sante": re.compile(r"\b(?:hopital|hopitaux|hospital|clinic|clinique|managed care)\b"),
    "banque": re.compile(r"\b(?:banque(?! d emploi)|bank|system bancaire|reassurance|assurance)\b"),
    "distribution": re.compile(r"\b(?:commerce de detail|grande distribution|pharmacy shop)\b"),
    "ressources_humaines": re.compile(r"\b(?:consultant en ressource humaine|gestion des ressource humaine|gestion de ressource humaine)\b"),
    "industrie": re.compile(r"\b(?:cimenterie|industrie papetiere|industrie chimique|chimique|fabrication de sucre|construction d aeronef|agroalimentaire|exploitation miniere)\b"),
}
# Le nom suffit pour ces domaines (« Faculty of Medicine ») ; ailleurs, un nom commercial ne prouve rien
_NOM_HOTEL = re.compile(r"\bhotel\b")
_NOM_DOMAINE = {"sante": re.compile(r"\b(?:medecine|medicine|health|hopital|hopitaux|hospital|sante|neurologie)\b"),
                "agriculture": re.compile(r"\b(?:agronomique|agriculture|rural)\b")}


# Ce que l'organisation dit d'elle-même en quelques phrases, par opposition à une capacité relevée une à une
PRESENTATION = "Présentation sur son site officiel"
PRESENTATIONS = ("Description", PRESENTATION)

_AUTRE_INTEGRATION = re.compile(r"\b(?:paiement|payment|embedded|embarque)\b")


@dataclass
class Indice:
    """Ce que dit l'organisation : la phrase, d'où elle vient et son niveau de preuve."""
    texte: str
    origine: str
    preuve: str = CapaciteEntreprise.DECLAREE


@dataclass
class Organisation:
    entreprise: object
    capacites: list
    indices: list
    roles: dict = field(default_factory=dict)             # rôle -> Indice
    domaines: dict = field(default_factory=dict)          # code -> Indice
    fonctions: dict = field(default_factory=dict)         # code -> Indice
    groupes: dict = field(default_factory=dict)           # code -> Indice
    fournit: dict = field(default_factory=dict)           # libellé de compétence ou technologie -> [CapaciteEntreprise]
    services: dict = field(default_factory=dict)          # comme `fournit`, plus précis : sert à trouver des prestataires
    disciplines: dict = field(default_factory=dict)       # établissement : code -> (Indice, note de 0 à 1)

    @property
    def nature(self):
        return self.entreprise.type_organisation

    @property
    def exploite(self):
        return OPERATEUR in self.roles

    def metier(self, libelle, decrits=r.PRODUITS_DECRITS):
        """Vrai si l'organisation se présente elle-même par cette compétence (description ou secteur, pas seulement une capacité relevée)."""
        regexes = [x for nom, x, _ in extraction_capacites._motifs() if nom == libelle] + [_regex(tuple(d[libelle])) for d in (r.PRODUITS_DECRITS, decrits) if libelle in d]
        return any(x.search(normaliser(i.texte)) for x in regexes for i in self.indices if i.origine in (*PRESENTATIONS, "Secteur"))

    @property
    def renseignee(self):
        """Faux si la fiche se limite à une étiquette comme « entreprise tunisienne »."""
        return len(self.entreprise.description) >= 60 or bool(self.entreprise.presentation) or len(self.capacites) >= 2

    def reconnaitre(self, vocabulaire):
        """{code: Indice} pour MATIERES, PUBLICS_COURS ou RAYONS."""
        lus = [(i, normaliser(i.texte)) for i in self.indices]
        return {code: i for code, (_, expressions) in vocabulaire.items() if (i := _premier(_regex(tuple(expressions)), lus))}


@lru_cache(maxsize=None)
def _regex(expressions):
    return pp._regex(expressions)


def _premier(regex, indices):
    """Meilleur indice où l'expression apparaît : une déclaration avant une déduction."""
    trouves = [i for i, texte in indices if regex.search(texte)]
    return min(trouves, key=lambda i: i.preuve == CapaciteEntreprise.DEDUITE, default=None)


def enseigne(texte_normalise):
    return texte_normalise.startswith("formation")


def _competences_de(capacite, jugees):
    """Compétences du vocabulaire désignées par le libellé (« Développement e-commerce » -> Commerce en ligne)."""
    simple = normaliser(capacite.libelle)
    # « Développement e-commerce » désigne le commerce en ligne, sauf si l'enrichissement a déjà jugé cette compétence à part
    if simple.startswith(("formation", "suivi")):              # enseigner l'IA n'est pas la fournir
        return set()
    connues = {CapaciteEntreprise.cle(libelle): libelle for libelle in (*v.COMPETENCES, *v.TECHNOLOGIES)}
    trouvees = {connues[capacite.libelle_normalise]} if capacite.libelle_normalise in connues else set()
    return trouvees | {libelle for libelle, regex, _ in extraction_capacites._motifs() if CapaciteEntreprise.cle(libelle) not in jugees and regex.search(simple)}


def _disciplines(e):
    """Ce qu'un établissement étudie ou enseigne. Son nom et ses programmes sont déclarés ; ses publications sont une déduction."""
    trouvees, fiche = {}, specialites.fiche(e.ror_id) if e.ror_id else {}
    for code, (part, sujets) in specialites.recherche(e.ror_id).items():
        texte = f"{part:.0%} de ses principaux sujets de recherche ({', '.join(sujets)}), {fiche['publications']} publications"
        trouvees[code] = (Indice(texte, f"OpenAlex, lu le {specialites.donnees()['lu_le']}", CapaciteEntreprise.DEDUITE), min(1.0, 0.4 + part))
    for phrase in fiche.get("programmes", []):
        for code in specialites.nommees(normaliser(phrase)):
            if trouvees.get(code, (None, 0))[1] < 0.9:
                trouvees[code] = (Indice(phrase, "Programme cité sur son site"), 0.9)
    for code in specialites.nommees(normaliser(e.nom)):
        trouvees[code] = (Indice(e.nom, "Nom"), 1.0)
    return trouvees


def lire(entreprise, capacites):
    """`capacites` : celles de l'entreprise, déjà chargées."""
    e, declaree = entreprise, CapaciteEntreprise.DECLAREE
    indices = [Indice(p, "Description") for p in pp._phrases(e.description)]
    if e.presentation:
        indices += [Indice(p, PRESENTATION) for p in pp._phrases(e.presentation.champs["presentation"])]
    if e.secteur:
        indices.append(Indice(e.secteur, "Secteur"))
    propres = list(indices)
    for c in capacites:
        indices.append(Indice(c.libelle, "Capacité", c.preuve))
        if c.extrait:
            indices.append(Indice(c.extrait, "Extrait de la source", c.preuve))
    lus = [(i, normaliser(i.texte)) for i in indices]
    org = Organisation(e, list(capacites), indices)

    for role, regex in _ROLES:
        # « développement de logiciel » comme SECTEUR désigne aussi bien un éditeur : il faut que l'organisation le dise
        # et enseigner le développement (« Formation en… ») n'est pas en réaliser
        if indice := _premier(regex, [(i, t) for i, t in lus if role != PRESTATAIRE or i.origine != "Secteur" and not enseigne(t)]):
            org.roles[role] = indice
    for morceau, role in _SECTEUR_ROLE:
        if re.search(rf"\b{morceau}", e.secteur.casefold()):
            org.roles.setdefault(role, Indice(e.secteur, "Secteur"))
    if e.type_organisation not in ("ENTREPRISE", ""):          # école, fonds, incubateur : leur nature est déjà connue
        org.roles = {}

    secteur = normaliser(e.secteur)
    for morceau, code in r.SECTEURS:
        if re.search(rf"\b{morceau}", secteur):              # « information » ne contient pas « formation »
            org.domaines.setdefault(code, Indice(e.secteur, "Secteur"))
    phrases = [(i, normaliser(i.texte)) for i in propres if i.origine in PRESENTATIONS]
    for code, (_, expressions) in v.DOMAINES.items():
        if code not in org.domaines and (indice := _premier(_regex(tuple(expressions)), phrases)):
            org.domaines[code] = indice
    if not e.description and not e.presentation:                                    # sans description, les phrases relevées sur son site disent son marché
        extraits = [(i, t) for i, t in lus if i.origine == "Extrait de la source"]
        for code, (_, expressions) in v.DOMAINES.items():
            if code not in org.domaines and (indice := _premier(_regex(tuple(expressions)), extraits)):
                org.domaines[code] = indice
    nom = normaliser(e.nom)
    for code, regex in _NOM_DOMAINE.items():
        if regex.search(nom):
            org.domaines.setdefault(code, Indice(e.nom, "Nom", declaree))

    for code, (_, _, expressions) in r.FONCTIONS.items():
        if indice := _premier(_regex(tuple(expressions)), lus):
            org.fonctions[code] = indice

    if e.type_organisation == "ENSEIGNEMENT":
        org.groupes["enseignement"] = Indice(e.nom, "Type d'organisation : établissement d'enseignement")
        org.disciplines = _disciplines(e)
    identite = [(Indice(e.nom, "Nom"), nom), *[(i, t) for i, t in lus if i.origine in (*PRESENTATIONS, "Secteur")]]
    # Une simple déduction (« outils avec IA ») ne fait pas d'une agence d'intérim un éditeur de logiciels
    editeur = {role for role in (EDITEUR, OPERATEUR, PRESTATAIRE) if role in org.roles and org.roles[role].preuve != CapaciteEntreprise.DEDUITE}
    for code, regex in _GROUPES.items():
        if not editeur and e.type_organisation in ("ENTREPRISE", "", "PUBLIC") and (indice := _premier(regex, identite)):
            org.groupes[code] = indice
    if not editeur and _NOM_HOTEL.search(nom):              # une description qui parle d'hôtels vient souvent de leur fournisseur
        org.groupes["hotellerie"] = Indice(e.nom, "Nom")
    if e.type_organisation == "" and secteur == "sante":
        org.groupes.setdefault("sante", Indice(e.secteur, "Secteur"))
    if "vente_en_ligne" in org.fonctions and OPERATEUR in org.roles:
        org.groupes["vente_en_ligne"] = org.fonctions["vente_en_ligne"]

    jugees = {c.libelle_normalise for c in capacites if c.preuve == CapaciteEntreprise.DEDUITE}
    for c in capacites:
        for libelle in _competences_de(c, jugees):
            org.fournit.setdefault(libelle, []).append(c)
    for libelle, expressions in r.PRODUITS_DECRITS.items():
        if libelle not in org.fournit and org.roles and (indice := _premier(_regex(tuple(expressions)), phrases)):
            org.fournit[libelle] = [CapaciteEntreprise(entreprise=e, type_capacite="PRODUIT", libelle=libelle, libelle_normalise=CapaciteEntreprise.cle(libelle), extrait=indice.texte)]
    org.services = _services(org, phrases)
    return org


def _services(org, phrases):
    """Services vendus, tels que l'organisation les déclare. Une capacité déduite reste déduite."""
    services = {libelle: list(capacites) for libelle, capacites in org.fournit.items()}
    for c in org.capacites:
        libelle = vb.SERVICES_NOMMES.get(c.libelle)
        if libelle and c not in services.get(libelle, []):
            services.setdefault(libelle, []).append(c)
    for libelle, expressions in vb.PRODUITS_DECRITS.items():
        if org.roles and all(c.preuve == CapaciteEntreprise.DEDUITE for c in services.get(libelle, [])) and (indice := _premier(_regex(tuple(expressions)), phrases)):
            services.setdefault(libelle, []).append(CapaciteEntreprise(entreprise=org.entreprise, type_capacite="PRODUIT", libelle=libelle, libelle_normalise=CapaciteEntreprise.cle(libelle), extrait=indice.texte))
    # Une API de paiement ou une carte électronique ne relie pas deux logiciels
    if "API et intégration" in services:
        gardees = [c for c in services["API et intégration"] if not _AUTRE_INTEGRATION.search(normaliser(f"{c.libelle} {c.extrait}"))]
        services["API et intégration"] = gardees
        if not gardees:
            del services["API et intégration"]
    return services


def lire_toutes(entreprises):
    """`entreprises` : QuerySet ; les capacités sont chargées en une seule requête."""
    return [lire(e, e.capacites.all()) for e in entreprises.prefetch_related("capacites", "sources")]
