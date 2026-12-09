"""Étape 3 : modèle des diagrammes UML (schéma ai.schemas.Diagrammes). Le PlantUML est produit par le code (ai/rendu.py)."""
from .exemples import VELOS, compact
from .systeme import REGLES_UML, ROLE

CONSIGNE = """ÉTAPE 3 : DIAGRAMMES
À partir de l'analyse ET des besoins fonctionnels (pas du texte brut), décris deux diagrammes en JSON.
Le code PlantUML sera généré automatiquement à partir de ton JSON : ne produis pas de PlantUML.

DIAGRAMME DE CAS D'UTILISATION
- Chaque acteur de l'analyse qui apparaît dans les besoins devient un acteur ; chaque acteur est relié à au moins un cas.
- Chaque BF est couvert par AU MOINS UN cas d'utilisation : renseigne "besoins": ["BF1", ...] sur le cas qui le réalise.
- Ids UC1, UC2, ... ; les relations include/extend utilisent ces ids.

DIAGRAMME DE CLASSES
- Chaque entité de l'analyse devient une classe (plus, si nécessaire, une classe d'association). Pas d'invention hors périmètre.
- Attributs typés, méthodes dérivées des actions (avec paramètres et retour), relations avec multiplicités.
- Aucune classe orpheline : chaque classe participe à au moins une relation. Aucun doublon.

""" + REGLES_UML + """

Format JSON attendu :
{
  "usecase": {
    "acteurs": ["Acteur"],
    "cas": [{"id": "UC1", "nom": "Verbe + complément", "acteurs": ["Acteur"], "besoins": ["BF1"]}],
    "relations": [{"de": "UC1", "vers": "UC2", "type": "include|extend"}]
  },
  "classes": {
    "classes": [{"nom": "Classe", "attributs": [{"nom": "id", "type": "int", "visibilite": "-"}],
                 "methodes": [{"nom": "faire", "parametres": "x : int", "retour": "void", "visibilite": "+"}]}],
    "relations": [{"de": "A", "vers": "B", "type": "association|heritage|composition|agregation",
                   "label": "verbe", "multiplicite_de": "1", "multiplicite_vers": "0..*"}]
  }
}"""


def _entree(analyse, besoins):
    return "Analyse :\n" + compact(analyse) + "\n\nBesoins fonctionnels :\n" + compact(
        [{"id": b["id"], "titre": b["titre"], "acteurs": b["acteurs"]} for b in besoins["besoins_fonctionnels"]])


def construire_messages(analyse_json, besoins_fonctionnels_json):
    messages = [{"role": "system", "content": ROLE + "\n\n" + CONSIGNE}]
    for ex in (VELOS,):  # un seul exemple : économise des tokens
        messages.append({"role": "user", "content": _entree(ex["analyse"], ex["besoins"])})
        messages.append({"role": "assistant", "content": compact(ex["diagrammes"])})
    messages.append({"role": "user", "content": "Analyse :\n" + analyse_json + "\n\nBesoins fonctionnels :\n" + besoins_fonctionnels_json})
    return messages
