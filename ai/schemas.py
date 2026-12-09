"""
Schémas Pydantic des sorties du LLM (un schéma par étape du pipeline).

Le LLM doit répondre en JSON ; chaque réponse est validée ici. En cas d'erreur, le message de
validation est renvoyé au LLM pour qu'il corrige (voir ai/llm.py). Les validateurs « before »
acceptent des variantes courantes (accents, synonymes) pour éviter des échecs inutiles.
"""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Catégories de qualité ISO/IEC 25010 retenues pour les besoins non fonctionnels
CATEGORIES = ("performance", "securite", "utilisabilite", "fiabilite", "maintenabilite", "portabilite")
MOSCOW = ("must", "should", "could", "wont")

_SYNONYMES_CATEGORIE = {
    "ergonomie": "utilisabilite", "usability": "utilisabilite", "ux": "utilisabilite", "accessibilite": "utilisabilite",
    "disponibilite": "fiabilite", "reliability": "fiabilite", "availability": "fiabilite", "robustesse": "fiabilite",
    "security": "securite", "confidentialite": "securite", "maintainability": "maintenabilite",
    "maintenance": "maintenabilite", "portability": "portabilite", "compatibilite": "portabilite",
    "efficacite": "performance", "rapidite": "performance", "scalabilite": "performance",
}
_SYNONYMES_MOSCOW = {
    "must have": "must", "m": "must", "haute": "must", "high": "must", "essentiel": "must", "obligatoire": "must",
    "should have": "should", "s": "should", "moyenne": "should", "medium": "should", "important": "should",
    "could have": "could", "c": "could", "basse": "could", "low": "could", "souhaitable": "could",
    "won't": "wont", "wont have": "wont", "won't have": "wont", "w": "wont", "plus tard": "wont",
}


def sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", str(texte)) if unicodedata.category(c) != "Mn")


def _norm(valeur):
    return sans_accents(valeur).strip().lower() if isinstance(valeur, str) else valeur


def identifiant(texte, defaut="X"):
    """Transforme un nom en identifiant PlantUML sûr : PascalCase ASCII (« Bon de commande » -> BonDeCommande)."""
    mots = re.findall(r"[A-Za-z0-9]+", sans_accents(texte))
    resultat = "".join(m[:1].upper() + m[1:] for m in mots)
    if resultat and resultat[0].isdigit():
        resultat = "C" + resultat
    return resultat or defaut


class Base(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Étape 1 : analyse du prompt
# ---------------------------------------------------------------------------
class Acteur(Base):
    nom: str = Field(min_length=2, max_length=60)
    description: str = ""


class Entite(Base):
    nom: str = Field(min_length=2, max_length=60)
    description: str = ""
    attributs: list[str] = []


class Action(Base):
    acteur: str = ""
    action: str = Field(min_length=3)
    entite: str = ""


class Analyse(Base):
    domaine: str = Field(min_length=2)
    resume: str = ""
    acteurs: list[Acteur] = []
    entites: list[Entite] = []
    actions: list[Action] = []
    contraintes: list[str] = []
    # Si le prompt est trop vague, le LLM met suffisant=false et pose des questions
    suffisant: bool = True
    questions_clarification: list[str] = []

    @model_validator(mode="after")
    def _coherence(self):
        if self.suffisant:
            if not self.acteurs:
                raise ValueError("acteurs : au moins un acteur est requis quand suffisant=true")
            if len(self.entites) < 2:
                raise ValueError("entites : au moins deux entités sont requises quand suffisant=true")
            if not self.actions:
                raise ValueError("actions : au moins une action est requise quand suffisant=true")
        elif not self.questions_clarification:
            raise ValueError("questions_clarification : au moins une question est requise quand suffisant=false")
        return self


# ---------------------------------------------------------------------------
# Étape 2 : besoins
# ---------------------------------------------------------------------------
class _AvecMoscow(Base):
    priorite_moscow: Literal["must", "should", "could", "wont"] = "should"

    @field_validator("priorite_moscow", mode="before")
    @classmethod
    def _moscow(cls, v):
        v = _norm(v)
        return _SYNONYMES_MOSCOW.get(v, v)


class BesoinFonctionnel(_AvecMoscow):
    id: str = Field(pattern=r"^BF\d+$")
    titre: str = Field(min_length=5, max_length=150)
    description: str = Field(min_length=10)
    acteurs: list[str] = []


class BesoinNonFonctionnel(_AvecMoscow):
    id: str = Field(pattern=r"^BNF\d+$")
    titre: str = Field(min_length=5, max_length=150)
    description: str = Field(min_length=10)
    categorie: Literal["performance", "securite", "utilisabilite", "fiabilite", "maintenabilite", "portabilite"]
    critere_mesurable: str = Field(min_length=3)

    @field_validator("categorie", mode="before")
    @classmethod
    def _categorie(cls, v):
        v = _norm(v)
        return _SYNONYMES_CATEGORIE.get(v, v)

    @field_validator("critere_mesurable")
    @classmethod
    def _mesurable(cls, v):
        if not re.search(r"\d", v):
            raise ValueError("doit contenir une valeur chiffrée (ex. « < 2 s », « 99,5 % », « 10 000 utilisateurs »)")
        return v


class Besoins(Base):
    besoins_fonctionnels: list[BesoinFonctionnel] = Field(min_length=3, max_length=20)
    besoins_non_fonctionnels: list[BesoinNonFonctionnel] = Field(min_length=3, max_length=12)

    @model_validator(mode="after")
    def _ids_uniques(self):
        for liste in (self.besoins_fonctionnels, self.besoins_non_fonctionnels):
            ids = [b.id for b in liste]
            if len(ids) != len(set(ids)):
                raise ValueError(f"identifiants en double : {sorted({i for i in ids if ids.count(i) > 1})}")
        return self


# ---------------------------------------------------------------------------
# Étape 3 : diagrammes
# ---------------------------------------------------------------------------
class CasUtilisation(Base):
    id: str = Field(pattern=r"^UC\d+$")
    nom: str = Field(min_length=3, max_length=100)
    acteurs: list[str] = Field(min_length=1)
    besoins: list[str] = []          # ids des BF couverts (ex. ["BF1", "BF3"])


class RelationCas(Base):
    de: str
    vers: str
    type: Literal["include", "extend"]

    @field_validator("type", mode="before")
    @classmethod
    def _type(cls, v):
        return _norm(v)


class DiagrammeCasUtilisation(Base):
    acteurs: list[str] = Field(min_length=1)
    cas: list[CasUtilisation] = Field(min_length=2, max_length=25)
    relations: list[RelationCas] = []


class Attribut(Base):
    nom: str = Field(min_length=1, max_length=60)
    type: str = "String"
    visibilite: Literal["-", "+", "#"] = "-"

    @field_validator("visibilite", mode="before")
    @classmethod
    def _vis(cls, v):
        return {"private": "-", "public": "+", "protected": "#"}.get(_norm(v), v)


class Methode(Base):
    nom: str = Field(min_length=1, max_length=60)
    parametres: str = ""
    retour: str = ""
    visibilite: Literal["-", "+", "#"] = "+"

    @field_validator("visibilite", mode="before")
    @classmethod
    def _vis(cls, v):
        return {"private": "-", "public": "+", "protected": "#"}.get(_norm(v), v)


class Classe(Base):
    nom: str = Field(min_length=2, max_length=60)
    attributs: list[Attribut] = []
    methodes: list[Methode] = []


class RelationClasse(Base):
    de: str
    vers: str
    type: Literal["association", "heritage", "composition", "agregation"] = "association"
    label: str = ""
    multiplicite_de: str = ""
    multiplicite_vers: str = ""

    @field_validator("type", mode="before")
    @classmethod
    def _type(cls, v):
        v = _norm(v)
        return {"heritage": "heritage", "inheritance": "heritage", "generalisation": "heritage",
                "aggregation": "agregation"}.get(v, v)


class DiagrammeClasses(Base):
    classes: list[Classe] = Field(min_length=2, max_length=25)
    relations: list[RelationClasse] = []

    @model_validator(mode="after")
    def _relations_presentes(self):
        # Un diagramme de classes sans aucune relation n'a pas de sens : on renvoie l'erreur au LLM (nouvel essai)
        if not self.relations:
            raise ValueError(f"relations : le diagramme a {len(self.classes)} classes mais aucune relation ; "
                             f"ajoute au moins {len(self.classes) - 1} relations (champ « relations » du JSON de classes)")
        return self


class Diagrammes(Base):
    usecase: DiagrammeCasUtilisation
    classes: DiagrammeClasses


# ---------------------------------------------------------------------------
# Amélioration d'un diagramme existant
# ---------------------------------------------------------------------------
class LienAmelioration(Base):
    """Traçabilité renvoyée par l'IA pour un diagramme de cas d'utilisation : un cas -> les codes des besoins qu'il couvre."""
    cas: str = Field(max_length=150)
    besoins: list[str] = []


class DiagrammeAmeliore(Base):
    plantuml: str = Field(min_length=20)
    resume: str = ""
    liens: list[LienAmelioration] = []             # facultatif : seulement pour les diagrammes de cas d'utilisation

    @field_validator("plantuml")
    @classmethod
    def _nettoyer(cls, v):
        v = re.sub(r"^```(?:plantuml|puml)?\s*|\s*```$", "", v.strip())      # le LLM met parfois des ```
        if not v.startswith("@startuml") or not v.endswith("@enduml"):
            raise ValueError("le code doit commencer par @startuml et finir par @enduml")
        return v
