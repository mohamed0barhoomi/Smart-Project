from django.contrib import admin

from .models import Estimation, Reclamation


@admin.register(Estimation)
class EstimationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "projet", "cout_total", "charge_jh", "duree_semaines", "statut", "ia_statut", "created_at")
    list_filter = ("statut", "ia_statut", "perimetre")
    search_fields = ("libelle", "projet__nom")
    readonly_fields = ("created_at",)


@admin.register(Reclamation)
class ReclamationAdmin(admin.ModelAdmin):
    """L'administrateur consulte les réclamations, répond (champ « réponse ») et change leur statut."""

    list_display = ("objet", "utilisateur", "projet", "statut", "created_at")
    list_filter = ("statut", "created_at")
    list_editable = ("statut",)
    search_fields = ("objet", "description", "utilisateur__username", "utilisateur__email")
    readonly_fields = ("utilisateur", "projet", "objet", "description", "page_origine", "created_at", "updated_at")
    fieldsets = (
        ("Réclamation", {"fields": ("utilisateur", "projet", "objet", "description", "page_origine", "created_at")}),
        ("Traitement", {"fields": ("statut", "reponse_admin", "updated_at")}),
    )
