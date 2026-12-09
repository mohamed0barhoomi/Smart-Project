"""Amélioration d'un diagramme existant à partir d'une instruction de l'utilisateur (schéma ai.schemas.DiagrammeAmeliore)."""

from .exemples import compact
from .systeme import REGLES_UML, ROLE

CONSIGNE = """MODIFICATION D'UN DIAGRAMME EXISTANT
Tu reçois le code PlantUML actuel d'un diagramme et une instruction de l'utilisateur. Applique UNIQUEMENT ce qui est demandé.

RÈGLES
- Conserve à l'identique tout ce qui n'est pas concerné par l'instruction (noms, ordre, attributs, relations, style).
- N'ajoute rien qui ne soit pas demandé ou strictement nécessaire à la cohérence (ex. relier une nouvelle classe à une classe existante).
- Pas de doublon : si l'élément demandé existe déjà, modifie-le au lieu de le recréer.
- Le code renvoyé doit être un PlantUML complet et valide, de @startuml à @enduml, de même type que l'original.
- Cas d'utilisation : acteurs `actor "Nom"`, cas `usecase "Verbe + complément" as UCn` (ids uniques), include/extend via `A ..> B : <<include>>`.
- Classes : `class Nom { - attribut : Type  + methode(param : Type) : Retour }`, relations avec multiplicités (`A "1" -- "0..*" B : label`).

""" + REGLES_UML + """

TRAÇABILITÉ (diagrammes de cas d'utilisation uniquement) : si le contexte liste des besoins fonctionnels avec leur code (BF-01…),
renvoie dans "liens" pour chaque cas d'utilisation NOUVEAU ou dont le sens a changé la liste des codes des besoins qu'il couvre
(uniquement des codes de la liste fournie ; [] si aucun ne correspond). Pour un diagramme de classes, "liens" est [].

Format de réponse (JSON uniquement) :
{"plantuml": "@startuml\n...\n@enduml", "resume": "1 phrase décrivant ce qui a été modifié", "liens": [{"cas": "Nom du cas", "besoins": ["BF-01"]}]}"""

EXEMPLE_AVANT = ("@startuml\nskinparam classAttributeIconSize 0\nclass Commande {\n  - id : int\n  - total : float\n}\n"
                 "class Client {\n  - nom : String\n}\nClient \"1\" -- \"0..*\" Commande : passe\n@enduml")
EXEMPLE_APRES = ("@startuml\nskinparam classAttributeIconSize 0\nclass Commande {\n  - id : int\n  - total : float\n}\n"
                 "class Client {\n  - nom : String\n}\nclass Paiement {\n  - id : int\n  - montant : float\n  - date : Date\n"
                 "  + valider() : boolean\n}\nClient \"1\" -- \"0..*\" Commande : passe\nCommande \"1\" -- \"0..1\" Paiement : réglée par\n@enduml")


def _demande(code, instruction, contexte=""):
    texte = f"Instruction : {instruction}\n\nCode PlantUML actuel :\n{code}"
    if contexte:
        texte += f"\n\nContexte du projet (besoins fonctionnels, code : titre) :\n{contexte}"
    return texte


def construire_messages(code, instruction, contexte=""):
    return [
        {"role": "system", "content": ROLE + "\n\n" + CONSIGNE},
        {"role": "user", "content": _demande(EXEMPLE_AVANT, "ajoute une classe Paiement liée à Commande")},
        {"role": "assistant", "content": compact({"plantuml": EXEMPLE_APRES, "resume": "Ajout de la classe Paiement liée à Commande (1 à 0..1).", "liens": []})},
        {"role": "user", "content": _demande(code, instruction, contexte)},
    ]
