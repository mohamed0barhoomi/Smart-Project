"""
Exemples few-shot partagés par les trois étapes (analyse -> besoins -> diagrammes).

Chaque scénario est cohérent d'une étape à l'autre. Les sorties sont des dictionnaires Python :
les tests vérifient qu'elles respectent les schémas Pydantic et les contrôles de cohérence,
pour qu'un exemple ne puisse pas apprendre au LLM un mauvais format.
"""

import json


def compact(objet):
    """JSON sans espaces : réduit le nombre de tokens (le quota gratuit Groq est de 8000 tokens/minute)."""
    return json.dumps(objet, ensure_ascii=False, separators=(",", ":"))


CABINET = {
    "entree": "Application de prise de rendez-vous pour un cabinet médical. Les patients réservent en ligne, "
              "la secrétaire valide les rendez-vous et les médecins gèrent leurs créneaux. Les données de santé sont sensibles.",
    "analyse": {
        "domaine": "Santé - gestion de rendez-vous",
        "resume": "Plateforme de réservation de rendez-vous médicaux avec validation par la secrétaire.",
        "acteurs": [
            {"nom": "Patient", "description": "Réserve et annule ses rendez-vous"},
            {"nom": "Secretaire", "description": "Valide les rendez-vous"},
            {"nom": "Medecin", "description": "Gère ses créneaux de disponibilité"},
        ],
        "entites": [
            {"nom": "Patient", "description": "Personne qui consulte", "attributs": ["nom", "email", "mot de passe"]},
            {"nom": "Medecin", "description": "Praticien du cabinet", "attributs": ["nom", "spécialité"]},
            {"nom": "Creneau", "description": "Plage horaire proposée par un médecin", "attributs": ["début", "fin", "disponible"]},
            {"nom": "RendezVous", "description": "Réservation d'un créneau par un patient", "attributs": ["date", "statut"]},
        ],
        "actions": [
            {"acteur": "Patient", "action": "prendre un rendez-vous", "entite": "RendezVous"},
            {"acteur": "Patient", "action": "annuler un rendez-vous", "entite": "RendezVous"},
            {"acteur": "Secretaire", "action": "valider un rendez-vous", "entite": "RendezVous"},
            {"acteur": "Medecin", "action": "gérer ses créneaux", "entite": "Creneau"},
        ],
        "contraintes": ["Les données de santé sont sensibles"],
        "suffisant": True,
        "questions_clarification": [],
    },
    "besoins": {
        "besoins_fonctionnels": [
            {"id": "BF1", "titre": "Prendre un rendez-vous en ligne", "priorite_moscow": "must", "acteurs": ["Patient"],
             "description": "Le système doit permettre à un patient de réserver un créneau disponible auprès d'un médecin."},
            {"id": "BF2", "titre": "Annuler un rendez-vous", "priorite_moscow": "should", "acteurs": ["Patient", "Secretaire"],
             "description": "Le système doit permettre à un patient ou à la secrétaire d'annuler un rendez-vous et de libérer le créneau."},
            {"id": "BF3", "titre": "Gérer les créneaux de disponibilité", "priorite_moscow": "must", "acteurs": ["Medecin"],
             "description": "Le système doit permettre à un médecin de créer, modifier et supprimer ses créneaux."},
            {"id": "BF4", "titre": "Valider un rendez-vous", "priorite_moscow": "should", "acteurs": ["Secretaire"],
             "description": "Le système doit permettre à la secrétaire de confirmer ou de refuser une demande de rendez-vous."},
            {"id": "BF5", "titre": "Authentifier les utilisateurs", "priorite_moscow": "must", "acteurs": ["Patient", "Secretaire", "Medecin"],
             "description": "Le système doit exiger une authentification avant toute action sur les rendez-vous."},
        ],
        "besoins_non_fonctionnels": [
            {"id": "BNF1", "titre": "Temps de réponse de l'affichage des créneaux", "categorie": "performance", "priorite_moscow": "should",
             "description": "L'affichage des créneaux disponibles doit rester rapide.",
             "critere_mesurable": "95 % des requêtes < 2 s avec 200 utilisateurs simultanés"},
            {"id": "BNF2", "titre": "Protection des données de santé", "categorie": "securite", "priorite_moscow": "must",
             "description": "Les données personnelles et de santé doivent être protégées en transit et au repos.",
             "critere_mesurable": "TLS 1.2 minimum, mots de passe hachés (bcrypt, coût >= 12)"},
            {"id": "BNF3", "titre": "Disponibilité du service", "categorie": "fiabilite", "priorite_moscow": "should",
             "description": "La plateforme doit être accessible pendant les heures d'ouverture du cabinet.",
             "critere_mesurable": "disponibilité >= 99,5 % par mois"},
            {"id": "BNF4", "titre": "Simplicité de la prise de rendez-vous", "categorie": "utilisabilite", "priorite_moscow": "could",
             "description": "Un patient novice doit réserver sans aide.",
             "critere_mesurable": "réservation en <= 4 clics et < 3 minutes pour 90 % des testeurs"},
        ],
    },
    "diagrammes": {
        "usecase": {
            "acteurs": ["Patient", "Secretaire", "Medecin"],
            "cas": [
                {"id": "UC1", "nom": "Prendre un rendez-vous", "acteurs": ["Patient"], "besoins": ["BF1"]},
                {"id": "UC2", "nom": "Annuler un rendez-vous", "acteurs": ["Patient", "Secretaire"], "besoins": ["BF2"]},
                {"id": "UC3", "nom": "Gérer les créneaux", "acteurs": ["Medecin"], "besoins": ["BF3"]},
                {"id": "UC4", "nom": "Valider un rendez-vous", "acteurs": ["Secretaire"], "besoins": ["BF4"]},
                {"id": "UC5", "nom": "S'authentifier", "acteurs": ["Patient", "Secretaire", "Medecin"], "besoins": ["BF5"]},
            ],
            "relations": [
                {"de": "UC1", "vers": "UC5", "type": "include"},
                {"de": "UC3", "vers": "UC5", "type": "include"},
            ],
        },
        "classes": {
            "classes": [
                {"nom": "Patient",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "nom", "type": "String"}, {"nom": "email", "type": "String"}],
                 "methodes": [{"nom": "reserver", "parametres": "creneau : Creneau", "retour": "RendezVous"},
                              {"nom": "annuler", "parametres": "rdv : RendezVous", "retour": "void"}]},
                {"nom": "Medecin",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "nom", "type": "String"}, {"nom": "specialite", "type": "String"}],
                 "methodes": [{"nom": "ajouterCreneau", "parametres": "debut : DateTime, fin : DateTime", "retour": "Creneau"}]},
                {"nom": "Creneau",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "debut", "type": "DateTime"},
                               {"nom": "fin", "type": "DateTime"}, {"nom": "disponible", "type": "boolean"}],
                 "methodes": []},
                {"nom": "RendezVous",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "date", "type": "Date"}, {"nom": "statut", "type": "String"}],
                 "methodes": [{"nom": "confirmer", "retour": "void"}, {"nom": "annuler", "retour": "void"}]},
            ],
            "relations": [
                {"de": "Patient", "vers": "RendezVous", "type": "association", "label": "prend", "multiplicite_de": "1", "multiplicite_vers": "0..*"},
                {"de": "Medecin", "vers": "Creneau", "type": "composition", "label": "propose", "multiplicite_de": "1", "multiplicite_vers": "0..*"},
                {"de": "Creneau", "vers": "RendezVous", "type": "association", "label": "réservé par", "multiplicite_de": "1", "multiplicite_vers": "0..1"},
            ],
        },
    },
}

VELOS = {
    "entree": "Location de vélos en libre-service : les utilisateurs louent un vélo dans une station et le rendent dans une autre. "
              "Un technicien répare les vélos signalés en panne.",
    "analyse": {
        "domaine": "Mobilité - location de vélos",
        "resume": "Service de vélos en libre-service avec suivi des locations et de la maintenance.",
        "acteurs": [
            {"nom": "Utilisateur", "description": "Loue et rend des vélos"},
            {"nom": "Technicien", "description": "Répare les vélos en panne"},
        ],
        "entites": [
            {"nom": "Utilisateur", "description": "Client du service", "attributs": ["nom", "email"]},
            {"nom": "Velo", "description": "Vélo du parc", "attributs": ["numéro", "état"]},
            {"nom": "Station", "description": "Point de dépôt et de retrait", "attributs": ["nom", "capacité"]},
            {"nom": "Location", "description": "Emprunt d'un vélo", "attributs": ["début", "fin"]},
        ],
        "actions": [
            {"acteur": "Utilisateur", "action": "louer un vélo", "entite": "Location"},
            {"acteur": "Utilisateur", "action": "rendre un vélo", "entite": "Location"},
            {"acteur": "Utilisateur", "action": "signaler une panne", "entite": "Velo"},
            {"acteur": "Technicien", "action": "réparer un vélo", "entite": "Velo"},
        ],
        "contraintes": [],
        "suffisant": True,
        "questions_clarification": [],
    },
    "besoins": {
        "besoins_fonctionnels": [
            {"id": "BF1", "titre": "Louer un vélo", "priorite_moscow": "must", "acteurs": ["Utilisateur"],
             "description": "Le système doit permettre à un utilisateur de débloquer un vélo disponible dans une station."},
            {"id": "BF2", "titre": "Rendre un vélo", "priorite_moscow": "must", "acteurs": ["Utilisateur"],
             "description": "Le système doit enregistrer le retour d'un vélo dans une station disposant d'une place libre."},
            {"id": "BF3", "titre": "Signaler une panne", "priorite_moscow": "should", "acteurs": ["Utilisateur"],
             "description": "Le système doit permettre à un utilisateur de signaler un vélo défectueux pendant ou après la location."},
            {"id": "BF4", "titre": "Réparer un vélo signalé", "priorite_moscow": "should", "acteurs": ["Technicien"],
             "description": "Le système doit permettre à un technicien de consulter les vélos en panne et de les remettre en service."},
        ],
        "besoins_non_fonctionnels": [
            {"id": "BNF1", "titre": "Rapidité du déblocage d'un vélo", "categorie": "performance", "priorite_moscow": "must",
             "description": "Le déblocage doit suivre immédiatement la demande de l'utilisateur.",
             "critere_mesurable": "déblocage en < 3 s pour 99 % des demandes"},
            {"id": "BNF2", "titre": "Sécurisation des paiements", "categorie": "securite", "priorite_moscow": "must",
             "description": "Les données de paiement ne doivent jamais être stockées par l'application.",
             "critere_mesurable": "100 % des paiements via un prestataire certifié PCI-DSS"},
            {"id": "BNF3", "titre": "Fonctionnement sur mobile", "categorie": "portabilite", "priorite_moscow": "should",
             "description": "L'application doit fonctionner sur les smartphones courants.",
             "critere_mesurable": "Android >= 10 et iOS >= 15"},
        ],
    },
    "diagrammes": {
        "usecase": {
            "acteurs": ["Utilisateur", "Technicien"],
            "cas": [
                {"id": "UC1", "nom": "Louer un vélo", "acteurs": ["Utilisateur"], "besoins": ["BF1"]},
                {"id": "UC2", "nom": "Rendre un vélo", "acteurs": ["Utilisateur"], "besoins": ["BF2"]},
                {"id": "UC3", "nom": "Signaler une panne", "acteurs": ["Utilisateur"], "besoins": ["BF3"]},
                {"id": "UC4", "nom": "Réparer un vélo", "acteurs": ["Technicien"], "besoins": ["BF4"]},
            ],
            "relations": [{"de": "UC3", "vers": "UC1", "type": "extend"}],
        },
        "classes": {
            "classes": [
                {"nom": "Utilisateur",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "nom", "type": "String"}, {"nom": "email", "type": "String"}],
                 "methodes": [{"nom": "louer", "parametres": "velo : Velo", "retour": "Location"}]},
                {"nom": "Technicien",
                 "attributs": [{"nom": "id", "type": "int"}, {"nom": "nom", "type": "String"}],
                 "methodes": [{"nom": "reparer", "parametres": "velo : Velo", "retour": "void"}]},
                {"nom": "Velo",
                 "attributs": [{"nom": "numero", "type": "String"}, {"nom": "etat", "type": "String"}],
                 "methodes": [{"nom": "signalerPanne", "retour": "void"}]},
                {"nom": "Station",
                 "attributs": [{"nom": "nom", "type": "String"}, {"nom": "capacite", "type": "int"}],
                 "methodes": [{"nom": "placesLibres", "retour": "int"}]},
                {"nom": "Location",
                 "attributs": [{"nom": "debut", "type": "DateTime"}, {"nom": "fin", "type": "DateTime"}],
                 "methodes": [{"nom": "terminer", "retour": "void"}]},
            ],
            "relations": [
                {"de": "Utilisateur", "vers": "Location", "type": "association", "label": "effectue", "multiplicite_de": "1", "multiplicite_vers": "0..*"},
                {"de": "Velo", "vers": "Location", "type": "association", "label": "concerne", "multiplicite_de": "1", "multiplicite_vers": "0..*"},
                {"de": "Station", "vers": "Velo", "type": "agregation", "label": "héberge", "multiplicite_de": "0..1", "multiplicite_vers": "0..*"},
                {"de": "Technicien", "vers": "Velo", "type": "association", "label": "répare", "multiplicite_de": "0..*", "multiplicite_vers": "0..*"},
            ],
        },
    },
}

EXEMPLES = [CABINET, VELOS]

# Exemple de prompt trop vague : montre quand NE PAS générer
EXEMPLE_VAGUE = {
    "entree": "Je veux une application pour mon entreprise.",
    "analyse": {
        "domaine": "Indéterminé",
        "resume": "Le prompt ne permet pas d'identifier le domaine ni les fonctionnalités attendues.",
        "acteurs": [], "entites": [], "actions": [], "contraintes": [],
        "suffisant": False,
        "questions_clarification": [
            "Quelle est l'activité de votre entreprise et quel problème l'application doit-elle résoudre ?",
            "Qui utilisera l'application (clients, employés, administrateurs) ?",
            "Quelles sont les 3 à 5 fonctionnalités principales attendues ?",
        ],
    },
}
