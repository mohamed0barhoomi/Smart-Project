"""
Vocabulaire qui relie un projet et une organisation (français et anglais, mêmes règles d'écriture que vocabulaire_projet).

- FONCTIONS    : ce que fait un produit. Lu à la fois dans le projet et dans l'organisation : c'est ce qui distingue
                 un vrai concurrent d'une organisation qui travaille seulement dans le même secteur.
- COMPLEMENTS  : fonctions utiles À CÔTÉ d'un projet de ce domaine -> partenaires possibles.
- CLIENTELES   : à qui le projet dit s'adresser -> quelles organisations de la base appartiennent à ce public.
- SECTEURS     : secteur d'une fiche -> domaine (codes de vocabulaire_projet.DOMAINES).
"""

# code : (domaine, libellé, expressions)
FONCTIONS = {
    # Recrutement
    "offres_emploi": ("recrutement", "Offres d'emploi ou de stage", [
        "offre d emploi", "offre de stage", "offre pertinente", "job offer", "job listing", "job search", "job board", "job and internship offer*", "job opportunit*",
        "internship opportunit*", "internship and job opportunit*", "site d emploi", "site web d emploi", "site de recrutement", "recrutement en ligne"]),
    "cv": ("recrutement", "Dépôt ou analyse de CV", ["cvtheque", "cv", "curriculum vitae", "resume parsing"]),
    "candidatures": ("recrutement", "Suivi des candidatures", ["candidature", "applicant", "ats", "application tracking", "manage application*", "review application*",
                                                                "logiciel de recrutement"]),
    "matching_candidats": ("recrutement", "Sélection ou mise en relation des candidats", [
        "sourcing", "prequalification", "evaluation des candidat", "matching system", "matching de candidat", "suitable applicant", "talent management", "technical assessment",
        "recruitment platform", "plateforme de recrutement", "online staffing", "recommande des offre", "recommend* suitable internship*", "filter candidate"]),
    "carriere": ("recrutement", "Aide à la carrière", ["career development", "career plan", "career assistant", "plan de carriere", "job seeker", "prepare for interview*",
                                                        "preparation aux entretien"]),
    # Éducation
    "gestion_ecole": ("education", "Gestion d'établissement scolaire", ["gestion scolaire", "gestion d ecole", "gestion de l ecole", "school management", "student information system",
                                                                         "suivi des absence", "suivi des presence", "absence des eleve", "attendance", "inscription des eleve"]),
    "notes_examens": ("education", "Notes et examens", ["bulletin", "bulletin de note", "examen", "exam", "note des eleve", "gradebook"]),
    "emploi_du_temps": ("education", "Emplois du temps", ["emploi du temps", "timetable", "class schedule"]),
    "parents": ("education", "Relation avec les parents", ["relation avec les parent", "informer les parent", "communication avec les parent", "parent portal", "portail parent"]),
    "cours_en_ligne": ("education", "Cours et contenus pédagogiques en ligne", [
        "cours en ligne", "online course", "e learning", "elearning", "learning platform", "education platform", "plateforme de cours", "apprentissage ludique",
        "educational innovation", "educational sector", "practical course", "pedagogic modern learning tool", "language learning", "learning program", "lecon", "lesson"]),
    "formation": ("education", "Formation professionnelle ou numérique", ["formation en", "formation numerique", "formation professionnelle", "bootcamp"]),
    # Commerce
    "vente_en_ligne": ("commerce", "Vente de produits en ligne", [
        "boutique en ligne", "online store", "online shop", "online sale", "vente en ligne", "virtual shopping center", "magasin en ligne", "site marchand", "commerce electronique",
        "product catalog*", "catalogue de produit", "put their product on sale", "vendeur en ligne", "online auction"]),
    "panier_commandes": ("commerce", "Panier et commandes", ["panier", "shopping cart", "passer commande", "checkout", "commande en ligne", "suivi des commande", "follow their order"]),
    "place_de_marche": ("commerce", "Place de marché entre vendeurs et acheteurs", ["marketplace", "place de marche", "seller", "vendeur"]),
    # Santé
    "imagerie_medicale": ("sante", "Analyse d'images médicales", ["medical image", "medical imaging", "imagerie medicale", "radiograph*", "radiolog*", "irm"]),
    "analyse_medicale": ("sante", "Aide au diagnostic ou analyse de données médicales", ["medical data analysis", "electrocardiogram", "ecg", "aide au diagnostic", "diagnos*",
                                                                                           "detection of disease*", "analyse de donnees medicale"]),
    "dossier_patient": ("sante", "Dossier médical du patient", ["health record", "dossier patient", "dossier medical", "patient record"]),
    "soins_a_distance": ("sante", "Téléconsultation ou rendez-vous médical", ["teleconsultation", "telemedecine", "telemedicine", "telehealth", "telesante", "rendez vous medical",
                                                                                "rendez vous avec un medecin"]),
    "pharmacie": ("sante", "Outils pour les pharmacies", ["pharmacy", "pharmacie", "pharmacien"]),
    "laboratoire": ("sante", "Échanges entre laboratoires d'analyse", ["medical analysis laborator*", "laboratoire d analyse"]),
    "reeducation": ("sante", "Rééducation", ["rehabilitation", "reeducation"]),
    # Finance
    "depenses_budget": ("finance", "Suivi des dépenses et du budget", ["suivi des depense", "suit ses depense", "expense tracking", "expense management", "note de frais", "budget",
                                                                       "gestion budgetaire"]),
    "facturation": ("finance", "Facturation", ["facturation", "facture", "invoic*"]),
    "comptabilite": ("finance", "Comptabilité", ["comptabilite", "comptable", "accounting", "rapprochement bancaire", "bank reconciliation", "gestion comptable et financiere"]),
    "compte_paiement": ("finance", "Compte ou portefeuille de paiement", ["compte bancaire digital", "portefeuille electronique", "electronic wallet", "payment aggregator",
                                                                            "paiement instantane"]),
    "logiciel_bancaire": ("finance", "Logiciels pour les banques", ["core banking", "logiciel pour la banque", "logiciel financier", "banque digitale", "for financial institution",
                                                                      "banking service"]),
    "placement": ("finance", "Conseil en placement", ["investment advisory", "conseil en placement", "gain in financial market"]),
    # Logistique, tourisme, agriculture
    "livraison": ("logistique", "Livraison", ["last mile", "livraison", "delivery platform", "delivery operation", "livreur"]),
    "suivi_flotte": ("logistique", "Suivi de véhicules ou de transport", ["fleet management", "gestion de flotte", "suivi de flotte", "suivi des vehicule"]),
    "reservation_sejour": ("tourisme", "Réservation de séjours", ["booking guesthouse*", "booking of", "reservation de sejour", "reserver un sejour", "reservation de chambre", "comparateur d hotel",
                                                                    "reservation management", "maison d hote", "guesthouse"]),
    "experiences_voyage": ("tourisme", "Activités et expériences pour voyageurs", ["experience locale", "local and authentic experience", "eco travel*", "activite touristique",
                                                                                     "participant or traveler", "traveler live", "experience of all kind"]),
    "irrigation": ("agriculture", "Pilotage de l'irrigation", ["irrigation"]),
    "suivi_cultures": ("agriculture", "Suivi des cultures", ["suivi des culture", "suivi agricole", "crop monitoring", "agriculture de precision", "precision agriculture",
                                                              "reasoned agriculture"]),
    "vente_agricole": ("agriculture", "Vente de produits agricoles", ["agricultural product", "produit agricole"]),
    # Autres
    "vente_immobiliere": ("immobilier", "Vente ou location immobilière", ["real estate project", "annonce immobiliere", "vente immobiliere", "gestion locative"]),
    "production_industrielle": ("industrie", "Suivi de production industrielle", ["production line", "ligne de production", "suivi de production", "scada", "mes", "qmes"]),
    "maintenance": ("industrie", "Gestion de la maintenance", [
        "cmms", "gmao", "maintenance predictive", "predictive maintenance", "maintenance management", "gestion de la maintenance", "logiciel de maintenance", "maintenance solution",
        "planifier les intervention", "planification des intervention", "bon de travail", "work order", "predire les panne", "prediction des panne", "predict failure*"]),
    "suivi_energie": ("energie_environnement", "Suivi de la consommation d'énergie", ["gestion de l energie", "energy management", "energy monitoring", "energy consumption", "consommation electrique", "consommation d energie", "suivi de la consommation",
                                                                                        "compteur intelligent"]),
    "erp_stock": ("gestion_entreprise", "Gestion commerciale et des stocks", ["erp", "gestion de stock", "stock management", "inventory management", "crm", "gestion commerciale"]),
    "projets_equipe": ("gestion_entreprise", "Gestion de projets et travail en équipe", ["gestion de projet", "project management", "work management", "travail collaboratif"]),
    "documents": ("gestion_entreprise", "Documents et signature électronique", ["signature electronique", "electronically sign", "share sensitive document*", "gestion documentaire"]),
    "relation_citoyen": ("public", "Démarches des citoyens", ["citizen and public institution", "demarche administrative"]),
    "supervision_solaire": ("energie_environnement", "Supervision d'installations solaires", ["photovolta*", "solar energy", "energie solaire", "panneau solaire", "solar panel", "energy operator"]),
    "restauration": ("tourisme", "Commande et réservation au restaurant", ["dine in", "reservation for restaurant*", "restaurant reservation", "restaurant ordering", "reserver une table", "book a table",
                                                                             "commande au restaurant", "menu digital"]),
    # Sans domaine : la fonction désigne à elle seule un marché précis
    "securite_donnees": ("", "Surveillance des cyberattaques et des fuites de données", ["dark web", "data leak", "fuite de donnee", "cyber attack*", "cyberattack*", "cyberattaque", "cyber threat*",
                                                                                          "pentest*", "test d intrusion", "security posture", "security monitoring"]),
    "avocats": ("", "Recherche ou rendez-vous d'avocats", ["lawyer", "avocat"]),
    "garde_animaux": ("", "Garde d'animaux", ["pet sitter*", "garde d animaux"]),
    "garde_enfants": ("", "Garde d'enfants", ["garde d enfant", "babysit*", "baby sitter"]),
    "files_attente": ("", "Gestion des files d'attente", ["queue management", "file d attente"]),
    "billetterie": ("", "Billetterie", ["ticketing", "billetterie"]),
    "fidelite": ("", "Fidélité et bons de réduction", ["loyalty", "couponing", "programme de fidelite", "carte de fidelite"]),
    "affichage": ("", "Affichage dynamique", ["digital signage", "affichage dynamique"]),
    "chantiers": ("", "Suivi de chantiers ou réseau du bâtiment", ["construction project", "public work*", "suivi de chantier", "gestion de chantier"]),
    "automobile": ("", "Services ou pièces pour l'automobile", ["automotive service*", "auto part", "piece auto", "garage automobile", "entretien automobile"]),
    "repas_dietetiques": ("", "Repas et régimes personnalisés", ["diet meal", "meal plan", "plan alimentaire", "regime alimentaire"]),
    "jeux_video": ("", "Jeux vidéo", ["video game", "jeu video"]),
    "engagement_rse": ("", "Suivi des actions RSE", ["csr", "rse"]),
    "recharge_vehicules": ("", "Recharge de véhicules électriques", ["vehicle charging", "borne de recharge", "charging station"]),
    "blanchisserie": ("", "Blanchisserie", ["laundry", "blanchisserie", "pressing"]),
}
# Deux façons de faire la même chose : enseigner en ligne ou en salle
FONCTIONS_VOISINES = [{"cours_en_ligne", "formation"}]

# Ce qui est enseigné. Deux plateformes de cours ne sont concurrentes que si elles enseignent la même chose.
MATIERES = {
    "programmation": ("programmation et développement logiciel", ["programmation", "programming", "apprendre a coder", "learn to code", "coding", "developpement logiciel", "software development",
                                                                   "developpement web", "web development"]),
    "cybersecurite": ("cybersécurité", ["cybersecurite", "cybersecurity", "ethical hacking"]),
    "donnees_ia": ("données et intelligence artificielle", ["data science", "science des donnee", "formation en intelligence artificielle", "formation en ia", "learn artificial intelligence", "learn ai"]),
    "design": ("design", ["design graphique", "graphic design", "formation en design"]),
    "marketing": ("marketing", ["marketing digital", "digital marketing", "formation en marketing"]),
    "langues": ("langues", ["language learning", "apprendre l anglais", "learn english", "cours d anglais", "apprendre une langue", "langue etrangere", "foreign language", "apprendre le francais",
                             "learn french", "grammaire", "grammar"]),
    "medecine": ("médecine et santé", ["medical education", "medicine", "medecine", "anatom*", "science infirmiere", "nursing"]),
    "scolaire": ("programme scolaire (primaire, collège, lycée)", ["k12", "primaire", "college", "lycee", "baccalaureat", "soutien scolaire", "primary school", "high school"]),
    "talents_enfants": ("talents des enfants", ["talent of children"]),
    "bourse": ("placements et bourse", ["financial market", "bourse", "trading", "forex"]),
}
MATIERES_PROFESSIONNELLES = {"programmation", "cybersecurite", "donnees_ia", "design", "marketing"}
DISCIPLINE_DE_LA_MATIERE = {"programmation": "informatique", "cybersecurite": "informatique", "donnees_ia": "informatique", "langues": "langues", "medecine": "medecine", "design": "design",
                            "marketing": "gestion", "bourse": "gestion"}          # code de specialites.DISCIPLINES
# À qui le produit s'adresse, pour les produits éducatifs
PUBLICS_COURS = {
    "enfants": ("enfants et scolaires", ["enfant", "children", "kid", "k12", "eleve", "pupil", "aged 5"]),
    "etudiants": ("étudiants", ["etudiant", "student"]),
    "actifs": ("professionnels et demandeurs d'emploi", ["professionnel", "professional", "salarie", "job seeker", "reconversion", "employe"]),
}
# Ce qui est vendu. Deux boutiques ne sont concurrentes que si elles vendent la même chose.
RAYONS = {
    "mode": ("mode", ["article de mode", "mode maison", "fashion", "vetement", "clothes", "clothing"]),
    "automobile": ("pièces automobiles", ["auto part", "piece auto"]),
    "artisanat": ("artisanat", ["artisan*", "handmade", "handicraft", "fait main"]),
    "alimentaire": ("produits agricoles et alimentaires", ["agricultural product", "produit agricole", "datte", "olive oil", "huile d olive", "fruit", "legume", "epicerie"]),
    "bricolage": ("bricolage et jardin", ["diy", "bricolage", "garden product", "jardinage"]),
    "bien_etre": ("bien-être", ["wellness", "bien etre", "cosmetique"]),
    "electronique": ("électronique", ["electronique grand public", "consumer electronic", "smartphone", "informatique reconditionne"]),
}

# Investisseurs : zones citées -> gouvernorats. Un fonds régional ne finance que dans sa zone.
GOUVERNORATS = ["tunis", "ariana", "ben arou", "manouba", "nabeul", "zaghouan", "bizerte", "beja", "jendouba", "kef", "siliana", "sousse", "monastir", "mahdia", "sfax", "kairouan", "kasserine",
                "sidi bouzid", "gabe", "medenine", "tataouine", "gafsa", "tozeur", "kebili"]
ZONES = {"nord ouest": ["beja", "jendouba", "kef", "siliana"], "centre ouest": ["kairouan", "kasserine", "sidi bouzid"],
         "gouvernorat du sud": ["gabe", "medenine", "tataouine", "gafsa", "tozeur", "kebili"]}
IMPACT = ["impact social", "impact environnemental", "impact entrepreneurship", "social entrepreneurship", "entrepreneuriat social", "economie sociale", "social and environmental", "sustainable development",
          "developpement durable", "inclusion", "personne handicape", "insertion professionnelle"]

# domaine du projet : {fonction de l'organisation: ce qu'elle apporterait}
COMPLEMENTS = {
    "recrutement": {"cours_en_ligne": "ses cours peuvent combler les compétences qui manquent aux candidats",
                    "formation": "ses formations peuvent combler les compétences qui manquent aux candidats"},
    "commerce": {"livraison": "elle peut livrer les commandes"},
    "sante": {"dossier_patient": "le projet peut s'appuyer sur les dossiers qu'elle gère, avec l'accord des patients",
              "analyse_medicale": "son analyse de données médicales complète celle du projet",
              "soins_a_distance": "elle est déjà en contact avec des médecins et des patients",
              "laboratoire": "elle relie déjà les laboratoires d'analyse"},
    "education": {"cours_en_ligne": "ses contenus pédagogiques complètent la gestion de l'établissement"},
    "finance": {"compte_paiement": "ses comptes ou paiements peuvent alimenter le suivi financier"},
    "tourisme": {"experiences_voyage": "ses activités complètent l'offre de séjour", "reservation_sejour": "ses hébergements complètent les activités proposées"},
    "agriculture": {"suivi_cultures": "son suivi des cultures complète les données du projet", "irrigation": "son pilotage de l'irrigation complète les données du projet",
                    "vente_agricole": "elle vend les produits des agriculteurs visés"},
    "logistique": {"vente_en_ligne": "elle vend en ligne des produits qu'il faut livrer", "place_de_marche": "ses vendeurs ont des produits à livrer"},
    "industrie": {"suivi_energie": "son suivi de l'énergie complète le suivi de production", "maintenance": "sa gestion de la maintenance complète le suivi de production"},
}
# Le lien est réel, mais rien ne dit que le contenu convient : jamais plus que « moyenne »
CONTENU_A_COMPARER = {"cours_en_ligne": "Le contenu de ses cours n'a pas été comparé aux besoins du projet."}
# Savoir-faire que presque toute entreprise informatique annonce : seuls, ils ne disent pas qu'elle convient à CE projet
OFFRES_GENERALES = {"Développement web", "Développement mobile", "UX", "Haute disponibilité", "Multilinguisme"}
# Quand le besoin est le produit lui-même, celui qui le vend déjà est un concurrent, pas un prestataire
COEUR = {"education": "Gestion scolaire", "commerce": "Commerce en ligne", "finance": "Gestion comptable et financière", "gestion_entreprise": "Gestion d'entreprise (ERP, CRM)"}
# Produits qui s'achètent tels quels -> marché naturel de leurs vendeurs (« » : aucun marché particulier)
PRODUITS_AUTONOMES = {"Paiement en ligne": "finance", "Cloud": "", "Cybersécurité": "", "Messagerie et notifications": "", "Visioconférence": "", "Gestion documentaire": "",
                      "Géolocalisation": "", "Commerce en ligne": "commerce", "Gestion d'entreprise (ERP, CRM)": "gestion_entreprise",
                      "Gestion comptable et financière": "finance", "Gestion scolaire": "education"}
# Produits que certaines organisations décrivent sans que ce soit relevé comme capacité
PRODUITS_DECRITS = {"Géolocalisation": ["mapping api", "geocoding", "api de cartographie", "geocodage"],
                    "Gestion documentaire": ["signature electronique", "electronically sign", "share sensitive document*"]}
# Secteurs visés par un investisseur : « early stage » n'est pas un stage, « Tuninvest Finance » n'est pas un secteur
SECTEURS_INVESTIS = {"recrutement": ["recrutement", "recruitment", "hrtech", "ressource humaine", "human resource"], "finance": ["service financier", "fintech", "financial service"],
                     "sante": ["sante", "health", "healthtech", "e health", "medtech", "medical", "paramedical", "science de la vie", "life science*"],
                     "education": ["education", "edtech", "enseignement"], "commerce": ["commerce", "e commerce", "retail"],
                     "industrie": ["industrie", "industry", "industriel"], "energie_environnement": ["energie", "energy", "environnement*", "technologie verte", "green technolog*"],
                     "logistique": ["logisti*", "transport"], "agriculture": ["agricol*", "agricult*", "agroalimentaire"], "tourisme": ["touris*"]}
# Une mention de cette fonction dans le projet montre que le besoin existe vraiment
EXPRESSIONS_BESOIN = {
    "livraison": ["livraison", "delivery", "deliver*", "shipping", "expedition", "livre*"],
    "cours_en_ligne": ["learning resource", "ressource pedagogique", "cours", "missing competenc*", "competence manquante"],
    "formation": ["formation", "missing competenc*", "competence manquante", "learning resource"],
    "compte_paiement": ["rapprochement bancaire", "compte bancaire", "bank account", "paiement"],
    "dossier_patient": ["dossier patient", "dossier medical", "patient record", "health record"],
}

# Le projet s'adresse à… (expressions du projet) -> organisations concernées (test dans profil_organisation.groupes)
# role : « client » (l'organisation utiliserait le produit) ou « partenaire » (elle donne accès à ce public)
CLIENTELES = [
    {"groupe": "enseignement", "role": "client", "public": "enseignants", "libelle": "les enseignants ou les établissements d'enseignement",
     "expressions": ["enseignant", "professeur", "teacher", "etablissement scolaire", "school", "ecole", "universite", "university", "etablissement d enseignement"], "domaines": ["education"]},
    {"groupe": "enseignement", "role": "partenaire", "public": "etudiants", "libelle": "les étudiants ou les jeunes diplômés", "apport": "elle est en contact direct avec les étudiants visés",
     "expressions": ["etudiant", "student", "jeune diplome", "graduate", "stagiaire"], "domaines": None, "sauf_domaines": ["education"]},
    {"groupe": "sante", "role": "client", "public": "soignants", "libelle": "les médecins ou les établissements de santé",
     "expressions": ["medecin", "doctor", "physician", "radiologue", "radiologist", "infirmier", "nurse", "hopital", "hopitaux", "hospital", "clinique", "clinic"], "domaines": ["sante"]},
    {"groupe": "sante", "role": "partenaire", "public": "patients", "libelle": "les patients", "apport": "elle soigne les patients visés et peut valider l'usage médical",
     "expressions": ["patient"], "domaines": ["sante"]},
    {"groupe": "banque", "role": "client", "public": "financiers", "libelle": "les banques ou les assurances",
     "expressions": ["banque", "bank", "institution financiere", "financial institution", "assureur", "insurer"], "domaines": ["finance"]},
    {"groupe": "distribution", "role": "client", "public": "commercants", "libelle": "les commerçants ou les vendeurs",
     "expressions": ["commercant", "merchant", "retailer", "magasin"], "domaines": ["commerce"]},
    {"groupe": "ressources_humaines", "role": "client", "public": "recruteurs", "libelle": "les recruteurs",
     "expressions": ["recruteur", "recruiter", "ressource humaine", "human resource"], "domaines": ["recrutement"]},
    {"groupe": "hotellerie", "role": "client", "public": "hebergeurs", "libelle": "les hôtels ou les hébergements",
     "expressions": ["hotel", "hotelier", "maison d hote", "guesthouse", "hebergement"], "domaines": ["tourisme"]},
    {"groupe": "vente_en_ligne", "role": "client", "public": "boutiques_en_ligne", "libelle": "les boutiques en ligne",
     "expressions": ["boutique en ligne", "online store", "e commercant", "site marchand", "e commerce"], "domaines": ["logistique"]},
    {"groupe": "industrie", "role": "client", "public": "industriels", "libelle": "les usines",
     "expressions": ["usine", "factory", "factories", "industriel", "manufacturer"], "domaines": ["industrie", "energie_environnement"]},
]

# « Site internet d'une boutique de jeux », « notre magasin » : le projet EST ce commerce, il ne s'adresse pas aux commerçants.
# Groupe de CLIENTELES -> façons de nommer l'établissement. Au pluriel ou sans ce tour, c'est bien un public (« pour les magasins »).
ETABLISSEMENTS = {"distribution": "boutique|magasin|commerce|epicerie|librairie|shop|store", "hotellerie": "hotel|maison d hote|guesthouse|auberge",
                  "sante": "clinique|clinic|cabinet|pharmacie|pharmacy", "vente_en_ligne": "boutique|magasin|shop|store"}
SITE_DE = (r"\b(?:(?:site(?: web| internet| vitrine| marchand| e commerce)?|website|web site|page web) (?:d une?|du|de la|de l|pour une?|pour le|pour la|pour l|for an?|of an?) "
           r"(?:(?!pour|for|qui|that|de|of)\w+ ){0,3}?|(?:notre|mon|ma|our|my) (?:\w+ ){0,2}?)(?:%s)\b(?! (?:owner|manager|keeper))")

# Secteur de la fiche (passé par normaliser) contient… -> domaine
SECTEURS = [
    ("recrutement", "recrutement"), ("ressource humaine", "recrutement"), ("emploi", "recrutement"), ("educati", "education"), ("formation", "education"), ("enseignement", "education"),
    ("commerce", "commerce"), ("site marchand", "commerce"), ("boutique", "commerce"), ("grande distribution", "commerce"), ("sante", "sante"),
    ("financ", "finance"), ("bancaire", "finance"), ("assurance", "finance"), ("paiement", "finance"), ("mobilite", "logistique"), ("logistique", "logistique"), ("transport", "logistique"),
    ("tourisme", "tourisme"), ("agricole", "agriculture"), ("immobilier", "immobilier"), ("bien immeuble", "immobilier"), ("industrie avancee", "industrie"),
    ("environnement", "energie_environnement"), ("energ", "energie_environnement"),
]
