"""
Besoins techniques d'un projet, tels que les gens les écrivent (français et anglais). Sert SEULEMENT à trouver des prestataires :
les concurrents, clients, partenaires et investisseurs ne lisent pas ce fichier.

    « Régler sa commande par carte »  ->  Paiement en ligne
    « Synchronise stock with our ERP » ->  API et intégration

- BESOINS : besoin -> tournures qui le demandent vraiment. « recrut* » accepte toutes les fins de mot ; « ~ » accepte jusqu'à
  quatre mots (« payer ~ en ligne » reconnaît « payer la commande en ligne »). Majuscules, accents et pluriels sont ignorés.
- SANS_RAPPORT : phrases toutes faites à ne pas confondre avec un besoin.
- SERVICES_NOMMES : service déclaré par une organisation -> besoin auquel il répond. On traduit un libellé, on n'ajoute aucun service.
- PRODUITS_DECRITS : besoin -> tournures d'une description d'organisation qui disent que c'est son produit.
"""
import re
from functools import lru_cache

from . import profil_projet as pp

BESOINS = {
    "Paiement en ligne": [
        "paiement en ligne", "paiement ~ par carte", "paiement mobile", "paiement electronique", "paiement securise", "carte bancaire", "carte de credit", "payer ~ en ligne", "regler ~ en ligne",
        "payer ~ par carte", "regler ~ par carte", "payer ~ par telephone", "payer ~ depuis l application", "encaisser", "encaissement", "payer ~ commande", "payer ~ abonnement", "payer ~ reservation",
        "payer ~ billet", "payer ~ facture", "payer ~ cotisation", "payer ~ loyer", "payer ~ depuis ~ telephone", "portefeuille electronique",
        "online payment", "mobile payment", "card payment", "electronic payment", "payment gateway", "credit card", "debit card", "pay ~ online", "pay ~ by card", "pay ~ with ~ card", "pay ~ from ~ phone",
        "pay ~ order", "pay ~ subscription", "pay ~ booking", "pay ~ ticket", "pay ~ invoice", "pay ~ fee", "pay ~ rent", "payer ~ frais", "accept* ~ payment", "collect* ~ payment", "process* ~ payment", "take ~ payment", "charge ~ card", "e wallet"],
    "Commerce en ligne": [
        "vente en ligne", "vendre ~ en ligne", "commander ~ en ligne", "commande en ligne", "passer ~ commande", "prise de commande", "panier d achat", "sell ~ online", "order ~ online", "online order*",
        "place ~ order", "shopping cart", "online store", "boutique en ligne"],
    "Gestion d'entreprise (ERP, CRM)": [
        "erp", "crm", "gestion des commande", "traitement des commande", "traiter ~ commande", "bon de commande", "suivi des commande", "gestion de stock", "gestion des stock", "suivre ~ stock", "gestion de la relation client",
        "order management", "order processing", "process* ~ order", "purchase order", "order fulfil*", "stock management", "inventory management", "track ~ inventory", "customer relationship management"],
    "Cloud": [
        "cloud", "heberger ~ application", "heberger ~ site", "heberger ~ donnee", "heberger ~ plateforme", "heberger ~ serveur", "heberge* sur ~ serveur", "hebergement web", "hebergement securise", "hebergement ~ application",
        "hebergement ~ donnee", "hebergement ~ plateforme", "hebergement ~ site", "machine virtuelle", "centre de donnee", "sauvegarde automatique", "sauvegarde quotidienne", "sauvegarde* ~ donnee",
        "web hosting", "cloud hosting", "server hosting", "application hosting", "host* ~ application", "host* ~ app", "host* ~ platform", "host* ~ website", "host* ~ data", "hosted ~ server", "virtual machine", "data center",
        "automatic backup", "daily backup", "back* up ~ data"],
    "Cybersécurité": [
        "cybersecurite", "cybersecurity", "cyberattaque", "cyber attack", "cyberattack", "attaque informatique", "piratage", "pirate informatique", "intrusion", "rancongiciel", "ransomware", "logiciel malveillant", "malware",
        "hameconnage", "phishing", "hacker", "pare feu", "firewall", "faille de securite", "vulnerabilite", "vulnerabilit*", "audit de securite", "security audit", "test d intrusion", "penetration test*", "pentest*",
        "security breach", "data breach", "fuite de donnee", "data leak", "dark web", "security monitoring", "surveillance de la securite", "protect* ~ attack", "proteger ~ attaque", "threat detection", "securite informatique"],
    "Analyse de données": [
        "analyser ~ donnee", "traiter ~ donnee", "traitement ~ donnee", "croiser ~ donnee", "nettoyer ~ donnee", "consolider ~ donnee", "agreger ~ donnee", "exploiter ~ donnee", "exploitation ~ donnee", "science des donnee",
        "visualisation de donnee", "data processing", "data science", "data visuali*", "data pipeline", "etl", "process* ~ data", "analy* ~ data", "clean* ~ data", "aggregat* ~ data", "consolidat* ~ data", "merge ~ data", "combine ~ data", "combine ~ file", "clean ~ file", "fusionner ~ fichier", "fusionner ~ donnee",
        "extract ~ insight", "business intelligence", "big data", "data warehouse", "entrepot de donnee"],
    "Machine learning": [
        "machine learning", "apprentissage automatique", "predire", "predi* ~ demande", "predi* ~ vente", "prevoir ~ demande", "prevoir ~ vente", "prevoir ~ consommation", "prevoir ~ panne", "prevision* de ~ demande",
        "prevision* de ~ vente", "anticiper ~ demande", "anticiper ~ panne", "modele predictif", "maintenance predictive", "predict", "predicting", "prediction", "predictive model", "forecast*", "anticipate ~ demand", "detection d anomalie", "detecter ~ anomalie",
        "anomaly detection", "detect* ~ anomal*"],
    "Traitement du langage naturel": [
        "traitement du langage naturel", "natural language", "langage naturel", "chatbot", "chat bot", "agent conversationnel", "assistant virtuel", "assistant conversationnel", "virtual assistant", "conversational assistant",
        "repondre automatiquement ~ question", "answer* ~ question* automatically", "automatically answer* ~ question", "traduction automatique", "traduire automatiquement", "automatic* translat*", "machine translation",
        "resumer automatiquement", "summari* ~ document", "summari* ~ text", "summari* ~ article", "semantic search", "recherche semantique", "analyse de sentiment", "sentiment analysis", "analyser ~ avis client",
        "analyze ~ review"],
    "Vision par ordinateur": [
        "vision par ordinateur", "computer vision", "reconnaissance d image", "image recognition", "reconnaissance faciale", "face recognition", "facial recognition", "reconnaitre ~ photo", "reconnaitre ~ image",
        "identifier ~ photo", "recogni* ~ photo", "recogni* ~ picture", "recogni* ~ image", "identify ~ photo", "identify ~ picture", "identify ~ image", "analyser ~ image", "analyse d image", "analy* ~ image", "classify ~ image",
        "object detection", "detection d objet", "ocr", "lire ~ document scanne", "extraire ~ document scanne", "extract* ~ scanned", "scanned ~ document", "document ~ scanne", "read ~ scanned", "scanner ~ facture", "scan ~ receipt", "scan ~ invoice"],
    "Reconnaissance vocale": [
        "reconnaissance vocale", "reconnaissance de la parole", "synthese vocale", "commande vocale", "assistant vocal", "dictee vocale", "a la voix", "transcrire ~ audio", "transcrire ~ reunion", "transcrire ~ appel",
        "transcription ~ audio", "speech recognition", "voice recognition", "speech technology", "voice technology", "speech to text", "text to speech", "voice command", "voice assistant", "voice control*", "by voice", "transcri* ~ audio", "transcri* ~ meeting",
        "transcri* ~ call", "transcri* ~ recording"],
    "API et intégration": [
        "synchroniser ~ avec", "synchronisation ~ avec", "connecter ~ erp", "connecter ~ crm", "connecter ~ logiciel", "relier ~ logiciel", "integrer ~ logiciel", "integration avec ~ logiciel", "integration avec ~ systeme",
        "integration au systeme", "interfacer ~ avec", "interfacage", "logiciel existant", "systeme existant", "systeme d information existant", "interoperabilit*", "echanger ~ donnee ~ avec",
        "sync* ~ with", "connect* ~ to ~ erp", "connect* ~ to ~ crm", "integrat* ~ with ~ system", "integrat* ~ with ~ software", "integrat* ~ with ~ erp", "integrat* ~ with ~ crm", "system integration",
        "software integration", "existing system", "existing software", "existing erp", "legacy system", "interoperability"],
    "Géolocalisation": [
        "geolocalis*", "geolocation", "gps", "sur une carte", "carte interactive", "cartographie", "itineraire", "interactive map", "on a map", "on the map", "geographical map", "geographic map", "on an interactive map", "display ~ map", "show ~ map", "view ~ map",
        "route planning", "google map", "openstreetmap", "geocod*"],
    "Internet des objets": [
        "iot", "internet des objet", "internet of thing", "capteur", "sensor", "objet connecte", "connected device", "compteur intelligent", "compteur communicant", "smart meter", "flow meter", "water meter", "energy meter", "read ~ meter", "compteur d eau", "releve* ~ compteur", "debitmetre", "telemetrie", "telemetry", "systeme embarque",
        "embedded system", "microcontroleur", "microcontroller"],
    "Signature électronique": [
        "signature electronique", "signature numerique", "signer electroniquement", "signer ~ en ligne", "signer ~ electroniquement", "signer ~ contrat", "signer ~ bail", "signer ~ document", "signer ~ formulaire", "electronic signature", "digital signature", "e signature",
        "sign* ~ electronically", "electronically sign*", "sign ~ online", "sign ~ contract", "sign ~ lease", "sign ~ document", "sign ~ form", "sign ~ agreement", "sign ~ digitally"],
    "Messagerie et notifications": ["sms", "whatsapp", "messagerie instantanee", "instant messaging"],
    "Visioconférence": ["visioconference", "appel video", "reunion en ligne", "video conference", "videoconferenc*", "video call", "online meeting"],
}
SANS_RAPPORT = [
    "traitement ~ donnee personnelle", "traitement ~ donnee a caractere personnel", "processing of personal data", "sur une carte bancaire", "sur une carte de credit", "carte de credit d heure", "on the map of the site",
    "payer ~ en espece", "regler ~ en espece", "pay ~ in cash", "pay ~ cash"]
SERVICES_NOMMES = {
    "Centres de données": "Cloud", "Data et solutions digitales": "Analyse de données", "Intégration de logiciels": "API et intégration", "Portefeuille électronique": "Paiement en ligne"}
# Produits qui s'achètent tels quels, en plus de vocabulaire_relations.PRODUITS_AUTONOMES
PRODUITS_AUTONOMES = {"Reconnaissance vocale": "", "Signature électronique": ""}
# Savoir-faire qu'une organisation vend seul si c'est son métier et si elle ne vise aucun marché particulier
SAVOIR_FAIRE = {"Analyse de données", "Machine learning", "Traitement du langage naturel", "Vision par ordinateur"}
PRODUITS_DECRITS = {
    "Reconnaissance vocale": ["speech to text", "text to speech", "reconnaissance vocale", "speech recognition"],
    "Signature électronique": ["signature electronique", "electronically sign"],
    "Analyse de données": ["produit de donnee", "data product"],
    "Internet des objets": ["data from sensor"],
    "Vision par ordinateur": ["optical character recognition product*"],
    "Cybersécurité": ["offer cybersecurity", "propose des solution de cybersecurite"],
}
# Ce qu'une organisation dit de son métier avec d'autres mots que le libellé du besoin
METIERS_DECRITS = {"Paiement en ligne": ["portefeuille electronique", "paiement instantane", "payment aggregator"], "Traitement du langage naturel": ["semantic search", "language model", "modele de langue"], **PRODUITS_DECRITS}
# « Vision par ordinateur » couvre des métiers différents : savoir lire un texte arabe ne dit rien de l'imagerie médicale
SPECIALITES_VISION = {
    "texte": ("lecture de textes et de documents", ["ocr", "optical character", "reconnaissance de caractere", "font transcription", "handwrit*", "manuscrit", "document ~ scanne", "scanned ~ document",
                                                    "scanner ~ facture", "scan ~ invoice", "scan ~ receipt"]),
    "medical": ("imagerie médicale", ["medical image", "medical imaging", "imagerie medicale", "image medicale", "radiograph*", "radiolog*", "irm", "mri", "x ray", "echographie", "mammograph*"]),
    "visage": ("reconnaissance faciale", ["reconnaissance faciale", "facial recognition", "face recognition"]),
}
# Seuls, ces mots ne disent pas ce que le projet doit faire
_A_LA_MODE = re.compile(r"\b(?:cloud(?! hosting)|iot|big data|machine learning|data science|business intelligence|science des donnee|erp|crm|gps)\b")
_ECART = r"(?:(?!(?:zzz|so|that|because|afin|pour|car)\s)\S+\s+){0,4}?"        # sans passer à une autre proposition


def _motif(expression):
    morceaux = [pp._motif(m.strip()) for m in expression.split("~")]
    return (r"\s+" + _ECART).join(morceaux)


@lru_cache(maxsize=None)
def regex(expressions):
    """Comme pp._regex, avec « ~ » en plus. À appliquer à un texte passé par normaliser()."""
    return re.compile(r"(?<![a-z0-9+#.])(" + "|".join(_motif(e) for e in sorted(expressions, key=len, reverse=True)) + r")(?![a-z0-9+#])")


def demande(libelle, texte):
    """Vrai si ce texte (passé par normaliser) demande ce besoin. Ce que le projet exclut est retiré avant, par portee.lire()."""
    if libelle not in BESOINS:
        return False
    return bool(regex(tuple(BESOINS[libelle])).search(regex(tuple(SANS_RAPPORT)).sub(" | ", texte)))


def precis(libelle, texte):
    """Vrai si le besoin est décrit par une vraie demande, pas seulement par un mot à la mode (« une plateforme cloud »)."""
    return demande(libelle, _A_LA_MODE.sub(" | ", texte))
