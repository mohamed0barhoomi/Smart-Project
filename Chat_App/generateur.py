"""
Partie « intelligente » de SmartProjects (volontairement simple).

1. repondre_au_chat()  : l'IA joue le rôle d'un analyste qui pose des questions
                         pour mieux comprendre le projet.
2. generer_analyse()   : à partir de toute la conversation, l'IA renvoie un JSON
                         avec les besoins, les cas d'utilisation et les classes.
3. Le code Python transforme ce JSON en code PlantUML (on ne demande pas
   directement du PlantUML à l'IA : un JSON est plus fiable et plus facile à contrôler).
"""

import logging
from dataclasses import dataclass, field

from django.db import transaction

from ai import modele_diagramme, pipeline
from ai.pipeline import ClarificationNecessaire
from Besoin_App.models import Besoin
from Diagramme_App.models import Diagramme

from .groq_client import ErreurLLM, appeler_llm

logger = logging.getLogger(__name__)

PROMPT_CHAT = """Tu es un analyste fonctionnel qui aide un étudiant à décrire son projet logiciel.
Réponds dans la langue utilisée par l'utilisateur, en 2 à 5 phrases maximum.
Reformule brièvement ce que tu as compris, puis pose UNE ou DEUX questions utiles
(acteurs, fonctionnalités principales, contraintes de sécurité ou de performance...).
Quand la description te semble suffisante, dis-le et invite l'utilisateur à cliquer
sur « Générer »."""

PROMPT_ANALYSE = """Tu es un analyste UML. À partir de la description du projet,
produis UNIQUEMENT un objet JSON (sans texte autour) avec exactement cette structure :

{
  "besoins_fonctionnels": [
    {"titre": "...", "description": "...", "priorite": "haute|moyenne|basse"}
  ],
  "besoins_non_fonctionnels": [
    {"titre": "...", "description": "...", "priorite": "haute|moyenne|basse",
     "categorie": "performance|securite|ergonomie|disponibilite|maintenabilite|portabilite|autre"}
  ],
  "cas_utilisation": {
    "acteurs": ["NomActeur"],
    "cas": [{"nom": "Verbe à l'infinitif + complément", "acteurs": ["NomActeur"]}],
    "relations": [{"de": "nom du cas", "vers": "nom du cas", "type": "include|extend"}]
  },
  "classes": {
    "classes": [{"nom": "NomClasse", "attributs": ["nom : Type"], "methodes": ["nomMethode()"]}],
    "relations": [{"de": "ClasseA", "vers": "ClasseB",
                   "type": "association|heritage|composition|agregation",
                   "label": "texte court ou vide"}]
  }
}

Règles : 5 à 10 besoins fonctionnels, 3 à 6 non fonctionnels, 4 à 8 classes.
Utilise la même langue que la description du projet, les noms de classes en PascalCase sans accents.
Pour "heritage", "de" est la classe fille et "vers" la classe mère."""


def conversation_pour_llm(projet):
    """Transforme les messages enregistrés en base au format attendu par l'API."""
    historique = []
    for message in projet.messages.all():
        historique.append({"role": message.role, "content": message.contenu})
    return historique


def repondre_au_chat(projet):
    messages = [{"role": "system", "content": PROMPT_CHAT}]
    messages.append({"role": "system", "content": f"Nom du projet : {projet.nom}. {projet.description}"})
    messages += conversation_pour_llm(projet)
    return appeler_llm(messages)          # -> (texte, modele)


# ---------------------------------------------------------------------------
# Conversion JSON -> PlantUML
# ---------------------------------------------------------------------------

def nettoyer(nom):
    """Supprime les guillemets qui casseraient la syntaxe PlantUML."""
    return str(nom).replace('"', "'").strip()


def json_vers_usecase(donnees, titre_systeme):
    lignes = ["@startuml", "left to right direction", "skinparam packageStyle rectangle"]

    for acteur in donnees.get("acteurs", []):
        lignes.append(f'actor "{nettoyer(acteur)}"')

    lignes.append(f'rectangle "{nettoyer(titre_systeme)}" {{')
    # Chaque cas reçoit un alias court (UC1, UC2...) pour écrire les liens facilement
    alias = {}
    cas_liste = [c for c in donnees.get("cas", []) if c.get("nom")]   # ignore les cas sans nom
    for i, cas in enumerate(cas_liste, start=1):
        alias[cas["nom"]] = f"UC{i}"
        lignes.append(f'  usecase "{nettoyer(cas["nom"])}" as UC{i}')
    lignes.append("}")

    for cas in cas_liste:
        for acteur in cas.get("acteurs", []):
            lignes.append(f'"{nettoyer(acteur)}" --> {alias[cas["nom"]]}')

    for rel in donnees.get("relations", []):
        de, vers = alias.get(rel.get("de")), alias.get(rel.get("vers"))
        if de and vers:
            type_rel = "extend" if rel.get("type") == "extend" else "include"
            lignes.append(f"{de} ..> {vers} : <<{type_rel}>>")

    lignes.append("@enduml")
    return "\n".join(lignes)


# Flèches PlantUML pour chaque type de relation entre classes
FLECHES = {
    "heritage": "--|>",
    "composition": "*--",
    "agregation": "o--",
    "association": "--",
}


def json_vers_classes(donnees):
    lignes = ["@startuml", "skinparam classAttributeIconSize 0"]

    for classe in donnees.get("classes", []):
        if not classe.get("nom"):
            continue
        lignes.append(f"class {nettoyer(classe['nom'])} {{")
        for attribut in classe.get("attributs", []):
            lignes.append(f"  - {nettoyer(attribut)}")
        for methode in classe.get("methodes", []):
            lignes.append(f"  + {nettoyer(methode)}")
        lignes.append("}")

    for rel in donnees.get("relations", []):
        if not rel.get("de") or not rel.get("vers"):
            continue
        fleche = FLECHES.get(rel.get("type"), "--")
        ligne = f"{nettoyer(rel['de'])} {fleche} {nettoyer(rel['vers'])}"
        if rel.get("label"):
            ligne += f" : {nettoyer(rel['label'])}"
        lignes.append(ligne)

    lignes.append("@enduml")
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Génération complète
# ---------------------------------------------------------------------------

def generer_analyse_legacy(projet):
    """GÉNÉRATEUR HISTORIQUE (un seul appel LLM), conservé comme secours du pipeline avancé (ai/pipeline.py).
    Appelle l'IA puis enregistre les besoins et les 2 diagrammes en base.
    Les éléments générés précédemment par l'IA sont remplacés ;
    ceux ajoutés à la main par l'utilisateur sont conservés."""

    messages = [{"role": "system", "content": PROMPT_ANALYSE}]
    texte_projet = f"Projet : {projet.nom}\n{projet.description}\n\nConversation :\n"
    for m in projet.messages.filter(role="user"):
        texte_projet += f"- {m.contenu}\n"
    messages.append({"role": "user", "content": texte_projet})

    donnees, modele = appeler_llm(messages, format_json=True)
    enregistrer_analyse(projet, donnees)
    return modele


# transaction.atomic : toutes les écritures en base réussissent ensemble,
# ou aucune n'est gardée si une erreur arrive au milieu (pas de données à moitié créées).
@transaction.atomic
def enregistrer_analyse(projet, donnees):
    # 1) On supprime l'ancienne génération IA
    projet.besoins.filter(source="ia").delete()
    projet.diagrammes.filter(source="ia").delete()

    # 2) Besoins
    priorites_valides = {"haute", "moyenne", "basse"}
    categories_valides = {c[0] for c in Besoin.CATEGORIE_CHOICES if c[0]}

    for b in donnees.get("besoins_fonctionnels", []):
        Besoin.objects.create(
            projet=projet, type_besoin="F", source="ia",
            titre=b.get("titre", "")[:150], description=b.get("description", ""),
            priorite=b.get("priorite") if b.get("priorite") in priorites_valides else "moyenne",
        )
    for b in donnees.get("besoins_non_fonctionnels", []):
        Besoin.objects.create(
            projet=projet, type_besoin="NF", source="ia",
            titre=b.get("titre", "")[:150], description=b.get("description", ""),
            priorite=b.get("priorite") if b.get("priorite") in priorites_valides else "moyenne",
            categorie=b.get("categorie") if b.get("categorie") in categories_valides else "autre",
        )

    # 3) Diagrammes
    Diagramme.objects.create(
        projet=projet, type_diagramme="usecase", source="ia",
        titre=f"Cas d'utilisation — {projet.nom}",
        code_plantuml=json_vers_usecase(donnees.get("cas_utilisation", {}), projet.nom),
    )
    Diagramme.objects.create(
        projet=projet, type_diagramme="classe", source="ia",
        titre=f"Diagramme de classes — {projet.nom}",
        code_plantuml=json_vers_classes(donnees.get("classes", {})),
    )


# ---------------------------------------------------------------------------
# Génération principale : pipeline IA avancé, avec le générateur ci-dessus en secours
# ---------------------------------------------------------------------------

@dataclass
class Bilan:
    modele: str
    secours: bool = False                     # True : le générateur historique a été utilisé
    avertissements: list = field(default_factory=list)


def texte_du_projet(projet):
    texte = f"Projet : {projet.nom}" + chr(10) + projet.description + chr(10) + chr(10)
    texte += "Description de l'utilisateur :" + chr(10)
    for m in projet.messages.filter(role="user"):
        texte += f"- {m.contenu}" + chr(10)
    return texte


PRIORITE_DEPUIS_MOSCOW = {"must": "haute", "should": "moyenne", "could": "basse", "wont": "basse"}


@transaction.atomic
def enregistrer_resultat(projet, resultat):
    """Remplace la génération IA précédente par le résultat du pipeline (les éléments manuels sont conservés)."""
    projet.besoins.filter(source="ia").delete()
    projet.diagrammes.filter(source="ia").delete()

    ids_besoins = {}                            # id donné par l'IA (« BF1 ») -> pk du besoin créé : traçabilité BF <-> cas
    for b in resultat.besoins.besoins_fonctionnels:
        cree = Besoin.objects.create(
            projet=projet, type_besoin="F", source="ia", titre=b.titre[:150], description=b.description,
            priorite=PRIORITE_DEPUIS_MOSCOW[b.priorite_moscow], priorite_moscow=b.priorite_moscow)
        ids_besoins[b.id] = cree.pk
    for b in resultat.besoins.besoins_non_fonctionnels:
        Besoin.objects.create(
            projet=projet, type_besoin="NF", source="ia", titre=b.titre[:150],
            description=f"{b.description}\n\nCritère mesurable : {b.critere_mesurable}",
            priorite=PRIORITE_DEPUIS_MOSCOW[b.priorite_moscow], priorite_moscow=b.priorite_moscow,
            categorie=b.categorie)

    # Le modèle visuel (éditeur drag-and-drop) est produit en même temps que le code ; sans lui, l'éditeur
    # convertirait le PlantUML à l'ouverture.
    modele_uc = modele_cl = None
    try:
        modele_uc = modele_diagramme.usecase_depuis_ia(resultat.diagrammes.usecase, projet.nom, ids_besoins)
        modele_cl = modele_diagramme.classes_depuis_ia(resultat.diagrammes.classes)
    except Exception:  # noqa: BLE001 - le diagramme est quand même enregistré (code PlantUML)
        logger.warning("Conversion IA -> modèle visuel impossible", exc_info=True)
    Diagramme.objects.create(projet=projet, type_diagramme="usecase", source="ia", modele=modele_uc, suivi_besoins=modele_uc is not None,
                             titre=f"Cas d'utilisation — {projet.nom}"[:150], code_plantuml=resultat.plantuml_usecase)
    Diagramme.objects.create(projet=projet, type_diagramme="classe", source="ia", modele=modele_cl,
                             titre=f"Diagramme de classes — {projet.nom}"[:150], code_plantuml=resultat.plantuml_classes)


def generer_analyse(projet, progression=None):
    """Point d'entrée de la génération. Renvoie un Bilan.

    - prompt trop vague : lève ClarificationNecessaire (questions à poser) ;
    - pipeline avancé en échec (API, validation après 3 tentatives, PlantUML invalide...) : on bascule
      automatiquement sur le générateur historique, pour que l'utilisateur obtienne toujours un résultat ;
    - si le générateur historique échoue aussi : l'exception remonte (ErreurLLM en général).
    """
    try:
        resultat = pipeline.generer(texte_du_projet(projet), projet.nom, progression)
    except ClarificationNecessaire:
        raise
    except Exception as e:                      # ErreurLLM, ValidationError, PipelineError, bug inattendu...
        logger.warning("Pipeline avancé en échec (%s: %s) -> générateur de secours", type(e).__name__, e)
        if progression:
            progression("secours", 75, "Génération simplifiée (mode de secours)…")
        modele = generer_analyse_legacy(projet)
        return Bilan(modele, secours=True,
                     avertissements=["Le pipeline avancé a échoué : résultat produit par le générateur simplifié."])
    enregistrer_resultat(projet, resultat)
    if progression:
        progression("termine", 100, "Terminé")
    return Bilan(", ".join(sorted(resultat.modeles)), False, resultat.avertissements)
