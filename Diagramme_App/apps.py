from django.apps import AppConfig


class DiagrammeAppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "Diagramme_App"

    def ready(self):
        from . import signals  # noqa: F401  (enregistre les signaux)
