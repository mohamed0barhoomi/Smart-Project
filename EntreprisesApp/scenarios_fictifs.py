"""
Projets FICTIFS, qui servent uniquement à éprouver le moteur de recommandation. Les organisations, elles, sont réelles.

CALIBRAGE : lus pendant l'écriture des règles. CONTROLE : écrits avant de voir le moindre résultat ; leur premier passage a servi de mesure, puis à corriger les règles.
FINAL : écrits après la première version des règles, évalués une fois, puis lus eux aussi pour les corriger.
NEGATIFS : projets pour lesquels presque rien ne doit être proposé.
Aucun de ces projets ne mesure donc la qualité : pour cela, voir la partie « evaluation » de donnees/evaluation_recommandations.json.
Chaque projet : (nom, description, [(besoin, priorité MoSCoW)]).
"""
from .profil_projet import POIDS_DESCRIPTION, POIDS_MOSCOW, POIDS_NOM, Passage

CALIBRAGE = {
    "recrutement": ("SkillBridge (scénario)", "Plateforme web qui relie étudiants, jeunes diplômés et recruteurs. Elle analyse les CV et recommande des offres de stage.", [
        ("Déposer un CV et en extraire les compétences par intelligence artificielle", "must"), ("Publier une offre de stage", "must"),
        ("Recommander les offres adaptées au profil", "must"), ("Suivre les candidatures", "should"), ("Recevoir des notifications", "could")]),
    "commerce": ("Boutique en ligne (scénario)", "Online store with a product catalog, a shopping cart and credit card payment. Sellers follow their orders on a dashboard.", [
        ("Payer en ligne par carte bancaire", "must"), ("Gérer le catalogue de produits", "must"), ("Suivre la livraison des commandes", "should"),
        ("Afficher les statistiques de vente", "should"), ("Application mobile pour les acheteurs", "could")]),
    "sante": ("Aide au diagnostic (scénario)", "AI-powered web application that helps doctors read medical images of patients. Health data must stay private (GDPR).", [
        ("Analyser une radiographie par vision par ordinateur", "must"), ("Protéger les données de santé des patients", "must"),
        ("Conserver le dossier patient", "should"), ("Héberger la solution dans le cloud", "should")]),
    "education": ("Gestion scolaire (scénario)", "Application de gestion scolaire : les enseignants saisissent les examens, les élèves consultent leur emploi du temps.", [
        ("Suivre les absences des élèves", "must"), ("Publier les bulletins de notes", "must"), ("Informer les parents par notification", "should"),
        ("Partager des cours en ligne", "could")]),
    "finance": ("Suivi financier (scénario)", "Application mobile de suivi des dépenses et du budget, avec facturation et rapprochement bancaire pour les comptables.", [
        ("Créer et envoyer une facture", "must"), ("Suivre les dépenses par catégorie", "must"), ("Prévoir la trésorerie avec un modèle prédictif", "should"),
        ("Protéger les données par authentification forte", "must")]),
}

CONTROLE = {
    "tourisme": ("Séjours chez l'habitant (contrôle)", "Site web de réservation de chambres dans des maisons d'hôtes en Tunisie, avec des activités locales pour les voyageurs.", [
        ("Réserver un séjour et payer en ligne", "must"), ("Proposer des activités touristiques", "should"), ("Recommander des séjours selon les goûts du voyageur", "could")]),
    "agriculture": ("Irrigation connectée (contrôle)", "Application mobile pour les agriculteurs : des capteurs mesurent l'humidité du sol et le système pilote l'irrigation des parcelles.", [
        ("Collecter les mesures des capteurs", "must"), ("Prévoir le besoin en eau", "should"), ("Stocker les mesures dans le cloud", "should")]),
    "logistique": ("Livraison du dernier kilomètre (contrôle)", "Plateforme de livraison pour les boutiques en ligne : les livreurs suivent leur itinéraire et les clients localisent leur colis.", [
        ("Suivre la livraison en temps réel sur une carte interactive", "must"), ("Prévenir le client par SMS", "should"), ("Tableau de bord des livraisons", "should")]),
    "energie": ("Énergie des usines (contrôle)", "Plateforme web qui aide les usines à suivre leur consommation électrique grâce à des compteurs connectés et à réduire leur facture.", [
        ("Collecter les mesures des capteurs", "must"), ("Tableau de bord de la consommation d'énergie", "must"), ("Prédire les pics de consommation", "should"),
        ("Héberger les données dans le cloud", "should")]),
    "pharmacie": ("Pharmacies en ligne (contrôle)", "Mobile app that lets patients find a pharmacy, send their prescription and reserve their medication. Pharmacies manage their stock.", [
        ("Locate pharmacies on an interactive map", "must"), ("Pay online", "should"), ("Send SMS reminders to patients", "should"), ("Protect health data", "must")]),
}

FINAL = {
    "maintenance": ("Maintenance d'usine (final)", "Application web de gestion de la maintenance pour les usines : planifier les interventions et prédire les pannes des machines.", [
        ("Collecter les données des capteurs des machines", "must"), ("Planifier les interventions des techniciens", "must"), ("Maintenance prédictive par machine learning", "should"),
        ("Application mobile pour les techniciens", "should")]),
    "cours": ("Apprendre à programmer (final)", "Online course platform where students learn programming with videos, exercises and an AI tutor that recommends the next lesson.", [
        ("Follow an online course", "must"), ("Take an exam and get a certificate", "should"), ("Pay for a course online", "should"), ("Recommend lessons", "must")]),
}


NEGATIFS = {
    "vitrine": ("Site vitrine (négatif)", "Site vitrine d'un cabinet d'architecture pour présenter ses réalisations. Pas de paiement, pas d'intelligence artificielle.", [
        ("Afficher les réalisations avec des photos", "must"), ("Envoyer un message par le formulaire de contact", "should")]),
}


def passages(scenario):
    """Mêmes passages que ceux d'un vrai projet (voir profil_projet.collecter), sans rien enregistrer."""
    nom, description, besoins = scenario
    return [Passage("Nom du projet", nom, POIDS_NOM), Passage("Description", description, POIDS_DESCRIPTION),
            *(Passage(f"BF-{i:02d}", texte, POIDS_MOSCOW[priorite]) for i, (texte, priorite) in enumerate(besoins, 1))]
