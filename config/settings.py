"""
Paramètres du projet SmartProjects.
Même organisation que le projet vu en classe (dossier config/).
"""

import os
from pathlib import Path

# python-dotenv : lit le fichier .env et place ses valeurs dans les variables
# d'environnement. Ainsi la clé API Groq n'est jamais écrite dans le code.
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "django-insecure-smartprojects-dev-key-a-changer")
DEBUG = True
ALLOWED_HOSTS = []


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Nos applications
    "Compte_App",       # inscription / connexion
    "Projet_App",       # CRUD des projets
    "Chat_App",         # chat + génération IA
    "Besoin_App",       # CRUD des besoins fonctionnels / non fonctionnels
    "Diagramme_App",    # CRUD des diagrammes (cas d'utilisation, classes)
    "Estimation_App",   # estimation coût / charge / délai (Use Case Points) + réclamations (bouton Help)
    "UtilisateursApp",  # utilisateur personnalisé (rôles), profil, tableau de bord
    "AbonnementsApp",   # plans, abonnements, paiements
    "EntreprisesApp",
    # Module Gestion de Projets Scrum (repris de smart-project-scrum)
    "corsheaders",
    "rest_framework",
    "scrum_core",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",   # module Scrum
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "UtilisateursApp.middleware.PasDeCachePourUtilisateursConnectes",   # bouton « retour » après déconnexion
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "Estimation_App.middleware.DeclencheurEstimationMiddleware",   # estimation automatique après la génération IA
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "AbonnementsApp.context_processors.essai",   # carte « Essai gratuit » du menu latéral
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        # Plusieurs requêtes simultanées (tableau Scrum, chat…) : on attend le verrou au lieu d'échouer
        # (« database is locked ») et les transactions réservent l'écriture dès le début.
        "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "UtilisateursApp.validators.ComplexiteMotDePasseValidator"},   # majuscule, chiffre, spécial...
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

# Fichiers statiques (CSS, JS) : dossier static/ à la racine du projet
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Authentification : où aller pour se connecter, et après connexion/déconnexion
AUTH_USER_MODEL = "UtilisateursApp.User"   # utilisateur avec rôle (USER / COMPANY / ADMIN)
LOGIN_URL = "utilisateur:login"
LOGIN_REDIRECT_URL = "utilisateur:dashboard"
LOGOUT_REDIRECT_URL = "utilisateur:login"


# ---------------------------------------------------------------------------
# E-mails (code OTP de l'inscription)
# ---------------------------------------------------------------------------
# Avec EMAIL_HOST_USER et EMAIL_HOST_PASSWORD dans .env, les codes partent vraiment par e-mail (SMTP Gmail
# par défaut, avec un « mot de passe d'application »). Sinon, le code s'affiche dans le terminal du serveur.
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = True
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD
                 else "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", f"SmartProjects <{EMAIL_HOST_USER or 'noreply@smartprojects.local'}>")

# Essai gratuit : nombre de projets avant de devoir passer à l'offre Pro (60 DT / mois)
ESSAI_PROJETS = 5

OTP_DUREE_MINUTES = 10        # validité du code
OTP_ESSAIS_MAX = 5            # essais avant de devoir redemander un code
OTP_DELAI_RENVOI = 60         # secondes entre deux envois


# ---------------------------------------------------------------------------
# Groq (partie intelligente)
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Liste des modèles essayés dans l'ordre (fallback) : si le 1er échoue
# (quota, panne, modèle retiré...), on essaie le 2e, puis le 3e.
# On peut changer la liste dans .env sans toucher au code.
GROQ_MODELS = [
    m.strip()
    for m in os.getenv(
        "GROQ_MODELS",
        "openai/gpt-oss-20b,openai/gpt-oss-120b,qwen/qwen3.8-27b",
    ).split(",")
    if m.strip()
]

# --- PlantUML local (validation du code généré par l'IA, voir README pour télécharger le jar) ---
PLANTUML_JAR = BASE_DIR / "tools" / "plantuml.jar"
PLANTUML_JAVA = os.getenv("PLANTUML_JAVA", "java")
PLANTUML_TIMEOUT = 30
# Mise en page des diagrammes : "auto" = Graphviz s'il est installé (commande `dot`), sinon Smetana (inclus dans le jar)
PLANTUML_LAYOUT = os.getenv("PLANTUML_LAYOUT", "auto")
# Graphviz : nom ou chemin complet de dot. Si introuvable, ai/plantuml.py cherche dans C:\Program Files\Graphviz*\bin.
GRAPHVIZ_DOT = os.getenv("GRAPHVIZ_DOT", "dot")

# Délai maximal d'un appel à l'API Groq (secondes)
GROQ_TIMEOUT = int(os.getenv("GROQ_TIMEOUT", "30"))   # secondes par appel ; au-delà, on passe au modèle suivant
# Dictée vocale du chat (speech to text) : Whisper via Groq, du plus rapide au plus précis
GROQ_STT_MODELS = [
    m.strip()
    for m in os.getenv("GROQ_STT_MODELS", "whisper-large-v3-turbo,whisper-large-v3").split(",")
    if m.strip()
]
STT_LANGUE = os.getenv("STT_LANGUE", "fr")        # code ISO-639-1 ; vide = détection automatique de la langue
STT_TAILLE_MAX = 10 * 1024 * 1024                  # 10 Mo (environ 20 minutes de voix compressée)

# Effort de raisonnement des modèles gpt-oss : low | medium | high (low = plus rapide et moins de tokens)
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")

# ---------------------------------------------------------------------------
# Module Gestion de Projets Scrum (Django REST Framework & CORS)
# ---------------------------------------------------------------------------
# L'interface Scrum est servie par Django lui-même (même origine) : aucune origine externe n'est autorisée par défaut.
# Pour un front séparé, listez ses adresses dans .env : CORS_ALLOWED_ORIGINS=http://localhost:5173
CORS_ALLOWED_ORIGINS = [o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()]
CORS_ALLOW_CREDENTIALS = True

REST_FRAMEWORK = {
    # API réservée aux utilisateurs connectés ; chacun ne voit que les projets Scrum dont il est membre
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": None,
}

# Hachage rapide uniquement pendant les tests (les tests créent beaucoup d'utilisateurs).
import sys
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    GROQ_API_KEY = ""     # les tests ne doivent jamais appeler la vraie API
    ESSAI_PROJETS = 1000  # les anciens tests créent plus de 5 projets ; tests/test_essai.py teste la vraie limite
