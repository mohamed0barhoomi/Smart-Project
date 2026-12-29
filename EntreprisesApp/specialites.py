"""
Ce qu'un établissement d'enseignement étudie et enseigne : deux universités ne sont pas interchangeables.

Trois sources, dans donnees/specialites_etablissements.json (rien n'est écrit en base) :
    son nom                « Faculté de médecine de Tunis »
    ses programmes         phrases de sa page d'accueil, si le site est bien le sien (étape 5 bis)
    ses publications       principaux sujets de recherche selon OpenAlex (données CC0), rapprochés par identifiant ROR

Le fichier se refait avec : python manage.py lire_specialites
"""
import json
import re
from functools import lru_cache
from pathlib import Path

FICHIER = Path(__file__).resolve().parent / "donnees" / "specialites_etablissements.json"
PART_MIN = 0.15                        # en dessous, la discipline n'est pas une spécialité de l'établissement
PUBLICATIONS_MIN = 50                  # en dessous, les publications sont trop rares pour dire quelque chose

# code : (libellé, champs ou sous-champs OpenAlex, expressions pour le nom, les programmes et le projet)
DISCIPLINES = {
    "informatique": ("Informatique", {"Computer Science"}, [
        "informatique", "computer science", "computer engineering", "genie logiciel", "software*", "data science*", "big data", "cybersecurite", "securite informatique",
        "devops", "programmation", "programming", "intelligence artificielle", "artificial intelligence", "telecommunication", "tic"]),
    "electronique": ("Électronique et automatique", {"Electrical and Electronic Engineering", "Control and Systems Engineering"}, [
        "electronique", "electronic*", "automatique industrielle", "genie electrique", "iot", "systeme embarque"]),
    "medecine": ("Médecine et santé", {"Medicine", "Nursing", "Health Professions", "Dentistry"}, [
        "medecine", "medicine", "medical", "science de la sante", "science infirmiere", "pharmacie", "health"]),
    "agronomie": ("Agronomie, eau et alimentation", {"Agricultural and Biological Sciences", "Water Science and Technology", "Soil Science"}, [
        "agronom*", "agriculture", "agricole", "rural", "food industr*", "industrie alimentaire"]),
    "energie": ("Énergie", {"Energy"}, ["energie", "energy", "photovolta*"]),
    "gestion": ("Gestion, économie et finance", {"Business, Management and Accounting", "Economics, Econometrics and Finance"}, [
        "gestion", "business", "finance", "comptabilite", "science economique", "management", "marketing"]),
    "langues": ("Langues et lettres", {"Linguistics and Language", "Language and Linguistics", "Literature and Literary Theory"}, ["langue", "lettre", "linguistique", "traduction"]),
    "droit": ("Droit", {"Law"}, ["droit", "law", "juridique"]),
    "tourisme": ("Tourisme et patrimoine", {"Tourism, Leisure and Hospitality Management"}, ["tourisme", "hotellerie", "patrimoine"]),
    "design": ("Arts, design et architecture", {"Visual Arts and Performing Arts", "Architecture"}, ["design", "art", "architecture"]),
}
# Domaine du projet -> discipline dont la recherche peut l'aider
DISCIPLINE_DU_DOMAINE = {"sante": "medecine", "agriculture": "agronomie", "energie_environnement": "energie", "finance": "gestion", "tourisme": "tourisme"}


@lru_cache(maxsize=1)
def donnees():
    return json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.exists() else {"etablissements": {}}


def recherche(ror_id):
    """{code: (part, sous-champs les plus présents)} ; vide si les publications sont trop rares."""
    fiche = donnees()["etablissements"].get(ror_id, {})
    sujets = fiche.get("recherche", [])
    total = sum(s["publications"] for s in sujets)
    if not total or fiche.get("publications", 0) < PUBLICATIONS_MIN:
        return {}
    resultat = {}
    for code, (_, champs, _) in DISCIPLINES.items():
        siens = [s for s in sujets if s["champ"] in champs or s["sous_champ"] in champs]
        part = sum(s["publications"] for s in siens) / total
        if part >= PART_MIN:
            resultat[code] = (part, [s["sous_champ"] for s in siens[:3]])
    return resultat


def fiche(ror_id):
    return donnees()["etablissements"].get(ror_id, {})


# Une phrase décrit un programme si elle nomme un diplôme ou un département, pas un avis ni un témoignage
_PROGRAMME = re.compile(r"\b(?:licence|master|mastere|master of|bachelor|cycle ingenieur|diplome d ingenieur|departement|etude d ingenieur)\b")
_BRUIT = re.compile(r"\b(?:avis|resultat|soutenance|inscription|candidature|liste|appel|actualite|partenariat|ceremonie|permis|mon|i am|i joined|i did|my|now)\b")


def programmes(blocs, normaliser):
    """Phrases de la page d'accueil qui nomment un diplôme ou un département, telles quelles."""
    phrases = dict.fromkeys(" ".join(b.split()) for b in blocs)
    return [p for p in phrases if 8 < len(p) < 200 and _PROGRAMME.search(normaliser(p)) and not _BRUIT.search(normaliser(p)) and nommees(normaliser(p))]


@lru_cache(maxsize=None)
def _regex(code):
    from .profil_projet import _regex as compiler
    return compiler(tuple(DISCIPLINES[code][2]))


def nommees(texte_normalise):
    """Disciplines nommées dans un texte."""
    return [code for code in DISCIPLINES if _regex(code).search(texte_normalise)]
