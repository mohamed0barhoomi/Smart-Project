"""
Prompts du pipeline IA, centralisés ici et versionnés.

Pour modifier le comportement de l'IA : éditez les fichiers de ce dossier, puis incrémentez VERSION
(elle est enregistrée dans les journaux pour savoir quelle version de prompt a produit un résultat).

    systeme.py     rôle de l'IA et règles UML communes
    analyse.py     étape 1 : analyse du prompt (domaine, acteurs, entités, actions, contraintes)
    besoins.py     étape 2 : besoins fonctionnels et non fonctionnels
    diagrammes.py  étape 3 : modèle des diagrammes (cas d'utilisation et classes)
    correction.py  messages de correction (schéma invalide, PlantUML invalide, incohérences)
    exemples.py    exemples few-shot partagés (validés par les tests)
"""
VERSION = "2.1.0"
