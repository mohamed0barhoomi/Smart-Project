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
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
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
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"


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
# Effort de raisonnement des modèles gpt-oss : low | medium | high (low = plus rapide et moins de tokens)
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")

# Hachage rapide uniquement pendant les tests (les tests créent beaucoup d'utilisateurs).
import sys
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    GROQ_API_KEY = ""     # les tests ne doivent jamais appeler la vraie API
