"""
Dictionnaire des compétences équivalentes et voisines.

- SYNONYMES : chaque groupe réunit des écritures différentes d'une MÊME compétence
  (« JS » = « JavaScript »). Le premier terme du groupe est le nom de référence.
- COMPETENCES_LIEES : compétences différentes mais proches (« Django » est lié à « Python »).
  La relation est rendue symétrique automatiquement (si A est lié à B, B est lié à A).

Les termes sont écrits librement (majuscules, accents, pluriels) : ils sont normalisés
au chargement avec la même fonction que les compétences comparées (voir correspondance.normaliser).
Pour enrichir le dictionnaire, il suffit d'ajouter un groupe ou une ligne ci-dessous.
"""

SYNONYMES = [
    # Langages et frameworks
    ["JavaScript", "JS", "ECMAScript"],
    ["TypeScript", "TS"],
    ["Python", "Py"],
    ["C#", "CSharp", "C sharp"],
    ["C++", "CPP"],
    [".NET", "dotnet", "dot net"],
    ["Go", "Golang"],
    ["React", "ReactJS", "React.js"],
    ["Vue", "VueJS", "Vue.js"],
    ["Angular", "AngularJS"],
    ["Node.js", "NodeJS", "Node"],
    ["Spring Boot", "SpringBoot"],
    ["HTML", "HTML5"],
    ["CSS", "CSS3"],
    # Données et IA
    ["Intelligence artificielle", "IA", "AI", "Artificial intelligence"],
    ["Machine learning", "ML", "Apprentissage automatique"],
    ["Deep learning", "Apprentissage profond"],
    ["Traitement du langage naturel", "NLP", "Natural language processing", "Traitement automatique du langage"],
    ["Vision par ordinateur", "Computer vision"],
    ["Systèmes de recommandation", "Système de recommandation", "Recommendation system", "Recommender system"],
    ["Internet des objets", "IoT", "Internet of things"],
    ["Data science", "Science des données"],
    ["Analyse de données", "Data analysis", "Analyse des données"],
    ["Base de données", "BDD", "Database", "SGBD"],
    ["PostgreSQL", "Postgres"],
    ["Power BI", "PowerBI"],
    # Infrastructure
    ["Kubernetes", "K8s"],
    ["Cloud", "Cloud computing"],
    ["AWS", "Amazon Web Services"],
    ["GCP", "Google Cloud", "Google Cloud Platform"],
    ["Azure", "Microsoft Azure"],
    ["Cybersécurité", "Sécurité informatique", "Cybersecurity"],
    ["Haute disponibilité", "High availability", "Disponibilité haute"],
    ["Protection des données", "Data protection", "Protection des données personnelles"],
    ["Réseau", "Réseaux informatiques", "Networking"],
    # Méthodes, design, métiers
    ["Gestion de projet", "Project management", "Management de projet"],
    ["UX", "Expérience utilisateur", "User experience"],
    ["UI", "Interface utilisateur", "User interface"],
    ["Développement web", "Web development", "Dev web"],
    ["Développement mobile", "Mobile development", "Dev mobile"],
    ["Marketing digital", "Marketing numérique", "Webmarketing", "Digital marketing"],
    ["SEO", "Référencement naturel"],
    ["Comptabilité", "Accounting"],
    ["Paiement en ligne", "Online payment", "E-payment"],
    ["Commerce en ligne", "E-commerce", "Ecommerce"],
]

COMPETENCES_LIEES = {
    "Django": ["Python", "Flask", "FastAPI"],
    "Flask": ["Python", "FastAPI"],
    "FastAPI": ["Python"],
    "Pandas": ["Python", "NumPy", "Data science", "Analyse de données"],
    "NumPy": ["Python", "Data science"],
    "Machine learning": ["Deep learning", "Data science", "Intelligence artificielle", "Python"],
    "Deep learning": ["TensorFlow", "PyTorch", "Intelligence artificielle"],
    "React": ["JavaScript", "TypeScript", "Vue", "Angular"],
    "Vue": ["JavaScript", "Angular"],
    "Angular": ["TypeScript", "JavaScript"],
    "Node.js": ["JavaScript", "Express"],
    "TypeScript": ["JavaScript"],
    "Spring Boot": ["Java", "Spring"],
    "Kotlin": ["Java", "Android"],
    "Swift": ["iOS"],
    "Flutter": ["Dart", "Développement mobile"],
    "Laravel": ["PHP", "Symfony"],
    "Symfony": ["PHP"],
    "SQL": ["PostgreSQL", "MySQL", "Oracle", "SQLite", "Base de données"],
    "MongoDB": ["NoSQL", "Base de données"],
    "Docker": ["Kubernetes", "DevOps"],
    "Kubernetes": ["DevOps"],
    "Cloud": ["AWS", "Azure", "GCP"],
    "HTML": ["CSS", "Développement web"],
    "JavaScript": ["Développement web"],
    "Figma": ["UI", "UX"],
    "Scrum": ["Agile", "Gestion de projet", "Jira"],
    "Power BI": ["Excel", "Analyse de données"],
    "SEO": ["Marketing digital"],
}
