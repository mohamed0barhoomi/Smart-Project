"""
Score de pertinence d'une entreprise par rapport au profil de l'utilisateur (US 15 et US 16).

FORMULE (US 15.1)
-----------------
Quatre critères, chacun noté de 0 à 1, puis pondérés :

    critère            poids   note du critère
    compétences          50    moyenne, sur les compétences de référence, de la meilleure
                               correspondance trouvée dans l'entreprise :
                               exacte 1.0 · synonyme 0.8 · compétence liée 0.6 · partielle 0.5 · aucune 0
    secteur              20    identique 1.0 · les mots de l'un commencent ceux de l'autre 0.6 · sinon 0
    localisation         15    identique 1.0 · même règle que le secteur (« Tunis » ~ « Tunis, Lac 2 ») 0.6 · sinon 0
    type d'opportunité   15    identique 1.0 · sinon 0

    score global (0-100) = 100 × Σ (poids × note) / Σ (poids des critères ÉVALUÉS)

Un critère n'est évalué que s'il a une valeur de référence (saisie dans la recherche, sinon
préférence du profil). Un profil incomplet n'est donc pas pénalisé : avec seulement des
compétences, le score porte sur les compétences seules et reste sur 100. Sans aucune valeur
de référence, il n'y a pas de score (None).

Critères obligatoires et préférences : les critères saisis dans le formulaire de recherche
FILTRENT la liste (voir views.listEntreprises) ; les préférences du profil ne filtrent rien,
elles servent seulement de référence pour ce score.

Toutes les comparaisons se font sur du texte normalisé (US 16.2) : minuscules, sans accents,
ponctuation retirée (sauf + # . utiles pour C++, C#, .NET, Node.js), pluriels simples retirés.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from .synonymes_competences import COMPETENCES_LIEES, SYNONYMES

# ---------------------------------------------------------------- Poids (US 15.4)
POIDS = {
    "competences": 50,
    "secteur": 20,
    "localisation": 15,
    "type_opportunite": 15,
}
LIBELLES = {
    "competences": "Compétences",
    "secteur": "Secteur",
    "localisation": "Localisation",
    "type_opportunite": "Opportunité",
}

# ---------------------------------------------------------------- Correspondances (US 16.4)
EXACTE, SYNONYME, LIEE, PARTIELLE = "exacte", "synonyme", "liée", "partielle"
NOTES_CORRESPONDANCE = {EXACTE: 1.0, SYNONYME: 0.8, LIEE: 0.6, PARTIELLE: 0.5}
NOTE_TEXTE_IDENTIQUE, NOTE_TEXTE_PARTIEL = 1.0, 0.6

MOTS_VIDES = {"de", "des", "du", "la", "le", "les", "et", "en", "d", "l", "a", "au", "aux", "pour", "of", "the"}


# ---------------------------------------------------------------- Normalisation (US 16.2)
def _singulier(mot):
    """Pluriels simples : « réseaux » → « reseau », « bases » → « base ».
    Les termes techniques (avec . + # ou chiffres) et les mots courts restent tels quels."""
    if len(mot) <= 3 or re.search(r"[.+#0-9]", mot):
        return mot
    if mot.endswith("eaux"):
        return mot[:-1]
    if mot.endswith("s") and not mot.endswith("ss"):
        return mot[:-1]
    return mot


def normaliser(texte):
    """Texte comparable : minuscules, sans accents, sans ponctuation inutile, au singulier."""
    if not texte:
        return ""
    texte = unicodedata.normalize("NFD", str(texte).lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    texte = re.sub(r"[^a-z0-9+#.\s]", " ", texte)          # tirets, apostrophes, / … deviennent des espaces
    mots = [m.rstrip(".") for m in texte.split()]
    return " ".join(_singulier(m) for m in mots if m)


def decouper_competences(texte):
    """« Python, Django ; SQL » → ['Python', 'Django', 'SQL'] (virgule ou point-virgule)."""
    if not texte:
        return []
    return [c.strip() for c in re.split(r"[,;\n]", texte) if c.strip()]


def _mots_significatifs(texte_normalise):
    return [m for m in texte_normalise.split() if m not in MOTS_VIDES]


# ---------------------------------------------------------------- Dictionnaire normalisé
def _construire_dictionnaires():
    canonique = {}                                   # terme normalisé → terme de référence normalisé
    for groupe in SYNONYMES:
        reference = normaliser(groupe[0])
        for terme in groupe:
            canonique[normaliser(terme)] = reference
    liees = {}
    for terme, voisins in COMPETENCES_LIEES.items():
        a = canonique.get(normaliser(terme), normaliser(terme))
        for voisin in voisins:
            b = canonique.get(normaliser(voisin), normaliser(voisin))
            liees.setdefault(a, set()).add(b)
            liees.setdefault(b, set()).add(a)        # relation symétrique
    return canonique, liees


_CANONIQUE, _LIEES = _construire_dictionnaires()


def canonique(competence_normalisee):
    return _CANONIQUE.get(competence_normalisee, competence_normalisee)


# ---------------------------------------------------------------- Comparaison de compétences (US 16.3)
def _correspondance_partielle(a, b):
    """Vrai si un mot significatif est commun, ou si un mot est le début d'un autre (≥ 5 lettres
    et au moins la moitié du mot long : « postgre » ~ « postgresql », mais « java » ≁ « javascript »)."""
    mots_a, mots_b = _mots_significatifs(a), _mots_significatifs(b)
    for x in mots_a:
        for y in mots_b:
            if len(x) < 3 or len(y) < 3:
                continue
            if x == y:
                return True
            court, long_ = sorted((x, y), key=len)
            if len(court) >= 5 and long_.startswith(court) and len(court) * 2 >= len(long_):
                return True
    return False


def comparer_competences(cherchee, proposee):
    """Type de correspondance entre deux compétences (textes bruts), ou None."""
    a, b = normaliser(cherchee), normaliser(proposee)
    if not a or not b:
        return None
    if a == b:
        return EXACTE
    ca, cb = canonique(a), canonique(b)
    if ca == cb:
        return SYNONYME
    if cb in _LIEES.get(ca, ()):
        return LIEE
    if _correspondance_partielle(a, b):
        return PARTIELLE
    return None


def meilleure_correspondance(cherchee, competences_entreprise):
    """(type, compétence de l'entreprise) de la meilleure correspondance, ou (None, None)."""
    meilleur, trouvee = None, None
    for proposee in competences_entreprise:
        type_ = comparer_competences(cherchee, proposee)
        if type_ and (meilleur is None or NOTES_CORRESPONDANCE[type_] > NOTES_CORRESPONDANCE[meilleur]):
            meilleur, trouvee = type_, proposee
            if type_ == EXACTE:
                break
    return meilleur, trouvee


def entreprise_a_une_competence(entreprise, competences_cherchees):
    """Filtre de recherche (US 14.6) : au moins une compétence cherchée correspond (même approchée)."""
    proposees = entreprise.liste_competences()
    return any(meilleure_correspondance(c, proposees)[0] for c in competences_cherchees)


def _mots_au_debut(cherche, valeur):
    """Vrai si chaque mot cherché commence un mot de la valeur (textes déjà normalisés).
    « info » ~ « informatique », « tunis » ~ « tunis lac 2 », mais « ai » ≁ « retail »,
    « it » ≁ « hospitalite », « nice » ≁ « venice » (une simple sous-chaîne donnait ces faux positifs)."""
    mots_cherches = _mots_significatifs(cherche) or cherche.split()
    mots_valeur = valeur.split()
    return bool(mots_cherches) and all(any(mv.startswith(mc) for mv in mots_valeur) for mc in mots_cherches)


def texte_correspond(cherche, valeur):
    """Filtre secteur/localisation (sans accents ni casse) : chaque mot cherché commence un mot de la valeur."""
    cherche, valeur = normaliser(cherche), normaliser(valeur)
    return bool(cherche) and (cherche == valeur or _mots_au_debut(cherche, valeur))


# ---------------------------------------------------------------- Notes par critère (US 15.3)
def note_competences(references, competences_entreprise):
    """(note 0-1, détails) — détails : une ligne par compétence de référence."""
    details = []
    for ref in references:
        type_, trouvee = meilleure_correspondance(ref, competences_entreprise)
        details.append({"reference": ref, "type": type_, "trouvee": trouvee,
                        "note": NOTES_CORRESPONDANCE.get(type_, 0.0)})
    note = sum(d["note"] for d in details) / len(details) if details else 0.0
    return note, details


def note_texte(reference, valeur):
    a, b = normaliser(reference), normaliser(valeur)
    if not a or not b:
        return 0.0
    if a == b:
        return NOTE_TEXTE_IDENTIQUE
    if _mots_au_debut(a, b) or _mots_au_debut(b, a):      # « Tunis » ~ « Tunis, Lac 2 » ; « Nice » ≁ « Venice »
        return NOTE_TEXTE_PARTIEL
    return 0.0


def note_type(reference, valeur):
    return 1.0 if reference and reference == valeur else 0.0


# ---------------------------------------------------------------- Score global (US 15.4)
@dataclass
class Reference:
    """Valeurs auxquelles on compare les entreprises (recherche saisie, sinon profil)."""
    competences: list = field(default_factory=list)
    secteur: str = ""
    localisation: str = ""
    type_opportunite: str = ""

    def est_vide(self):
        return not (self.competences or self.secteur.strip() or self.localisation.strip() or self.type_opportunite)


def calculer_score(entreprise, reference):
    """Renvoie {"total": int 0-100 ou None, "precis": float, "criteres": [...], "competences": [...]}."""
    criteres, details_competences = [], []
    somme, somme_poids = 0.0, 0

    valeurs = {
        "competences": reference.competences,
        "secteur": reference.secteur.strip(),
        "localisation": reference.localisation.strip(),
        "type_opportunite": reference.type_opportunite,
    }
    for cle, poids in POIDS.items():
        valeur = valeurs[cle]
        if not valeur:                               # pas de référence : critère non évalué
            criteres.append({"cle": cle, "libelle": LIBELLES[cle], "poids": poids, "note": None})
            continue
        if cle == "competences":
            note, details_competences = note_competences(valeur, entreprise.liste_competences())
        elif cle == "type_opportunite":
            note = note_type(valeur, entreprise.type_opportunite)
        else:
            note = note_texte(valeur, getattr(entreprise, cle))
        somme += poids * note
        somme_poids += poids
        criteres.append({"cle": cle, "libelle": LIBELLES[cle], "poids": poids, "note": round(note * 100)})

    precis = 100 * somme / somme_poids if somme_poids else None
    return {
        "total": round(precis) if precis is not None else None,
        "precis": precis,
        "criteres": criteres,
        "competences": details_competences,
    }


# ---------------------------------------------------------------- Classement (US 15.5)
def classer(entreprises, reference):
    """Calcule le score de chaque entreprise (attributs .score, .criteres, .details_competences)
    et trie par score décroissant. Égalités départagées par la note des compétences, puis
    par nom (ordre alphabétique) puis par identifiant : l'ordre est toujours le même."""
    resultats = []
    for e in entreprises:
        r = calculer_score(e, reference)
        e.score, e.score_precis = r["total"], r["precis"]
        e.criteres, e.details_competences = r["criteres"], r["competences"]
        e.note_competences = next((c["note"] or 0 for c in r["criteres"] if c["cle"] == "competences"), 0)
        resultats.append(e)

    def cle_tri(e):
        return (-(e.score_precis or 0), -e.note_competences, e.nom.lower(), e.pk)

    return sorted(resultats, key=cle_tri)
