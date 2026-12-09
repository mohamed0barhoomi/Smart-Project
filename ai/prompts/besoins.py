"""Étape 2 : besoins fonctionnels et non fonctionnels (schéma ai.schemas.Besoins)."""
from .exemples import CABINET, compact
from .systeme import ROLE

CONSIGNE = """ÉTAPE 2 : BESOINS
À partir de l'analyse (JSON) fournie, rédige les besoins.

BESOINS FONCTIONNELS (BF1, BF2, ...) : 4 à 12. Un BF par action importante de l'analyse. Description au format
« Le système doit ... » (ou « En tant que <acteur>, je veux ... afin de ... »). Chaque BF cite les acteurs concernés (noms exacts de l'analyse).
Inclus l'authentification seulement si l'analyse mentionne des comptes ou des rôles.

BESOINS NON FONCTIONNELS (BNF1, BNF2, ...) : 3 à 8, classés par catégorie ISO 25010 parmi exactement :
performance | securite | utilisabilite | fiabilite | maintenabilite | portabilite.
Chaque BNF est MESURABLE : "critere_mesurable" contient une valeur chiffrée vérifiable
(ex. « 95 % des requêtes < 2 s », « disponibilité >= 99,5 % », « mots de passe hachés bcrypt coût >= 12 »).
Interdit : « rapide », « sécurisé », « convivial » sans chiffre. Appuie-toi sur les contraintes de l'analyse ;
pour les catégories sans contrainte, propose un critère raisonnable et standard du domaine.

Priorité MoSCoW pour chaque besoin : must | should | could | wont.

Format JSON attendu :
{
  "besoins_fonctionnels": [{"id": "BF1", "titre": "...", "description": "Le système doit ...", "acteurs": ["Acteur"], "priorite_moscow": "must"}],
  "besoins_non_fonctionnels": [{"id": "BNF1", "titre": "...", "description": "...", "categorie": "performance",
                                "critere_mesurable": "... chiffré ...", "priorite_moscow": "should"}]
}"""


def construire_messages(analyse_json):
    messages = [{"role": "system", "content": ROLE + "\n\n" + CONSIGNE}]
    for ex in (CABINET,):  # un seul exemple : économise des tokens
        messages.append({"role": "user", "content": "Analyse :\n" + compact(ex["analyse"])})
        messages.append({"role": "assistant", "content": compact(ex["besoins"])})
    messages.append({"role": "user", "content": "Analyse :\n" + analyse_json})
    return messages
