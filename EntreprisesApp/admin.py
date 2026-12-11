from django.contrib import admin
from .models import Entreprise, ProfilRecommandation
# Register your models here.

@admin.register(Entreprise)
class EntrepriseAdmin(admin.ModelAdmin):
    list_display = ("nom", "secteur", "localisation", "type_opportunite")
    search_fields = ("nom", "secteur", "competences")


@admin.register(ProfilRecommandation)
class ProfilRecommandationAdmin(admin.ModelAdmin):
    list_display = ("user", "secteur_prefere", "localisation_preferee", "type_opportunite_prefere", "date_modification")
    search_fields = ("user__username", "competences")
