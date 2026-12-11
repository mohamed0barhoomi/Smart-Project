"""
Données de démonstration du système de recommandation d'entreprises (US 14 à 18).

    python manage.py demo_recommandation                 # crée ou met à jour (idempotent)
    python manage.py demo_recommandation --password XXX  # mot de passe du compte démo (à la création)
    python manage.py demo_recommandation --supprimer     # retire UNIQUEMENT les données de démonstration

Ce qui est créé :
- 200 entreprises FICTIVES, toutes nommées « … (démo) » et dont la description commence par
  « [DÉMO] » : elles ne représentent aucune entreprise réelle ;
- un compte client « demo_client » (rôle Client, ni admin ni superutilisateur) avec un profil
  de recommandation complet.

Sécurité des données :
- les entreprises existantes ne sont jamais modifiées : si une entreprise non démo porte déjà
  un nom prévu, elle est laissée telle quelle et ignorée ;
- relancer la commande ne crée aucun doublon (recherche par nom, unique) ;
- le mot de passe d'un compte existant n'est jamais changé, sauf avec --reinitialiser-mot-de-passe ;
- --supprimer ne touche qu'aux enregistrements portant le marqueur de démonstration.

Le mot de passe n'est pas écrit dans le code : --password, sinon la variable d'environnement
DEMO_CLIENT_PASSWORD, sinon un mot de passe aléatoire est généré et affiché une seule fois.
"""
import os
import random
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from EntreprisesApp.models import Entreprise, ProfilRecommandation

MARQUEUR = "[DÉMO]"
SUFFIXE = " (démo)"
DESCRIPTION = (f"{MARQUEUR} Entreprise fictive créée pour la démonstration du moteur de recommandation "
               "de Smart-Project. Elle ne correspond à aucune entreprise réelle.")

DEMO_USERNAME = "demo_client"
DEMO_EMAIL = "demo.client.smartproject@gmail.com"

# Profil du compte démo : il sert de référence au score (voir EntreprisesApp/scoring.py).
PROFIL_DEMO = {
    "competences": "Python, Machine Learning, SQL, JavaScript, Power BI",
    "secteur_prefere": "Data Science",
    "localisation_preferee": "Tunis",
    "type_opportunite_prefere": "STAGE",
}

# ----------------------------------------------------------------------------------------------
# 10 entreprises « vitrines » : chacune illustre un cas précis du score par rapport au profil démo.
# Score attendu calculé avec la formule de scoring.py (poids 50 / 20 / 15 / 15).
VITRINES = [
    # nom, secteur, compétences, localisation, type, score attendu (commentaire)
    ("Atlas Data Science", "Data Science", "Python, Machine Learning, SQL, JavaScript, Power BI",
     "Tunis", "STAGE"),                                                   # 100 : tout correspond exactement
    ("Lyra Data Lab", "Data Science", "Python, Machine Learning, SQL, JavaScript, Power BI",
     "Tunis, Lac 2", "STAGE"),                                            # 94 : localisation partielle
    ("Orion Analytics", "Data Science", "Py, ML, SQL, JS, PowerBI",
     "Tunis", "STAGE"),                                                   # 92 : synonymes (+ SQL exacte)
    ("Vega Insights", "Data Science", "Django, Deep learning, PostgreSQL, React, Excel",
     "Tunis", "STAGE"),                                                   # 80 : compétences liées
    ("Nimbus Data Studio", "Data Science", "Python avancé, SQL Server, Machine learning appliqué, Power BI avancé",
     "Tunis", "STAGE"),                                                   # 70 : correspondances partielles
    ("Sirius Data Factory", "Data Science", "Python, Machine Learning, SQL, JavaScript, Power BI",
     "Sfax", "ALTERNANCE"),                                               # 70 : compétences + secteur seulement
    ("Altair Conseil", "Conseil", "Python, SQL", "Tunis", "STAGE"),      # 56 : Python et SQL exactes, Python ~ ML (liée)
    ("Quanta Vision IA", "Intelligence artificielle", "Deep learning, TensorFlow, PyTorch, IA",
     "Tunis", "STAGE"),                                                   # 36 : compétences voisines seulement
    ("Helix Finance", "Finance", "Comptabilité, Excel, SAP", "Sousse", "EMPLOI"),        # 6 : Excel ~ Power BI
    ("Cobalt Bâtiment", "Génie civil", "AutoCAD, Revit, Gestion de chantier", "Gabès", "EMPLOI"),  # 0 : aucune
]

# ----------------------------------------------------------------------------------------------
# 190 entreprises générées (tirage déterministe : les mêmes données à chaque exécution).
SECTEURS = [
    # secteur, suffixe du nom, nombre, compétences possibles
    ("Data Science", "Data", 18, ["Python", "Py", "Pandas", "NumPy", "Machine learning", "ML",
                                  "Apprentissage automatique", "SQL", "PostgreSQL", "Power BI", "PowerBI",
                                  "Excel", "Data analysis", "Tableau", "Spark", "R"]),
    ("Intelligence artificielle", "IA", 18, ["Python", "Deep learning", "TensorFlow", "PyTorch", "Machine learning",
                                             "IA", "NLP", "Computer vision", "MLOps", "Docker"]),
    ("Informatique", "Soft", 12, ["Java", "Spring Boot", "Python", "Django", "SQL", "Git", "Linux", "C#", ".NET",
                                  "Angular"]),
    ("Développement web", "Web", 18, ["JavaScript", "JS", "React", "Vue.js", "Node.js", "TypeScript", "HTML", "CSS",
                                      "PHP", "Laravel", "Django"]),
    ("Cybersécurité", "Secure", 12, ["Sécurité informatique", "Linux", "Réseaux informatiques", "Python", "SIEM",
                                     "Pentest", "ISO 27001", "Cloud"]),
    ("Cloud & DevOps", "Cloud", 14, ["AWS", "Azure", "GCP", "Docker", "Kubernetes", "K8s", "Terraform", "CI/CD",
                                     "Linux", "Python"]),
    ("Finance", "Finance", 16, ["Comptabilité", "Excel", "Power BI", "SQL", "SAP", "Analyse financière", "VBA",
                                "Python"]),
    ("Banque & Assurance", "Assurances", 10, ["Analyse de risques", "Excel", "SQL", "Power BI", "SAS", "Python",
                                              "Conformité"]),
    ("Santé", "Santé", 12, ["Python", "Data analysis", "SQL", "HL7", "Power BI", "Machine learning",
                            "Biostatistique"]),
    ("Télécommunications", "Télécom", 12, ["Réseaux informatiques", "5G", "Linux", "Python", "Java", "SQL",
                                           "Cloud"]),
    ("Marketing digital", "Media", 14, ["SEO", "Google Analytics", "Marketing digital", "Webmarketing", "Power BI",
                                        "Excel", "Figma", "Réseaux sociaux"]),
    ("Ingénierie", "Ingénierie", 12, ["AutoCAD", "SolidWorks", "MATLAB", "Python", "Gestion de projet", "Revit",
                                      "Automatisme"]),
    ("E-commerce", "Shop", 10, ["JavaScript", "React", "PHP", "SQL", "SEO", "Shopify", "Python", "Power BI"]),
    ("Éducation", "Learning", 6, ["Python", "Moodle", "Gestion de projet", "JavaScript", "Pédagogie numérique"]),
    ("Énergie", "Énergie", 6, ["MATLAB", "Python", "Automatisme", "Power BI", "SCADA", "Excel"]),
]
LOCALISATIONS = (["Tunis"] * 6 + ["Tunis, Lac 2"] * 2 + ["Ariana"] * 2 + ["Sfax"] * 2 + ["Sousse"] * 2
                 + ["Monastir", "Nabeul", "Bizerte", "Gabès", "Kairouan", "Télétravail", "Paris", "Lyon", "Montréal"])
TYPES = ["STAGE", "STAGE", "EMPLOI", "EMPLOI", "ALTERNANCE", "FREELANCE"]
PREFIXES = ["Altis", "Boreal", "Cedra", "Dunea", "Elyon", "Faros", "Garance", "Hydra", "Ivoria", "Jasmin", "Kairos",
            "Lumen", "Meridia", "Neolis", "Opalis", "Pulsar", "Quartzia", "Rivage", "Saphira", "Tellus", "Umbria",
            "Vertix", "Wadi", "Xelia", "Yasmina", "Zephyra", "Ambra", "Basalte", "Corail", "Doria", "Etoile", "Flora",
            "Granit", "Hermine", "Iris", "Jade", "Kenza", "Lagune", "Mistral", "Nacre"]


def entreprises_demo():
    """Liste complète et déterministe des 200 entreprises de démonstration."""
    lignes = [dict(nom=n + SUFFIXE, secteur=s, competences=c, localisation=l, type_opportunite=t)
              for n, s, c, l, t in VITRINES]
    tirage = random.Random(2026)
    for secteur, suffixe, nombre, competences in SECTEURS:
        prefixes = tirage.sample(PREFIXES, nombre)
        for prefixe in prefixes:
            choix = tirage.sample(competences, tirage.randint(3, min(6, len(competences))))
            lignes.append(dict(nom=f"{prefixe} {suffixe}{SUFFIXE}", secteur=secteur, competences=", ".join(choix),
                               localisation=tirage.choice(LOCALISATIONS), type_opportunite=tirage.choice(TYPES)))
    return lignes


def est_demo(entreprise):
    return entreprise.nom.endswith(SUFFIXE) and entreprise.description.startswith(MARQUEUR)


class Command(BaseCommand):
    help = "Crée (ou supprime) les entreprises et le compte client de démonstration de la recommandation."

    def add_arguments(self, parser):
        parser.add_argument("--supprimer", action="store_true",
                            help="Supprime uniquement les entreprises et le compte de démonstration.")
        parser.add_argument("--password", help="Mot de passe du compte démo (sinon DEMO_CLIENT_PASSWORD, sinon aléatoire).")
        parser.add_argument("--reinitialiser-mot-de-passe", action="store_true",
                            help="Remplace le mot de passe du compte démo s'il existe déjà.")

    def handle(self, *args, **options):
        if options["supprimer"]:
            return self.supprimer()
        with transaction.atomic():
            crees, maj, ignorees = self.creer_entreprises()
            mot_de_passe = self.creer_compte(options)
        total = sum(1 for e in Entreprise.objects.filter(nom__endswith=SUFFIXE) if est_demo(e))
        self.stdout.write(self.style.SUCCESS(
            f"Entreprises de démonstration : {crees} créée(s), {maj} mise(s) à jour, {ignorees} ignorée(s) "
            f"(nom déjà pris par une entreprise réelle) — {total} au total."))
        self.stdout.write(f"Compte client : {DEMO_USERNAME} (ou {DEMO_EMAIL})")
        if mot_de_passe:
            self.stdout.write(self.style.WARNING(f"Mot de passe : {mot_de_passe}   (affiché une seule fois)"))
        else:
            self.stdout.write("Mot de passe inchangé (compte existant).")
        self.stdout.write("Adresse après connexion : /entreprises/")

    # ------------------------------------------------------------------ entreprises
    def creer_entreprises(self):
        crees = maj = ignorees = 0
        for donnees in entreprises_demo():
            existante = Entreprise.objects.filter(nom=donnees["nom"]).first()
            if existante is None:
                Entreprise.objects.create(**donnees, description=DESCRIPTION)
                crees += 1
            elif est_demo(existante):
                for champ, valeur in donnees.items():
                    setattr(existante, champ, valeur)
                existante.description = DESCRIPTION
                existante.save()
                maj += 1
            else:
                ignorees += 1                       # entreprise réelle : jamais modifiée
        return crees, maj, ignorees

    # ------------------------------------------------------------------ compte client démo
    def creer_compte(self, options):
        User = get_user_model()
        user = User.objects.filter(username=DEMO_USERNAME).first()
        if user is not None and user.email.lower() != DEMO_EMAIL:
            raise CommandError(f"Un compte « {DEMO_USERNAME} » qui n'est pas le compte de démonstration existe déjà : "
                               "rien n'a été modifié.")
        if user is None and User.objects.filter(email__iexact=DEMO_EMAIL).exists():
            raise CommandError(f"L'adresse {DEMO_EMAIL} est déjà utilisée par un autre compte : rien n'a été modifié.")

        nouveau_mot_de_passe = None
        if user is None:
            user = User(username=DEMO_USERNAME, email=DEMO_EMAIL, first_name="Client", last_name="Démo")
            nouveau_mot_de_passe = self.mot_de_passe(options, user)
        elif options["reinitialiser_mot_de_passe"]:
            nouveau_mot_de_passe = self.mot_de_passe(options, user)
        # Toujours un simple client : ni administrateur, ni personnel, ni superutilisateur.
        user.role, user.is_staff, user.is_superuser, user.is_active = "USER", False, False, True
        if nouveau_mot_de_passe:
            user.set_password(nouveau_mot_de_passe)
        user.save()
        ProfilRecommandation.objects.update_or_create(user=user, defaults=PROFIL_DEMO)
        return nouveau_mot_de_passe

    def mot_de_passe(self, options, user):
        valeur = options.get("password") or os.environ.get("DEMO_CLIENT_PASSWORD")
        if not valeur:
            # « Demo- » apporte majuscule, minuscule et caractère spécial ; le nombre final garantit
            # le chiffre exigé par ComplexiteMotDePasseValidator (token_urlsafe n'en contient pas toujours).
            valeur = f"Demo-{secrets.token_urlsafe(9)}-{secrets.randbelow(90) + 10}"
        try:
            validate_password(valeur, user)
        except ValidationError as e:
            raise CommandError("Mot de passe refusé : " + " ".join(e.messages))
        return valeur

    # ------------------------------------------------------------------ suppression
    def supprimer(self):
        User = get_user_model()
        with transaction.atomic():
            ids = [e.pk for e in Entreprise.objects.filter(nom__endswith=SUFFIXE) if est_demo(e)]
            nb_entreprises, _ = Entreprise.objects.filter(pk__in=ids).delete()
            nb_comptes, _ = User.objects.filter(username=DEMO_USERNAME, email__iexact=DEMO_EMAIL).delete()
        self.stdout.write(self.style.SUCCESS(
            f"Supprimé : {len(ids)} entreprise(s) de démonstration et le compte {DEMO_USERNAME} "
            f"({'supprimé' if nb_comptes else 'absent'}). Aucune autre donnée n'a été touchée."))
