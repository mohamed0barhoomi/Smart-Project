"""
Comparaison de termes : compétences, technologies, services et noms d'organisations.

    normaliser("Bases de données")            -> "base de donnee"     (termes techniques, alphabet latin)
    normaliser_nom("Société Générale")        -> "societe generale"   (noms, tous alphabets)
    comparer("JS", "JavaScript")              -> "synonyme"

Une comparaison donne un type de correspondance : exacte, synonyme, liée, partielle, ou None.
"""
import re
import unicodedata

from .synonymes_competences import COMPETENCES_LIEES, SYNONYMES

# ---------------------------------------------------------------- Correspondances
EXACTE, SYNONYME, LIEE, PARTIELLE = "exacte", "synonyme", "liée", "partielle"
NOTES_CORRESPONDANCE = {EXACTE: 1.0, SYNONYME: 0.8, LIEE: 0.6, PARTIELLE: 0.5}

MOTS_VIDES = {"de", "des", "du", "la", "le", "les", "et", "en", "d", "l", "a", "au", "aux", "pour", "of", "the"}


# ---------------------------------------------------------------- Normalisation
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


def normaliser_nom(texte):
    """Nom comparable : minuscules, sans accents ni ponctuation. Garde les alphabets non latins (noms arabes)."""
    texte = unicodedata.normalize("NFKD", str(texte or "").casefold())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w\s]|_", " ", texte).split())


def decouper(texte):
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


# ---------------------------------------------------------------- Comparaison de compétences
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


def comparer(cherchee, proposee):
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


def meilleure_correspondance(cherchee, proposees):
    """(type, terme proposé) de la meilleure correspondance, ou (None, None)."""
    meilleur, trouvee = None, None
    for proposee in proposees:
        type_ = comparer(cherchee, proposee)
        if type_ and (meilleur is None or NOTES_CORRESPONDANCE[type_] > NOTES_CORRESPONDANCE[meilleur]):
            meilleur, trouvee = type_, proposee
            if type_ == EXACTE:
                break
    return meilleur, trouvee
