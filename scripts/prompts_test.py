"""Prompts de test du pipeline IA. `attendu` = "generation" (JSON + PlantUML compilable) ou "clarification"."""

PROMPTS = {
    "bibliotheque": {
        "attendu": "generation",
        "titre": "Gestion de bibliothèque",
        "texte": (
            "Application de gestion d'une bibliothèque universitaire. Les étudiants et enseignants peuvent chercher "
            "des livres, les emprunter (maximum 5 à la fois, 3 semaines) et prolonger un prêt. Les bibliothécaires "
            "enregistrent les nouveaux livres, gèrent les retours et appliquent des pénalités en cas de retard. "
            "L'administrateur gère les comptes. Les données personnelles des lecteurs doivent être protégées et "
            "la recherche de livres doit être rapide."),
    },
    "ecommerce": {
        "attendu": "generation",
        "titre": "Boutique en ligne",
        "texte": (
            "Site e-commerce de vente de vêtements. Le client parcourt le catalogue, filtre par taille et couleur, "
            "ajoute des articles au panier, passe commande et paie par carte bancaire. Il peut suivre sa livraison "
            "et retourner un article sous 30 jours. Le gestionnaire de stock met à jour les produits et les quantités. "
            "L'administrateur consulte les statistiques de ventes. Le site doit supporter 5000 visiteurs simultanés "
            "et les paiements doivent être sécurisés."),
    },
    "hotel": {
        "attendu": "generation",
        "titre": "Réservation d'hôtel",
        "texte": (
            "Système de réservation de chambres pour une chaîne d'hôtels. Un client recherche des chambres disponibles "
            "selon la ville, les dates et le nombre de personnes, réserve, modifie ou annule sa réservation et reçoit "
            "une confirmation par e-mail. Le réceptionniste effectue le check-in et le check-out et édite la facture. "
            "Le directeur d'hôtel définit les tarifs et suit le taux d'occupation. Le système doit être accessible "
            "sur mobile et disponible en permanence."),
    },
    "vague": {
        "attendu": "clarification",
        "titre": "Prompt vague",
        "texte": "Je veux faire une application pour mon entreprise.",
    },
}
