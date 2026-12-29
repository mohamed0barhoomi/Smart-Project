"""
Vocabulaire qui permet de lire un projet sans IA (français et anglais).

- DOMAINES, COMPETENCES, PUBLICS : libellé -> expressions qui le révèlent. « recrut* » accepte toutes les fins de mot.
  Majuscules, accents et pluriels simples sont ignorés.
- TECHNOLOGIES : libellé -> expression régulière. Une technologie n'est retenue que si elle est NOMMÉE dans le projet :
  on ne déduit jamais « React » de « application web ».

Pour enrichir le dictionnaire, ajoutez une ligne : les profils enregistrés se recalculent d'eux-mêmes.
"""

DOMAINES = {
    "recrutement": ("Recrutement et emploi", [
        "recrut*", "recruit*", "emploi", "offre de stage", "stage", "stagiaire", "internship", "job", "hiring", "carriere", "career",
        "candidat*", "candidate", "applicant", "curriculum vitae", "cv", "resume parsing", "talent", "ressource humaine", "human resource"]),
    "education": ("Éducation et formation", [
        "etudiant", "student", "eleve", "pupil", "ecole", "school", "universit*", "enseign*", "teacher", "teaching", "scolaire", "scolarite",
        "cours en ligne", "course", "e learning", "elearning", "apprenant", "learner", "classe virtuelle", "classroom", "bulletin de note",
        "emploi du temps", "timetable", "examen", "exam", "pedagog*", "formation professionnelle", "education", "educatif", "educational"]),
    "commerce": ("Commerce et vente en ligne", [
        "e commerce", "ecommerce", "boutique", "shop", "online store", "panier", "shopping cart", "cart", "catalogue de produit", "product catalog*",
        "vente en ligne", "marketplace", "place de marche", "commande client", "passer commande", "checkout", "acheteur", "buyer", "vendeur",
        "seller", "code promo", "retail", "commercant"]),
    "sante": ("Santé", [
        "sante", "health", "healthcare", "patient", "medecin", "doctor", "physician", "medical*", "medicament", "medication", "clinique",
        "clinic", "clinical", "hopital", "hopitaux", "hospital", "diagnosti*", "maladie", "disease", "dossier patient", "teleconsultation", "telemedecine",
        "telemedicine", "pharmac*", "infirmier", "nurse", "radiolog*", "ordonnance"]),
    "finance": ("Finance et comptabilité", [
        "finance", "financier", "financiere", "financial", "comptab*", "accounting", "budget*", "depense", "expense", "revenu mensuel", "income",
        "facturation", "facture", "invoic*", "banque", "bank", "banking", "bancaire", "credit", "loan", "epargne", "saving", "tresorerie",
        "cash flow", "investiss*", "investment", "portefeuille d investissement", "assurance", "insurance", "fiscal*"]),
    "logistique": ("Logistique et transport", [
        "logisti*", "livraison", "delivery", "livreur", "entrepot", "warehouse", "transport*", "flotte", "fleet", "expedition", "shipping", "shipment",
        "itineraire", "covoiturage", "ride sharing"]),
    "tourisme": ("Tourisme et hôtellerie", [
        "touris*", "hotel*", "voyage*", "travel", "reservation de chambre", "room booking", "agence de voyage", "guide touristique", "restaurant"]),
    "agriculture": ("Agriculture", ["agricol*", "agricult*", "agritech", "culture agricole", "crop", "farm*", "irrigation", "elevage", "parcelle"]),
    "immobilier": ("Immobilier", ["immobili*", "real estate", "locataire", "tenant", "bail", "agence immobiliere", "property listing"]),
    "industrie": ("Industrie", ["usine", "factory", "production industrielle", "manufactur*", "maintenance predictive", "predictive maintenance",
                                "chaine de production", "scada", "automate industriel"]),
    "energie_environnement": ("Énergie et environnement", [
        "energie", "energy", "consommation electrique", "photovolta*", "solaire", "solar", "environnement*", "recyclage", "recycling", "dechet",
        "waste", "carbon*", "pollution"]),
    "public": ("Services publics", ["service public", "administration publique", "municipalit*", "commune", "citoyen", "citizen", "e gouvernement",
                                    "egovernment", "e government", "collectivite"]),
    "gestion_entreprise": ("Gestion d'entreprise", ["erp", "crm", "gestion de projet", "project management", "gestion de stock", "inventory",
                                                    "relation client", "customer relationship", "gestion commerciale", "gestion des employe", "workflow"]),
    "media_social": ("Médias et réseaux sociaux", ["reseau social", "social network", "social media", "streaming", "podcast", "blog",
                                                   "partage de photo", "communaute en ligne", "online community", "journal en ligne"]),
}

COMPETENCES = {
    # Intelligence artificielle et données
    "Intelligence artificielle": ["intelligence artificielle", "artificial intelligence", "modele ia", "assistant ia", "via ia", "par ia",
                                  "ai powered", "ai assistant", "ai model", "ai based", "ai driven"],
    "Machine learning": ["machine learning", "apprentissage automatique", "modele predictif", "predictive model", "prediction", "predire", "predict"],
    "Deep learning": ["deep learning", "apprentissage profond", "reseau de neurone", "neural network"],
    "Traitement du langage naturel": ["natural language processing", "nlp", "traitement du langage naturel", "traitement automatique du langage",
                                      "analyse de cv", "analyse les cv", "analyze cv", "competence du cv", "parsing de cv", "resume parsing",
                                      "analyse de texte", "text analysis", "chatbot", "agent conversationnel", "analyse de sentiment",
                                      "sentiment analysis", "resume automatique"],
    "Vision par ordinateur": ["computer vision", "vision par ordinateur", "reconnaissance d image", "image recognition", "analyse d image",
                              "image analysis", "imagerie medicale", "medical imaging", "medical image", "reconnaissance faciale", "ocr", "radiographie"],
    "Systèmes de recommandation": ["systeme de recommandation", "recommendation system", "recommender system", "recommandation", "recommendation", "recommande", "recommander", "recommend*", "suggestion personnalisee", "personalized suggestion",
                                   "matching", "mise en correspondance"],
    "Analyse de données": ["analyse de donnee", "analyse des donnee", "data analysis", "analytic*", "statistique", "statistic", "tableau de bord",
                           "dashboard", "business intelligence", "reporting", "indicateur de performance", "kpi"],
    "Big data": ["big data", "megadonnee", "data warehouse", "entrepot de donnee", "data lake"],
    # Développement
    "Développement web": ["developpement web", "web development", "web based", "application web", "web application", "web app", "plateforme web", "web platform", "site web", "website",
                          "portail web", "responsive", "navigateur"],
    "Développement mobile": ["developpement mobile", "mobile development", "application mobile", "mobile app", "mobile application", "android", "ios", "app mobile", "appli mobile"],
    "API et intégration": ["api", "integration avec", "webhook", "service tiers", "third party", "interoperabilit*", "synchronisation avec"],
    "UX": ["experience utilisateur", "user experience", "ux", "ergonom*", "accessibilite", "accessibility", "wcag"],
    # Fonctions
    "Paiement en ligne": ["paiement en ligne", "online payment", "e payment", "paiement", "payment", "carte bancaire", "credit card", "payer en ligne", "pay online", "pay for", "wallet", "portefeuille electronique",
                          "passerelle de paiement"],
    "Commerce en ligne": ["e commerce", "ecommerce", "panier", "shopping cart", "boutique en ligne", "online store", "marketplace", "place de marche"],
    "Gestion documentaire": ["gestion documentaire", "document management", "gestion de document", "archivage", "signature electronique",
                             "electronic signature", "stocker des document"],
    "Moteur de recherche": ["moteur de recherche", "search engine", "recherche multicritere", "multicriteria search", "recherche avancee",
                            "advanced search", "recherche plein texte", "full text search"],
    "Messagerie et notifications": ["notification", "messagerie", "messaging", "chat en temps reel", "real time chat", "sms", "rappel automatique"],
    "Visioconférence": ["visioconference", "video conference", "videoconferenc*", "teleconsultation", "appel video", "video call", "classe virtuelle"],
    "Géolocalisation": ["geolocalis*", "geolocation", "gps", "carte interactive", "interactive map", "suivi en temps reel des livraison"],
    "Internet des objets": ["iot", "internet des objet", "internet of thing", "capteur", "sensor", "objet connecte", "wearable"],
    "Blockchain": ["blockchain", "smart contract", "contrat intelligent"],
    "Gestion comptable et financière": ["comptab*", "accounting", "facturation", "invoicing", "rapprochement bancaire", "bank reconciliation",
                                        "gestion budgetaire", "budget management", "bilan financier", "suivi des depense", "expense tracking"],
    "Gestion scolaire": ["gestion scolaire", "school management", "student information system", "emploi du temps", "bulletin de note",
                         "suivi des absence"],
    "Gestion d'entreprise (ERP, CRM)": ["erp", "crm", "gestion de la relation client", "customer relationship management",
                                       "gestion de stock", "inventory management"],
    # Exploitation
    "Cybersécurité": ["cybersecurite", "cybersecurity", "cybersecurit*", "chiffrement", "chiffre de bout en bout", "encrypt*", "authentification forte", "mfa",
                      "authentification a deux facteur", "two factor", "2fa", "oauth*", "bcrypt", "authentification securisee",
                      "secure authentication", "detection de fraude", "fraud detection"],
    "Protection des données": ["protection des donnee personnelle", "protection des donnee", "data protection", "rgpd", "gdpr", "hipaa", "donnee personnelle", "personal data", "donnee de sante", "health data", "confidentialite",
                               "privacy", "donnee sensible", "sensitive data"],
    "Cloud": ["cloud", "saas", "serverless"],
    "Haute disponibilité": ["haute disponibilite", "high availability", "disponibilite haute", "scalabilit*", "scalable", "montee en charge",
                            "tolerance aux panne", "load balancing"],
    "DevOps": ["devops", "integration continue", "continuous integration", "ci cd", "conteneur", "microservice"],
    "Multilinguisme": ["multilingu*", "plusieurs langue", "internationalisation", "multi langue"],
}

# Mots que tout projet peut employer (« plateforme cloud innovante avec IA ») : sans domaine ni besoin concret, ils ne disent pas quoi chercher
COMPETENCES_GENERALES = {"Intelligence artificielle", "Cloud", "Big data", "Développement web", "Développement mobile", "UX", "Haute disponibilité", "Multilinguisme", "DevOps"}

PUBLICS = {
    "etudiants": ("Étudiants et élèves", ["etudiant", "student", "eleve", "pupil", "jeune diplome", "graduate", "apprenant", "learner"]),
    "enseignants": ("Enseignants et établissements", ["enseignant", "professeur", "teacher", "etablissement scolaire", "ecole", "school",
                                                      "universit*"]),
    "recruteurs": ("Recruteurs", ["recruteur", "recruiter", "ressource humaine", "human resource", "employeur", "employer"]),
    "entreprises": ("Entreprises", ["entreprise", "company", "companie", "pme", "business owner", "societe cliente"]),
    "patients": ("Patients", ["patient"]),
    "soignants": ("Professionnels et établissements de santé", ["medecin", "doctor", "physician", "infirmier", "nurse", "radiologue", "radiologist",
                                                                "hopital", "hopitaux", "hospital", "clinique", "clinic", "pharmacien"]),
    "commercants": ("Commerçants et vendeurs", ["vendeur", "seller", "commercant", "merchant", "marchand"]),
    "acheteurs": ("Consommateurs", ["acheteur", "buyer", "consommateur", "consumer", "shopper", "client du magasin"]),
    "financiers": ("Institutions financières", ["banque", "bank", "institution financiere", "financial institution", "comptable", "accountant",
                                                "assureur"]),
    "agriculteurs": ("Agriculteurs", ["agriculteur", "farmer"]),
    "citoyens": ("Citoyens et administrations", ["citoyen", "citizen", "administration publique", "municipalit*"]),
    "hebergeurs": ("Hôtels et hébergements", ["hotel", "hotelier", "maison d hote", "guesthouse"]),
    "industriels": ("Usines et industriels", ["usine", "factory", "factories", "industriel", "manufacturer"]),
    "boutiques_en_ligne": ("Boutiques en ligne", ["boutique en ligne", "online store", "e commercant", "site marchand"]),
}

# (?i) : majuscules indifférentes. Sans lui, la casse compte : « Excel » mais pas « excel », « React » mais pas « react ».
TECHNOLOGIES = {
    "Python": r"(?i)\bpython\b", "Django": r"(?i)\bdjango\b", "Flask": r"\bFlask\b", "FastAPI": r"(?i)\bfastapi\b",
    "JavaScript": r"(?i)\bjavascript\b|\bJS\b(?!\.)", "TypeScript": r"(?i)\btypescript\b",
    "React": r"(?i:\breact(?:js|\.js)\b)|\bReact\b(?! Native)(?! to\b)", "React Native": r"(?i)\breact native\b",
    "Angular": r"\bAngular(?:JS)?\b", "Vue": r"(?i)\bvue(?:js|\.js)\b", "Next.js": r"(?i)\bnext\.?js\b", "Node.js": r"(?i)\bnode\.?js\b",
    "Express": r"(?i)\bexpress\.?js\b", "HTML": r"(?i)\bhtml5?\b", "CSS": r"\bCSS3?\b", "Bootstrap": r"\bBootstrap\b", "Tailwind CSS": r"(?i)\btailwind\b",
    "Java": r"\bJava\b", "Spring Boot": r"(?i)\bspring ?boot\b", "Kotlin": r"(?i)\bkotlin\b", "Swift": r"\bSwift(?:UI)?\b", "Flutter": r"\bFlutter\b",
    "PHP": r"(?i)\bphp\b", "Laravel": r"(?i)\blaravel\b", "Symfony": r"(?i)\bsymfony\b", "Magento": r"(?i)\bmagento\b",
    "WordPress": r"(?i)\bwordpress\b", "Shopify": r"(?i)\bshopify\b", "PrestaShop": r"(?i)\bprestashop\b",
    "C#": r"(?i)(?<!\w)c#(?!\w)|\bcsharp\b", "C++": r"(?i)(?<!\w)c\+\+(?!\w)", ".NET": r"(?<!\w)\.NET\b|(?i:\bdotnet\b)|(?i:\basp\.net\b)",
    "Go": r"(?i)\bgolang\b|\blangage go\b", "Rust": r"\bRust\b", "Ruby on Rails": r"(?i)\bruby on rails\b",
    "SQL": r"\bSQL\b", "PostgreSQL": r"(?i)\bpostgre(?:s|sql)\b", "MySQL": r"(?i)\bmysql\b", "SQLite": r"(?i)\bsqlite\b", "Oracle": r"\bOracle\b",
    "MongoDB": r"(?i)\bmongo ?db\b", "Redis": r"(?i)\bredis\b", "Elasticsearch": r"(?i)\belastic ?search\b", "Firebase": r"(?i)\bfirebase\b",
    "TensorFlow": r"(?i)\btensorflow\b", "PyTorch": r"(?i)\bpytorch\b", "scikit-learn": r"(?i)\bscikit[- ]learn\b", "Pandas": r"\bPandas\b",
    "OpenAI": r"(?i)\bopenai\b", "Groq": r"\bGroq\b", "Docker": r"(?i)\bdocker\b", "Kubernetes": r"(?i)\bkubernetes\b|\bK8s\b",
    "AWS": r"\bAWS\b|(?i:\bamazon web services\b)", "Azure": r"\bAzure\b", "GCP": r"\bGCP\b|(?i:\bgoogle cloud\b)",
    "Stripe": r"\bStripe\b", "PayPal": r"(?i)\bpaypal\b", "Keycloak": r"(?i)\bkeycloak\b", "OAuth": r"(?i)\boauth ?(?:2(?:\.0)?)?\b",
    "Power BI": r"(?i)\bpower ?bi\b", "Excel": r"\bExcel\b", "SAP": r"\bSAP\b", "Odoo": r"(?i)\bodoo\b", "Salesforce": r"(?i)\bsalesforce\b",
    "Figma": r"\bFigma\b", "Arduino": r"(?i)\barduino\b", "Raspberry Pi": r"(?i)\braspberry pi\b", "FHIR": r"\bFHIR\b", "DICOM": r"\bDICOM\b",
    "HL7": r"\bHL7\b", "GraphQL": r"(?i)\bgraphql\b", "WebRTC": r"(?i)\bwebrtc\b", "Moodle": r"(?i)\bmoodle\b",
}
