"""
Recommande des organisations réelles pour un projet, dans cinq relations INDÉPENDANTES :

    CLIENT        elle fait partie du public auquel le projet s'adresse
    PARTENAIRE    elle apporte quelque chose que le projet n'a pas (accès à un public, fonction complémentaire)
    PRESTATAIRE   elle vend ou réalise ce dont le projet a besoin
    INVESTISSEUR  elle finance ou accompagne ce type de projet, à ce stade
    CONCURRENT    son produit fait la même chose, sur le même marché

Aucune IA et aucun hasard : les mêmes données donnent le même résultat. Chaque point vient d'un MOTIF qui cite le projet ET
l'organisation. Deux notions séparées :
    force      à quel point les preuves relient l'organisation au projet (forte, moyenne, faible)
    confiance  départage deux organisations à égalité (identité, description, déductions) ; ne change jamais la force et n'est pas affichée :
               les pages montrent séparément `identite` et `informations`
Une catégorie sans preuve reste vide. Rien n'est enregistré en base.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field

from . import corrections as corr, profil_projet as pp, qualite, specialites, vocabulaire_besoins as vb, vocabulaire_projet as v, vocabulaire_relations as r
from .correspondance import LIEE, NOTES_CORRESPONDANCE, comparer, normaliser
from .extraction_capacites import _motifs
from .models import CapaciteEntreprise, Entreprise, ProfilProjet
from .profil_organisation import EDITEUR, FABRICANT, OPERATEUR, PRESENTATIONS, PRESTATAIRE as REALISE, UTILISATEUR, Indice, _premier, _regex, enseigne, lire_toutes

CLIENT, PARTENAIRE, PRESTATAIRE, INVESTISSEUR, CONCURRENT = "CLIENT", "PARTENAIRE", "PRESTATAIRE", "INVESTISSEUR", "CONCURRENT"
CATEGORIES = {CLIENT: "Clients potentiels", PARTENAIRE: "Partenaires possibles", PRESTATAIRE: "Prestataires techniques",
              INVESTISSEUR: "Investisseurs et incubateurs", CONCURRENT: "Concurrents"}
FORTE, MOYENNE, FAIBLE = "forte", "moyenne", "faible"
ELEVEE = "élevée"
SEUILS = ((FORTE, 45), (MOYENNE, 25), (FAIBLE, 12))        # en dessous de 12 points : pas de recommandation
_RANG = {FORTE: 0, MOYENNE: 1, FAIBLE: 2, ELEVEE: 0}
# Une capacité déduite compte moins qu'une capacité déclarée. Aucune des deux n'est « vérifiée ».
POIDS_PREUVE = {CapaciteEntreprise.VERIFIEE: 1.0, CapaciteEntreprise.DECLAREE: 0.85, CapaciteEntreprise.DEDUITE: 0.4}
GENERALISTE = "généraliste : elle accompagne tout projet qui démarre, rien ne la relie à celui-ci en particulier"
IMPORTANCES = {3: 0.7, 2: 0.5, 1: 0.3}                      # besoin technique demandé une fois : obligatoire, important, facultatif
_LIBELLE_PREUVE = dict(CapaciteEntreprise.PREUVES)
IA_PRECISES = {"Machine learning", "Deep learning", "Traitement du langage naturel", "Vision par ordinateur", "Systèmes de recommandation"}
_LOGICIEL_SUR_MESURE = re.compile(r"\b(?:developpement (?:de )?logiciel|ingenierie logicielle|software development|developpement web|developpement mobile|conception de site)\b")
_IMAGERIE = "medical"
_VENDU = re.compile(r"\b(?:saa|api|logiciel|software|editeur|cloud)\b")


@dataclass
class Motif:
    projet: str                 # ce que dit le projet, avec l'endroit
    organisation: str           # ce que dit l'organisation, avec l'origine
    points: float
    explication: str
    preuve: str = CapaciteEntreprise.DECLAREE

    @property
    def niveau_preuve(self):
        return _LIBELLE_PREUVE[self.preuve]


@dataclass
class Recommandation:
    entreprise: Entreprise
    categorie: str
    motifs: list
    correspondances: list = field(default_factory=list)
    manques: list = field(default_factory=list)            # besoins du projet non couverts : signalés, jamais éliminatoires
    reserves: list = field(default_factory=list)           # ce qui limite la force ou reste à vérifier
    plafond: str = FORTE
    confiance: str = ""
    raisons_confiance: list = field(default_factory=list)

    @property
    def score(self):
        return round(sum(m.points for m in self.motifs))

    @property
    def force(self):
        force = next((f for f, seuil in SEUILS if self.score >= seuil), "")
        return force if not force or _RANG[force] >= _RANG[self.plafond] else self.plafond

    @property
    def identite(self):
        return qualite.identite(self.entreprise)

    @property
    def informations(self):
        return qualite.informations(self.entreprise, list(self.entreprise.capacites.all()), list(self.entreprise.sources.all()))

    @property
    def exigences(self):
        """Passages du projet qui justifient la relation, du plus décisif au moins décisif : [« BF-02 : « … » »]."""
        return list(dict.fromkeys(m.projet for m in sorted(self.motifs, key=lambda m: -m.points)))

    @property
    def raisons(self):
        """Les motifs en quelques lignes, du plus décisif au moins décisif : [{titre, valeurs, a_confirmer}]. « Même fonction : A » et « Même fonction : B » se suivent."""
        lignes = {}
        for m in sorted(self.motifs, key=lambda m: -m.points):
            titre, _, valeur = m.explication.rpartition(" : ")
            deduit = m.preuve == CapaciteEntreprise.DEDUITE
            cle = (titre, deduit) if titre else (valeur, deduit)
            valeurs = lignes.setdefault(cle, {"titre": titre, "valeurs": [], "a_confirmer": deduit})["valeurs"]
            if valeur not in valeurs:
                valeurs.append(valeur)
        return list(lignes.values())

    @property
    def motif_principal(self):
        return max(self.motifs, key=lambda m: m.points)

    @property
    def pourquoi(self):
        """Une phrase : ce qui la qualifie, et sur quelle partie du projet cela s'appuie."""
        decisifs = sorted(self.motifs, key=lambda m: -m.points)[:3]
        lieux = dict.fromkeys(e.split(" : «")[0] for e in self.exigences)
        return f"{' ; '.join(m.explication for m in decisifs)}. Appuyé sur : {', '.join(lieux)}."

    def limiter(self, plafond, raison):
        if _RANG[plafond] > _RANG[self.plafond]:
            self.plafond = plafond
        self.reserves.append(raison)


@dataclass
class Resultat:
    par_categorie: dict                                    # catégorie -> [Recommandation], de la meilleure à la moins bonne
    ecartees: list                                         # [(entreprise, catégorie, raison)] : utile pour comprendre une absence
    messages: list

    @property
    def generalistes(self):
        """Structures tunisiennes qui aident tout projet au démarrage : les mêmes partout, donc hors des recommandations."""
        return [e for e, _, raison in self.ecartees if raison == GENERALISTE]


class Projet:
    """Ce que le projet dit de lui-même : profil de l'étape 5, plus ses fonctions et les publics qu'il nomme."""

    def __init__(self, passages, analyse=None, corrections=None):
        self.passages = passages
        self.profil = ProfilProjet(analyse=analyse or pp.analyser(passages), corrections=corrections or {})
        lus = pp.lectures(passages)
        self._phrases = [(Indice(l.phrase, p.lieu), l.actuel) for p, phrases in lus for l in phrases]
        self.domaines = [d["code"] for d in self.profil.domaines if "code" in d]
        self.poids = defaultdict(lambda: corr.POIDS_AJOUT, {p.lieu: p.poids for p, _ in lus})      # par défaut : ajouté par l'utilisateur
        self.contredits = {c["libelle"] for c in self.profil.contradictions}
        self.fonctions = {c: i for c, (_, _, exp) in r.FONCTIONS.items() if (i := self.trouver(exp))}
        self._corriger_fonctions()
        self.publics = {e["code"]: Indice(e["preuves"][0]["extrait"], e["preuves"][0]["lieu"]) for e in self.profil.publics if e.get("etat")}
        self.publics_retires = {code for libelle, code in corr.codes("publics").items() if corr.etat(self.profil.corrections, libelle, ["publics"]) == corr.RETIRE}
        self.besoins = self._besoins()
        # « Tableau de bord » ne demande pas un spécialiste des données ; « pour les boutiques en ligne » ne demande pas une boutique
        self.besoins_generaux = r.OFFRES_GENERALES | {c["libelle"] for c in self.profil.competences if c["libelle"] == "Analyse de données" and c.get("origine") == pp.DEDUITE}
        self.besoins_generaux |= set() if "commerce" in self.domaines else {"Commerce en ligne"}
        self.besoins_techniques, self.techniques_generales = self._besoins_techniques()
        # Un mot de passe bien protégé n'en fait pas un projet de cybersécurité : le thème doit être nommé
        self.themes = {c["libelle"] for c in self.profil.competences if c["libelle"] != "Cybersécurité" or c.get("origine") != pp.DEDUITE}
        enseigne_, vend = {"cours_en_ligne", "formation"} & set(self.fonctions), {"vente_en_ligne", "place_de_marche", "panier_commandes"} & set(self.fonctions)
        reconnaitre = lambda vocabulaire: {c: i for c, (_, exp) in vocabulaire.items() if (i := self.trouver(exp))}
        self.matieres = reconnaitre(r.MATIERES) if enseigne_ else {}
        self.publics_cours = reconnaitre(r.PUBLICS_COURS) if enseigne_ else {}
        self.rayons = reconnaitre(r.RAYONS) if vend else {}
        self.gouvernorats = _gouvernorats(self._phrases)
        self.vision = {c: i for c, (_, exp) in vb.SPECIALITES_VISION.items() if (i := next((i for i, t in self._phrases if vb.regex(tuple(exp)).search(t)), None))}
        self.specialites = self._specialites()
        self.disciplines_techniques = {}
        for libelle, importance, preuve in self.besoins:
            code = "informatique" if libelle in IA_PRECISES or libelle == "Cybersécurité" else "electronique" if libelle == "Internet des objets" else None
            if code and importance >= 0.7:                  # seulement une technique au cœur du projet
                self.disciplines_techniques.setdefault(code, Indice(preuve["extrait"], preuve["lieu"]))
        self.discipline_du_domaine = {}
        for code in self.domaines[:1]:
            if code in ("sante", "agriculture", "energie_environnement"):
                d = self.profil.domaines[0]["preuves"][0]
                self.discipline_du_domaine[specialites.DISCIPLINE_DU_DOMAINE[code]] = Indice(d["extrait"], d["lieu"])

    def _specialites(self):
        """Disciplines que le projet enseigne ou dont il vise les étudiants : « étudiants en médecine », « computer science students »."""
        trouvees = {r.DISCIPLINE_DE_LA_MATIERE[m]: i for m, i in self.matieres.items() if m in r.DISCIPLINE_DE_LA_MATIERE}
        for code, (_, _, expressions) in specialites.DISCIPLINES.items():
            mots = "(?:" + "|".join(re.escape(e.rstrip("*")) + (r"\w*" if e.endswith("*") else "") for e in expressions) + ")"
            regex = re.compile(rf"\b(?:etudiant|eleve|enseignant|ecole|faculte|student|teacher|faculty) (?:en|de|d|of|in) (?:l |la )?{mots}\b|\b{mots} (?:student|teacher|school|facult\w*)\b")
            indice = next((i for i, t in self._phrases if regex.search(t)), None)
            if indice:
                trouvees.setdefault(code, indice)
        return trouvees

    def part(self, code):
        """Place d'un domaine dans le projet, de 0 à 1 (1 = domaine principal)."""
        poids = {d.get("code"): d.get("poids", 0) for d in self.profil.domaines}
        return poids.get(code, 0) / (poids.get(self.domaines[0]) or 1)

    def trouver(self, expressions):
        """Le passage le plus important du projet qui emploie une de ces expressions, sauf si la phrase l'exclut."""
        regex = _regex(tuple(expressions))
        return max((i for i, texte in self._phrases if pp._termes(regex, texte)), key=lambda i: self.poids[i.origine], default=None)

    def _corriger_fonctions(self):
        """Fonctions que l'utilisateur a retirées ou ajoutées."""
        codes = corr.codes("besoins")
        for libelle, c in self.profil.corrections.get("besoins", {}).items():
            code = codes.get(libelle)
            if c["etat"] == corr.RETIRE:
                self.fonctions.pop(code, None)
            elif code and code not in self.fonctions:
                preuve = next(e for e in self.profil.besoins if e["libelle"] == libelle)["preuves"][0]
                self.fonctions[code] = Indice(preuve["extrait"], preuve["lieu"])

    def viser(self, cible):
        """Le passage qui montre que le projet s'adresse à ce public ; ce que l'utilisateur a corrigé l'emporte."""
        if cible["public"] in self.publics_retires:
            return None
        return self.trouver(cible["expressions"]) or self.publics.get(cible["public"])

    def est_un(self, groupe):
        """Vrai si le projet est celui d'un seul établissement de ce groupe : le site d'une boutique ne s'adresse pas aux autres boutiques."""
        if {c["public"] for c in r.CLIENTELES if c["groupe"] == groupe} & set(self.publics):
            return False                                    # l'utilisateur a confirmé ce public
        noms = r.ETABLISSEMENTS.get(groupe)
        return bool(noms) and any(re.search(r.SITE_DE % noms, texte) for _, texte in self._phrases)

    def importance(self, fonction):
        """1 si la fonction est dans la description ou un besoin « must », moins si elle est secondaire."""
        poids = self.poids[self.fonctions[fonction].origine]
        return 1.0 if poids >= 3 else 0.5 if poids == 2 else 0.25

    def _besoins(self):
        """[(libellé, importance de 0 à 1, preuve)] : une compétence essentielle compte plus, l'IA en général moins que l'IA précise."""
        besoins, precise = [], any(c["libelle"] in IA_PRECISES for c in self.profil.competences)
        for e in (*self.profil.competences, *self.profil.technologies):
            importance = 1.0 if e.get("essentielle") else 0.7 if e.get("poids", 0) >= 3 else 0.4
            if e["libelle"] == "Intelligence artificielle" and precise:
                importance *= 0.6
            if e.get("origine") == pp.DEDUITE:
                importance *= 0.8                           # le projet ne nomme pas ce besoin : on l'a compris
            if not e.get("etat") and all(p["lieu"].endswith(pp.PLUS_TARD) for p in e["preuves"]):
                importance *= 0.5                           # envisagé pour plus tard : pas un besoin d'aujourd'hui
            if e["libelle"] == "Commerce en ligne" and "commerce" not in self.domaines:
                importance *= 0.4                           # « pour les boutiques en ligne » : ses clients, pas ce qu'il doit construire
            besoins.append((e["libelle"], importance, e["preuves"][0]))
        return sorted(besoins, key=lambda b: (-b[1], b[0]))

    def _besoins_techniques(self):
        """
        Pour les prestataires seulement : (besoins comme _besoins(), besoins trop généraux pour désigner un spécialiste).
        Un besoin demandé clairement (« payer la commande en ligne ») compte plein ; un besoin seulement suggéré compte moins, ou pas.
        """
        besoins, generaux = {libelle: (importance, preuve) for libelle, importance, preuve in self.besoins}, set(self.besoins_generaux)
        # Décisions de l'utilisateur : un besoin confirmé compte comme un besoin de la description, un besoin retiré ne compte plus
        decisions = {b: etat for b in vb.BESOINS if (etat := corr.etat(self.profil.corrections, b, ["competences", "besoins"]))}
        for e in self.profil.besoins:
            if e.get("etat") and e["libelle"] in vb.BESOINS and besoins.get(e["libelle"], (0,))[0] < IMPORTANCES[3]:
                besoins[e["libelle"]] = (IMPORTANCES[3], e["preuves"][0])
        for libelle in vb.BESOINS:
            if decisions.get(libelle) == corr.RETIRE:
                continue
            trouves = [i for i, texte in self._phrases if vb.demande(libelle, texte)]
            if trouves:
                meilleur = max(trouves, key=lambda i: self.poids[i.origine])
                poids = sum(self.poids[lieu] for lieu in {i.origine for i in trouves})
                importance = 1.0 if poids >= pp.SEUIL_ESSENTIELLE else IMPORTANCES.get(self.poids[meilleur.origine], 0.7)
                if meilleur.origine.endswith(pp.PLUS_TARD):
                    importance = 0.2
                if libelle == "Commerce en ligne" and "commerce" not in self.domaines:
                    importance *= 0.4
                if importance >= besoins.get(libelle, (0,))[0]:
                    besoins[libelle] = (importance, {"lieu": meilleur.origine, "extrait": pp._extrait(meilleur.texte)})
                if libelle == "Analyse de données":
                    generaux.discard(libelle)
            elif libelle in ("Cybersécurité", "Messagerie et notifications") and libelle not in decisions:
                generaux.add(libelle)                       # mot de passe protégé, notification : toute équipe sait le faire
        for libelle in self.contredits & set(besoins):      # demandé ici, exclu là : on le signale, on n'en fait pas un besoin sûr
            besoins[libelle] = (besoins[libelle][0] * 0.5, besoins[libelle][1])
        return sorted(((l, i, p) for l, (i, p) in besoins.items()), key=lambda b: (-b[1], b[0])), generaux

    def domaine(self, code):
        """(poids, citation) : le domaine principal compte plein, un domaine secondaire compte moins."""
        rang = self.domaines.index(code)
        d = next(d for d in self.profil.domaines if d.get("code") == code)
        return (1.0 if rang == 0 else 0.6), citer(Indice(d["preuves"][0]["extrait"], d["preuves"][0]["lieu"]))


def _facteur(preuve):
    """Une déclaration compte plein, une déduction environ la moitié."""
    return POIDS_PREUVE[preuve] / POIDS_PREUVE[CapaciteEntreprise.DECLAREE]


def citer(indice):
    return f"{indice.origine} : « {pp._extrait(indice.texte.strip())} »"


def _citer_besoin(preuve):
    return f"{preuve['lieu']} : « {preuve['extrait']} »"


def _citer_capacite(c):
    texte = f"« {pp._extrait(c.extrait)} »" if c.extrait else f"« {c.libelle} »"
    return f"Capacité {c.libelle} ({c.get_preuve_display().lower()}) : {texte}"


# ---------------------------------------------------------------- Les cinq stratégies
# Chacune renvoie (Recommandation ou None, raison d'un refus)
VENTES = {"vente_en_ligne", "place_de_marche", "panier_commandes"}
COURS = {"cours_en_ligne", "formation"}


def _equivalente(fonction, org):
    """La même fonction chez l'organisation, ou une fonction voisine (cours en ligne et formation)."""
    if fonction in org.fonctions:
        return fonction
    return next((f for groupe in r.FONCTIONS_VOISINES if fonction in groupe for f in sorted(groupe) if f in org.fonctions), None)


def _comparer_contenu(rec, du_projet, de_l_organisation, vocabulaire, quoi, points):
    """Ajoute un motif si les deux contenus se recoupent. Renvoie faux s'ils sont connus et différents."""
    communs = [c for c in du_projet if c in de_l_organisation]
    if communs:
        indice = de_l_organisation[communs[0]]
        rec.motifs.append(Motif(citer(du_projet[communs[0]]), citer(indice), points * _facteur(indice.preuve), f"{quoi} : {vocabulaire[communs[0]][0]}", indice.preuve))
    return bool(communs) or not du_projet or not de_l_organisation


def _concurrent(projet, org):
    if org.nature not in ("ENTREPRISE", ""):
        return None, ""
    communes = {}
    for f in projet.fonctions:
        domaine, siennes = r.FONCTIONS[f][0], _equivalente(f, org)
        if siennes and projet.importance(f) >= 0.5 and (not domaine or domaine in projet.domaines or not projet.domaines):
            communes[f] = siennes                           # une fonction accessoire du projet ne fait pas un concurrent
    if not communes:
        return None, ""
    precises = [f for f in communes if not r.FONCTIONS[f][0]]
    if not {EDITEUR, OPERATEUR} & set(org.roles) and not COURS & set(communes) and (not precises or UTILISATEUR in org.roles):
        return None, "ne propose pas de produit comparable"
    rec = Recommandation(org.entreprise, CONCURRENT, [], [r.FONCTIONS[f][1] for f in communes])

    # Enseigner ne suffit pas : enseigner la même chose, au même public
    if COURS & set(communes):
        matieres = org.reconnaitre(r.MATIERES)
        if not _comparer_contenu(rec, projet.matieres, matieres, r.MATIERES, "Même matière enseignée", 15):
            return None, f"enseigne autre chose ({', '.join(r.MATIERES[m][0] for m in matieres)})"
        if not projet.matieres or not matieres:
            rec.limiter(FAIBLE, "Même type de plateforme, mais rien ne montre qu'elle enseigne la même matière.")
        if not _comparer_contenu(rec, projet.publics_cours, org.reconnaitre(r.PUBLICS_COURS), r.PUBLICS_COURS, "Même public", 5):
            rec.limiter(FAIBLE, "Elle s'adresse à un autre public.")
        if communes.get("cours_en_ligne") == "formation":
            rec.limiter(MOYENNE, "Organisme de formation : sa fiche ne dit pas si ses cours sont en ligne.")
    # Vendre en ligne ne suffit pas : vendre la même chose
    if VENTES & set(communes):
        rayons = org.reconnaitre(r.RAYONS)
        if not _comparer_contenu(rec, projet.rayons, rayons, r.RAYONS, "Mêmes produits vendus", 10):
            return None, f"vend autre chose ({', '.join(r.RAYONS[x][0] for x in rayons)})"
        if set(communes) <= VENTES and not (projet.rayons and rayons):
            rec.limiter(FAIBLE if rayons or len(communes) == 1 else MOYENNE, "Rien ne montre qu'elle vende les mêmes produits.")
    ailleurs = [] if precises else _autres_marches(projet, org, fonctions=True)
    if ailleurs and set(communes) <= VENTES:
        return None, "vend en ligne, mais sur un autre marché"

    for code in projet.domaines:
        if code in org.domaines and any(r.FONCTIONS[f][0] == code for f in communes):
            poids, citation = projet.domaine(code)
            marche = org.domaines[code]
            rec.motifs.append(Motif(citation, citer(marche), 15 * poids * _facteur(marche.preuve), f"Même marché : {v.DOMAINES[code][0]}", marche.preuve))
    for f in sorted(communes, key=lambda f: -projet.importance(f))[:4]:
        domaine, indice = r.FONCTIONS[f][0], org.fonctions[communes[f]]
        poids = projet.domaine(domaine)[0] if domaine in projet.domaines else 1.0
        # Une fonction sans domaine (« garde d'animaux ») désigne à elle seule le marché
        rec.motifs.append(Motif(citer(projet.fonctions[f]), citer(indice), (15 if domaine else 30) * poids * projet.importance(f) * _facteur(indice.preuve),
                                f"Même fonction : {r.FONCTIONS[f][1]}", indice.preuve))
    # Compétence rare en commun (langage naturel, vision…) : les produits se ressemblent aussi par leur technique
    for libelle, importance, preuve in projet.besoins:
        if (libelle in IA_PRECISES or libelle == "Intelligence artificielle") and libelle in org.fournit:
            c = min(org.fournit[libelle], key=lambda c: -POIDS_PREUVE[c.preuve])
            rec.motifs.append(Motif(_citer_besoin(preuve), _citer_capacite(c), 8 * importance * POIDS_PREUVE[c.preuve], f"Technique commune : {libelle}", c.preuve))
    if len(communes) == 1:
        rec.limiter(MOYENNE, "Une seule fonction commune est connue.")
    if org.entreprise.description and all(org.fonctions[f].origine == "Extrait de la source" for f in communes.values()):
        rec.limiter(FAIBLE, "Fonction relevée sur son site ; sa description parle d'une autre activité.")
    if ailleurs:
        rec.limiter(FAIBLE, f"Son offre porte aussi ou surtout sur un autre marché ({', '.join(ailleurs)}).")
    rec.manques = [r.FONCTIONS[f][1] for f in projet.fonctions if f not in communes and r.FONCTIONS[f][0] in projet.domaines]
    return rec, ""


def _autres_marches(projet, org, fonctions=False, strict=False):
    """Marchés propres à l'organisation et absents du projet. « Commerce » et « gestion » sont des moyens, pas des marchés."""
    if not strict and set(projet.domaines) & set(org.domaines) - {"commerce", "gestion_entreprise"}:
        return []
    marches = dict.fromkeys([*org.domaines, *(r.FONCTIONS[f][0] for f in org.fonctions if fonctions)])
    return [v.DOMAINES[c][0] for c in marches if c and c not in projet.domaines and c not in ("commerce", "gestion_entreprise", "media_social", "public")]


def _client(projet, org):
    motifs, refus = [], ""
    for cible in r.CLIENTELES:
        if cible["role"] != "client" or cible["groupe"] not in org.groupes or not set(cible["domaines"]) & set(projet.domaines):
            continue
        cite = projet.viser(cible)
        if cite and projet.est_un(cible["groupe"]):
            refus = "le projet est celui d'un seul établissement de ce type : il ne s'adresse pas à ses confrères"
        elif cite:
            motifs.append(Motif(citer(cite), citer(org.groupes[cible["groupe"]]), 32, f"Public visé par le projet : {cible['libelle']}"))
    if not motifs:
        return None, refus
    rec = Recommandation(org.entreprise, CLIENT, motifs)
    if "enseignement" in org.groupes:
        refus = _comparer_specialite(rec, projet.specialites, org, 10)
        if refus:
            return None, refus
        cite = projet.trouver(["universit*", "etudiant", "student", "enseignement superieur", "higher education"])
        if cite:
            motifs.append(Motif(citer(cite), citer(org.groupes["enseignement"]), 5, "Le projet vise l'enseignement supérieur"))
        else:
            rec.limiter(FAIBLE, "Établissement d'enseignement supérieur, alors que le projet ne mentionne que l'école.")
    if org.entreprise.pays != "TN":
        rec.limiter(FAIBLE, "Basée à l'étranger : rien ne montre qu'elle soit accessible au projet.")
    rec.limiter(MOYENNE, "Elle correspond au public visé, mais rien dans sa fiche ne montre qu'elle cherche une telle solution.")
    rec.manques = ["Besoin réel, équipement actuel et personne à contacter : inconnus."]
    return rec, ""


def _comparer_specialite(rec, demandees, org, points):
    """Ajoute la spécialité commune. Renvoie la raison d'un refus si l'établissement est connu pour autre chose."""
    if not demandees:
        return ""
    communes = [c for c in demandees if c in org.disciplines]
    if communes:
        code = max(communes, key=lambda c: org.disciplines[c][1])
        indice, note = org.disciplines[code]
        rec.motifs.append(Motif(citer(demandees[code]), citer(indice), points * note, f"Spécialité utile au projet : {specialites.DISCIPLINES[code][0]}", indice.preuve))
        rec.correspondances.append(specialites.DISCIPLINES[code][0])
        return ""
    voulues = ", ".join(specialites.DISCIPLINES[c][0] for c in demandees)
    if org.disciplines:
        return f"spécialité connue différente ({', '.join(specialites.DISCIPLINES[c][0] for c in org.disciplines)}) ; le projet concerne : {voulues}"
    rec.limiter(FAIBLE, f"Rien ne montre qu'elle enseigne ou étudie : {voulues}.")
    return ""


def _etablissement_partenaire(projet, org):
    """Une école donne accès à des étudiants, ou travaille sur le sujet du projet. Chaque école est jugée sur ce qu'on sait d'elle."""
    rec = Recommandation(org.entreprise, PARTENAIRE, [])
    cible = next(c for c in r.CLIENTELES if c["groupe"] == "enseignement" and c["role"] == "partenaire")
    # Un logiciel de gestion scolaire a l'école pour cliente ; un cours de médecine a ses étudiants pour public
    acces = None if set(cible["sauf_domaines"]) & set(projet.domaines) and not projet.specialites else projet.viser(cible)
    # Étudiants d'une filière nommée par le projet ; sinon, la recherche utile à sa technique ou à son domaine
    demandees = projet.specialites or {**(projet.disciplines_techniques if acces else {}), **projet.discipline_du_domaine}
    if acces:
        rec.motifs.append(Motif(citer(acces), citer(org.groupes["enseignement"]), 20, f"Le projet vise {cible['libelle']} : {cible['apport']}"))
        refus = _comparer_specialite(rec, demandees, org, 25)
        if refus and projet.specialites:
            return None, refus
        if len(rec.motifs) == 1:
            rec.limiter(FAIBLE, "Elle a des étudiants, comme tout établissement ; rien ne la relie davantage à ce projet.")
    else:
        if not set(projet.discipline_du_domaine) & set(org.disciplines):
            return None, ""
        _comparer_specialite(rec, projet.discipline_du_domaine, org, 28)
        if all(m.preuve == CapaciteEntreprise.DEDUITE for m in rec.motifs):
            rec.limiter(FAIBLE, "Seules ses publications la relient au domaine du projet.")
        if not projet.disciplines_techniques:
            rec.limiter(FAIBLE, "Le projet ne comporte pas de partie technique qui demande de la recherche.")
    rec.limiter(MOYENNE if org.entreprise.pays == "TN" else FAIBLE, "Aucun programme de coopération n'est connu.")
    return rec, ""


def _partenaire(projet, org):
    if org.nature == "ENSEIGNEMENT":
        return _etablissement_partenaire(projet, org)
    rec = Recommandation(org.entreprise, PARTENAIRE, [])
    for cible in r.CLIENTELES:
        if cible["role"] != "partenaire" or cible["groupe"] not in org.groupes or not set(cible["domaines"] or ()) & set(projet.domaines):
            continue
        cite = projet.viser(cible)
        if cite:
            rec.motifs.append(Motif(citer(cite), citer(org.groupes[cible["groupe"]]), 30, f"Le projet vise {cible['libelle']} : {cible['apport']}"))
            rec.limiter(FAIBLE, "Le lien vient de sa nature ; aucun programme de coopération n'est connu.")
    if org.nature in ("ENTREPRISE", "") and {EDITEUR, OPERATEUR, REALISE} & set(org.roles) or "formation" in org.fonctions and org.nature in ("ENTREPRISE", ""):
        for code in projet.domaines:
            for fonction, apport in r.COMPLEMENTS.get(code, {}).items():
                if fonction not in org.fonctions or fonction in projet.fonctions and projet.importance(fonction) >= 0.5 and fonction not in ("livraison", "formation"):
                    continue                                # le projet le fait déjà : ce serait un concurrent
                matieres = set(org.reconnaitre(r.MATIERES)) if fonction in COURS else set()
                if matieres and code != "education" and not matieres & r.MATIERES_PROFESSIONNELLES:
                    continue                                # des cours de langue pour enfants ne comblent pas les lacunes d'un candidat
                indice = org.fonctions[fonction]
                poids, citation = projet.domaine(code)
                cite = projet.trouver(r.EXPRESSIONS_BESOIN.get(fonction, r.FONCTIONS[fonction][2]))
                facteur = poids * _facteur(indice.preuve)
                rec.motifs.append(Motif(citer(cite) if cite else citation, citer(indice), (45 if cite else 26) * facteur,
                                        f"Fonction complémentaire ({r.FONCTIONS[fonction][1].lower()}) : {apport}", indice.preuve))
                rec.correspondances.append(r.FONCTIONS[fonction][1])
                if fonction in COURS:
                    utiles = matieres & r.MATIERES_PROFESSIONNELLES
                    rec.limiter(MOYENNE if utiles and code != "education" else FAIBLE, "Le contenu de ses cours n'est pas comparable aux besoins du projet."
                                if not utiles or code == "education" else r.CONTENU_A_COMPARER["cours_en_ligne"])
                if not cite:
                    rec.manques.append(f"Le projet ne mentionne pas ce besoin ({r.FONCTIONS[fonction][1].lower()}).")
        if rec.manques and len(rec.manques) == len(rec.correspondances):
            rec.limiter(FAIBLE, "Complémentarité possible, mais le projet ne l'exprime pas.")
        # Livrer est justement le marché d'un livreur ; mais une place de marché de séjours n'a rien à livrer
        naturels = {v.DOMAINES[d][0] for d, libelle, _ in r.FONCTIONS.values() if libelle in rec.correspondances}
        if rec.correspondances and (ailleurs := [m for m in _autres_marches(projet, org, strict=True) if m not in naturels]):
            rec.limiter(FAIBLE, f"Son offre vise un autre marché ({', '.join(ailleurs)}).")
    return (rec if rec.motifs else None), ""


def _prestataire(projet, org):
    """Au moins un de ses services doit répondre à un besoin PRÉCIS du projet : « développement web » ne suffit pas."""
    if org.nature not in ("ENTREPRISE", "") or not projet.besoins_techniques:
        return None, ""
    generaux = projet.techniques_generales
    couverts = {}
    for libelle, importance, preuve in projet.besoins_techniques:
        for propose, capacites in org.services.items():
            lien = comparer(libelle, propose)
            note = 1.0 if propose == libelle else NOTES_CORRESPONDANCE[LIEE] if lien == LIEE else 0
            for c in capacites if note else ():
                points = 30 * importance * note * POIDS_PREUVE[c.preuve]
                if libelle not in couverts or points > couverts[libelle][0]:
                    couverts[libelle] = (points, c, preuve, note)
    # Même nom de compétence, autre métier : lire des textes arabes n'est pas lire des radiographies
    autre_vision, vision = "", {}
    if "Vision par ordinateur" in couverts and projet.vision:
        vision = {c for c, (_, exp) in vb.SPECIALITES_VISION.items() if any(vb.regex(tuple(exp)).search(normaliser(i.texte)) for i in org.indices)}
        if vision and not vision & set(projet.vision):
            noms = lambda codes: ", ".join(vb.SPECIALITES_VISION[c][0] for c in sorted(codes))
            autre_vision = f"sa vision par ordinateur porte sur : {noms(vision)} ; le projet demande : {noms(projet.vision)}"
            del couverts["Vision par ordinateur"]
            if not set(couverts) - generaux:
                return None, autre_vision
    realise, vend = REALISE in org.roles, EDITEUR in org.roles
    sur_mesure = next((i for i in org.indices if realise and i.preuve != CapaciteEntreprise.DEDUITE and i.origine != "Secteur"
                       and not enseigne(normaliser(i.texte)) and _LOGICIEL_SUR_MESURE.search(normaliser(i.texte))), None)
    if not set(couverts) - generaux:
        generales = sorted(couverts) or (["logiciels sur mesure"] if sur_mesure else [])
        return None, f"offre générale ({', '.join(generales)}) : aucun service connu ne répond à un besoin précis du projet" if generales else ""
    texte = normaliser(" ".join(i.texte for i in org.indices))
    if not realise:
        coeur = {r.COEUR.get(d) for d in projet.domaines[:1]}
        for libelle in list(couverts):
            if libelle == "Commerce en ligne" and org.exploite:
                refus = "exploite une place de marché : ce n'est pas un prestataire e-commerce"
            elif libelle in coeur:
                refus = "vend un produit équivalent à celui du projet : concurrent, pas prestataire"
            elif libelle == "Moteur de recherche" and not couverts[libelle][1].extrait:
                refus = "exploite un moteur de recherche grand public ; rien ne dit qu'elle le vend comme composant"
            else:
                continue
            del couverts[libelle]
        if not set(couverts) - generaux:
            return None, refus
    if org.exploite and not realise and not _VENDU.search(texte):
        return None, "exploite une plateforme pour ses utilisateurs ; rien ne dit qu'elle vend cette technologie"
    # Une banque dont le site cite « une plateforme » reste une banque
    if not realise and UTILISATEUR in org.roles and (not vend or org.roles[EDITEUR].preuve == CapaciteEntreprise.DEDUITE):
        return None, "utilise cette technologie dans son métier ; elle ne la vend pas"
    if not realise and not vend:
        roles = [k for k in (UTILISATEUR, FABRICANT) if k in org.roles]
        return None, "utilise ou fabrique autre chose ; elle ne vend pas cette technologie" if roles else "rôle inconnu : la fiche ne dit pas si elle vend cette technologie"

    rec = Recommandation(org.entreprise, PRESTATAIRE, [])
    ailleurs, enfermees, specialiste, acquis = _autres_marches(projet, org), 0, False, 0
    marche_propre = set(org.domaines) - {"gestion_entreprise", "media_social", "public"}
    autonomes = {**r.PRODUITS_AUTONOMES, **vb.PRODUITS_AUTONOMES}
    for libelle, (points, c, preuve, note) in sorted(couverts.items(), key=lambda x: (-x[1][0], x[0])):
        explication = f"Besoin couvert : {libelle}" + (f" (compétence voisine : {c.libelle})" if note < 1 else "")
        metier = org.metier(libelle, vb.METIERS_DECRITS)
        autonome = libelle in autonomes and (metier or autonomes[libelle] in org.domaines) or libelle in vb.SAVOIR_FAIRE and metier and not marche_propre
        if not realise and marche_propre and not autonome:
            points, enfermees = points * 0.4, enfermees + 1  # l'IA d'un logiciel agricole ne s'achète pas séparément
            explication += " ; intégré à son propre produit"
        if libelle in generaux:
            points, explication = points * 0.3, explication + " (offre générale)"
        else:
            acquis += points
        rec.motifs.append(Motif(_citer_besoin(preuve), _citer_capacite(c), points, explication, c.preuve))
        rec.correspondances.append(libelle)
        proches = {x.libelle for x in org.services.get(libelle, []) if x.preuve != CapaciteEntreprise.DEDUITE}
        if autonome and not realise and c.preuve != CapaciteEntreprise.DEDUITE:
            specialiste = specialiste or metier or len(proches) > 1
            if metier:
                rec.motifs.append(Motif(_citer_besoin(preuve), citer(next(i for i in org.indices if i.origine in (*PRESENTATIONS, "Secteur"))), 10, "C'est son activité principale"))
            if len(proches) > 1:
                rec.motifs.append(Motif(_citer_besoin(preuve), ", ".join(sorted(proches)), 10, "Plusieurs offres pour ce même besoin"))
    declarees = [m for m in rec.motifs if m.preuve != CapaciteEntreprise.DEDUITE]
    premier = _citer_besoin(max((x for x in couverts.items() if x[0] not in generaux), key=lambda x: x[1][0])[1][2])
    # Travailler sur commande renforce une correspondance précise ; cela n'en crée pas une
    renfort = min(10, acquis * 0.7)
    if realise:
        rec.motifs.append(Motif(premier, citer(org.roles[REALISE]), renfort, "Travaille sur commande pour ses clients", org.roles[REALISE].preuve))
        # Une même ligne relevée sur son site ne compte pas deux fois
        if sur_mesure and (sur_mesure.origine in PRESENTATIONS or sur_mesure.texte != org.roles[REALISE].texte):
            rec.motifs.append(Motif(premier, citer(sur_mesure), renfort, "Réalise des logiciels sur mesure", sur_mesure.preuve))
    if {x for x in couverts if x not in generaux} <= projet.contredits:
        rec.limiter(FAIBLE, "Le projet demande ce besoin à un endroit et l'exclut à un autre : à préciser.")
    if all(couverts[x][2]["lieu"].endswith(pp.PLUS_TARD) for x in couverts if x not in generaux):
        rec.limiter(FAIBLE, "Le projet envisage ce besoin pour plus tard : ce n'est pas un besoin actuel.")
    if realise and org.roles[REALISE].origine not in (*PRESENTATIONS, "Secteur"):
        rec.limiter(MOYENNE, "Services relevés sur son site ; sa description parle d'une autre activité.")
        # « Analyse de données » dans un menu, sans un mot de plus, ne montre pas qu'elle sait le faire
        if not any(_decrite(c) for x, (_, c, _, _) in couverts.items() if x not in generaux and c.preuve != CapaciteEntreprise.DEDUITE):
            rec.limiter(FAIBLE, "Son site cite ce service sans le décrire.")
    if autre_vision:
        rec.limiter(FAIBLE, autre_vision[0].upper() + autre_vision[1:] + ".")
    elif "Vision par ordinateur" in couverts and _IMAGERIE in projet.vision and _IMAGERIE not in vision:
        rec.limiter(MOYENNE, "Rien ne montre une expérience de l'imagerie médicale : à vérifier.")
    # « Solutions IA » dans une liste de services ne dit pas qu'elle sait recommander, lire un texte ou une image
    precises = [c for x, (_, c, _, _) in couverts.items() if x not in generaux]
    if all(c.libelle_normalise == CapaciteEntreprise.cle("Intelligence artificielle") for c in precises) and not org.metier("Intelligence artificielle"):
        rec.limiter(FAIBLE, "Elle cite l'intelligence artificielle parmi d'autres services, sans préciser ce qu'elle sait faire.")
    if not declarees:
        rec.limiter(FAIBLE if len(couverts) == 1 else MOYENNE, "Capacités seulement déduites : à confirmer auprès de l'organisation.")
    importances = {b[0]: b[1] for b in projet.besoins_techniques}
    if max((importances[x] for x, (_, c, _, _) in couverts.items() if c.preuve != CapaciteEntreprise.DEDUITE and x not in generaux), default=0) < 0.8:
        rec.limiter(MOYENNE, "Aucun besoin essentiel du projet n'est couvert par une capacité déclarée.")
    if realise and {r.COEUR.get(d) for d in projet.domaines[:1]} & {x for x in couverts if x in ("Gestion scolaire", "Gestion comptable et financière")}:
        rec.limiter(MOYENNE, "Elle vend déjà un produit proche de celui du projet : possible concurrent.")
    if enfermees == len(couverts):
        rec.limiter(FAIBLE, "La technologie fait partie de son produit ; rien ne dit qu'elle la vend séparément.")
    elif ailleurs and not realise and not specialiste:
        rec.limiter(MOYENNE, f"Son offre vise d'abord un autre marché ({', '.join(ailleurs)}).")
    rec.manques = [b[0] for b in projet.besoins_techniques if b[0] not in couverts]
    return rec, ""


def _decrite(capacite):
    """Faux si la source ne donne qu'un intitulé (« Solution IoT »), sans dire ce que l'organisation fait."""
    return len(normaliser(capacite.extrait).split()) > 4


def _meme_produit(projet, prestataire, concurrent):
    """Vrai si ce qu'elle fournirait est le sujet même du projet : elle le vend déjà à ses propres clients."""
    if concurrent.force == FAIBLE:
        return False
    importances = {b[0]: b[1] for b in projet.besoins_techniques}
    precis = [x for x in prestataire.correspondances if x not in projet.techniques_generales]
    return concurrent.force == FORTE or max((importances[x] for x in precis), default=0) >= 1


# « services » et « industrie » ne désignent pas le numérique ; « TIC » et « entreprises technologiques », si
_NUMERIQUE = re.compile(r"\b(?:tic|technologie de l information|nouvelle technologie|entreprise technologique|pme technologique|technolog\w+ (?:startup|incubator|support)|"
                        r"innovation digitale|digital\w*|startup tunisia|techspace)\b")
_TOUS_SECTEURS = re.compile(r"\b(?:tou secteur|tous secteur|tout secteur|fond generaliste)\b")
_DEBUT = re.compile(r"\b(?:amorcage|capital creation|incubat\w*|accelerat\w*|early stage|startup|start up|project idea|project leader|jeune entreprise|creation)\b")
_RISQUE = re.compile(r"\b(?:capital risque|venture capital)\b")
_REGIONAL = re.compile(r"\b(?:sicar regionale|gouvernorat|southern region|tataouine|centre ouest|nord ouest)\b")
THEMES_INVESTIS = {"Intelligence artificielle", "Cybersécurité", "Internet des objets"}
_EXCLUT = re.compile(r"\b(?:sauf|hor)\s+(.{0,60})")


def _gouvernorats(textes):
    """{gouvernorat: Indice} ; « Centre-Ouest » désigne Kairouan, Kasserine et Sidi Bouzid."""
    trouves = {}
    for indice, texte in textes:
        cites = [g for g in r.GOUVERNORATS if re.search(rf"\b{g}\b", texte)]
        for zone, membres in r.ZONES.items():
            cites += membres if re.search(rf"\b{zone}\b", texte) else []
        for g in cites:
            trouves.setdefault(g, indice)
    return trouves


def _investisseur(projet, org):
    """Il faut une raison propre à CE projet : son secteur, son thème, sa région ou son impact. « Finance les startups » vaut pour tous."""
    if org.nature not in ("INVESTISSEUR", "INCUBATEUR") or not (projet.besoins or projet.domaines):
        return None, ""
    lus = [(i, normaliser(i.texte)) for i in org.indices if i.origine != "Secteur"]
    descriptions = [(i, t) for i, t in lus if i.origine in PRESENTATIONS]
    trouver = lambda regex, ou=lus: next((i for i, t in ou if regex.search(t)), None)
    exclu = next((m.group(1) for _, t in lus if (m := _EXCLUT.search(t))), "")
    # « tous secteurs sauf commerce » : le domaine principal du projet est refusé
    if exclu and projet.domaines and _regex((*v.DOMAINES[projet.domaines[0]][1], *r.SECTEURS_INVESTIS.get(projet.domaines[0], []))).search(exclu):
        return None, "exclut le secteur du projet"
    rec = Recommandation(org.entreprise, INVESTISSEUR, [])
    # 1. Région : un fonds régional ne finance que dans sa zone
    if trouver(_REGIONAL):
        zones = _gouvernorats([(i, t) for i, t in descriptions if _REGIONAL.search(t)])
        commun = next((g for g in projet.gouvernorats if g in zones), None)
        if not commun:
            return None, "fonds régional : le projet n'indique pas qu'il se trouve dans sa zone"
        rec.motifs.append(Motif(citer(projet.gouvernorats[commun]), citer(zones[commun]), 25, "Même région"))
        rec.correspondances.append("Région")
    # 2. Secteur du projet ; un domaine secondaire ne compte que s'il pèse vraiment dans le projet
    for rang, code in enumerate(projet.domaines[:2]):
        indice = trouver(_regex(tuple(r.SECTEURS_INVESTIS.get(code, v.DOMAINES[code][1]))), descriptions)
        if indice and (rang == 0 or projet.part(code) >= 0.5):
            poids, citation = projet.domaine(code)
            rec.motifs.append(Motif(citation, citer(indice), 22 * poids, f"Finance ou accompagne ce secteur : {v.DOMAINES[code][0]}"))
            rec.correspondances.append(v.DOMAINES[code][0])
    # 3. Thème technique, s'il est au cœur du projet
    for libelle, regex, _ in _motifs():
        cite = next((b for b in projet.besoins if libelle in THEMES_INVESTIS and b[0] in projet.themes and b[1] >= 0.8 and (b[0] == libelle or libelle == "Intelligence artificielle" and b[0] in IA_PRECISES)), None)
        indice = cite and trouver(regex, descriptions)
        if indice:
            rec.motifs.append(Motif(_citer_besoin(cite[2]), citer(indice), 15, f"Thème recherché : {libelle}"))
            rec.correspondances.append(libelle)
    # 4. Impact social ou environnemental, si le projet le revendique
    impact = projet.trouver(r.IMPACT)
    if impact and (indice := trouver(_regex(tuple(r.IMPACT)), descriptions)):
        rec.motifs.append(Motif(citer(impact), citer(indice), 22, "Soutient les projets à impact"))
        rec.correspondances.append("Impact")
    numerique, debut, risque = trouver(_NUMERIQUE), trouver(_DEBUT), trouver(_RISQUE)
    if org.nature == "INCUBATEUR":                          # accompagner des projets qui démarrent est sa raison d'être
        debut = debut or Indice(org.entreprise.get_type_organisation_display(), "Type d'organisation")
    if not rec.motifs:
        if org.entreprise.pays == "TN" and debut and (numerique or trouver(_TOUS_SECTEURS) or org.nature == "INCUBATEUR"):
            return None, GENERALISTE
        return None, "aucun intérêt connu pour le secteur, le thème ou la région du projet"
    precis = rec.motifs[0].projet
    if numerique and projet.besoins:
        rec.motifs.append(Motif(_citer_besoin(projet.besoins[0][2]), citer(numerique), 8, "S'intéresse aussi aux entreprises technologiques"))
    # 5. Stade : on rédige encore les besoins, le projet commence
    if debut:
        rec.motifs.append(Motif(precis, citer(debut), 20, "Intervient au démarrage ; le projet en est à la définition de ses besoins"))
    elif risque:
        rec.motifs.append(Motif(precis, citer(risque), 8, "Prend des participations risquées (capital-risque)"))
        rec.limiter(MOYENNE, "Capital-risque : rien ne dit qu'elle finance un projet qui n'a pas encore de produit.")
    else:
        rec.limiter(FAIBLE, "Aucun soutien au démarrage n'est connu ; elle semble viser des entreprises établies.")
    if org.entreprise.pays != "TN":
        rec.reserves.append("Basée à l'étranger : vérifier qu'elle accepte des projets de votre pays.")
    rec.manques = ["Montant recherché et équipe du projet : non indiqués."]
    return rec, ""


# ---------------------------------------------------------------- Confiance dans les données
def _confiance(rec, org):
    """Ce qu'on sait de l'organisation. « Élevée » ne veut pas dire que ses déclarations ont été vérifiées."""
    e, contre, pour = org.entreprise, [], []
    decisifs = [m.preuve for m in rec.motifs if m.points >= 8] or [m.preuve for m in rec.motifs]
    graves = 0
    if e.statut_verification == Entreprise.VERIFIEE:
        pour.append("identité vérifiée")
    elif e.statut_verification == Entreprise.ANCIENNE:
        contre, graves = [*contre, "données anciennes"], graves + 1
    else:
        contre.append("identité non vérifiée")
    etudes = any(i.preuve != CapaciteEntreprise.DEDUITE for i, _ in org.disciplines.values())
    if org.renseignee or etudes:
        pour.append("spécialité connue par son nom ou ses programmes" if etudes else "activité décrite")
    elif org.disciplines and rec.correspondances:
        contre.append("spécialité déduite de ses publications")
    else:
        contre, graves = [*contre, "activité presque pas décrite"], graves + 1
    if all(p == CapaciteEntreprise.DEDUITE for p in decisifs) and not org.disciplines:
        contre, graves = [*contre, "lien fondé seulement sur des déductions"], graves + 1
    elif CapaciteEntreprise.DEDUITE in decisifs:
        contre.append("une partie du lien est déduite")
    if e.type_organisation == "ENSEIGNEMENT" and not rec.correspondances:
        contre, graves = [*contre, "aucun lien connu entre sa spécialité et le projet"], graves + 1
    if e.site_signale:
        contre, graves = [*contre, "site web repris par un tiers"], graves + 1
    if any("sa description parle d'une autre activité" in x for x in rec.reserves):
        contre.append("activité de service absente de sa description")
    niveau = FAIBLE if graves or len(contre) >= 3 else MOYENNE if contre else ELEVEE
    if CapaciteEntreprise.VERIFIEE not in decisifs:
        pour.append("déclarations de l'organisation ou de l'annuaire, non vérifiées une par une")
    return niveau, [*contre, *pour]


# ---------------------------------------------------------------- Point d'entrée
def evaluer(projet, organisations):
    """Resultat pour un Projet et des Organisation déjà lues. Ne touche pas à la base."""
    messages, ecartees, par_categorie = pp.manques(projet.profil), [], defaultdict(list)
    if not projet.profil.suffisant:
        return Resultat({c: [] for c in CATEGORIES}, [], ["Projet trop vague, ou écrit avec des mots que l'analyse ne connaît pas : aucune organisation n'est proposée. Précisez ce que le projet doit faire.", *messages])
    for org in organisations:
        (concurrent, refus_con), (client, refus_cli), (partenaire, refus_par) = _concurrent(projet, org), _client(projet, org), _partenaire(projet, org)
        (prestataire, refus_pre), (investisseur, refus_inv) = _prestataire(projet, org), _investisseur(projet, org)
        if partenaire and client and not partenaire.correspondances:
            ecartees.append((org.entreprise, PARTENAIRE, "aucune preuve distincte de la relation client"))
            partenaire = None
        if partenaire and concurrent and concurrent.force == FORTE:
            ecartees.append((org.entreprise, PARTENAIRE, "concurrent direct"))
            partenaire = None
        if prestataire and concurrent and concurrent.force and REALISE not in org.roles and _meme_produit(projet, prestataire, concurrent):
            ecartees.append((org.entreprise, PRESTATAIRE, "concurrent direct : elle vend le même produit"))
            prestataire = None
        if partenaire and concurrent and concurrent.force:
            partenaire.reserves.append("Elle est aussi un concurrent possible : deux relations fondées sur des fonctions différentes.")
        for raison, categorie in ((refus_con, CONCURRENT), (refus_cli, CLIENT), (refus_par, PARTENAIRE), (refus_pre, PRESTATAIRE), (refus_inv, INVESTISSEUR)):
            if raison:
                ecartees.append((org.entreprise, categorie, raison))
        for rec in (concurrent, client, partenaire, prestataire, investisseur):
            if rec and org.entreprise.site_signale:
                rec.limiter(FAIBLE, "Son site a été repris par un tiers : son activité actuelle est inconnue.")
            if rec and rec.force:
                rec.confiance, rec.raisons_confiance = _confiance(rec, org)
                rec.reserves = list(dict.fromkeys(rec.reserves))
                par_categorie[rec.categorie].append(rec)
    for liste in par_categorie.values():
        # À égalité : la fiche la mieux connue, puis la Tunisie, puis l'ordre alphabétique
        liste.sort(key=lambda x: (_RANG[x.force], -x.score, _RANG[x.confiance], x.entreprise.pays != "TN", x.entreprise.nom))
    return Resultat({c: par_categorie[c] for c in CATEGORIES}, ecartees, messages)


def recommander(projet, entreprises=None):
    """Resultat pour un projet enregistré, sur toutes les organisations de la base ou sur celles du queryset donné (chacune est jugée seule)."""
    profil = pp.obtenir(projet)
    lu = Projet(pp.collecter(projet), profil.analyse, profil.corrections)
    return evaluer(lu, lire_toutes(Entreprise.objects.all() if entreprises is None else entreprises))
