from django.contrib import admin
from django.utils import timezone

from .fiches import CHAMPS
from .fusion import recalculer
from .models import CapaciteEntreprise, Entreprise, JournalImport, SourceEntreprise


class LectureSeule(admin.TabularInline):
    """Les capacités sont calculées à partir des sources : une modification directe serait perdue au prochain import."""
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class SourceInline(LectureSeule):
    model = SourceEntreprise


class CapaciteInline(LectureSeule):
    model = CapaciteEntreprise


@admin.register(Entreprise)
class EntrepriseAdmin(admin.ModelAdmin):
    list_display = ("nom", "type_organisation", "secteur", "pays", "ville", "statut_verification")
    list_filter = ("type_organisation", "statut_verification", "pays")
    search_fields = ("nom", "nom_normalise", "secteur", "lei", "wikidata_id", "ror_id")
    inlines = [SourceInline, CapaciteInline]
    readonly_fields = ("autres_noms", "date_verification")

    def save_model(self, request, obj, form, change):
        """Garde l'origine de la saisie : sans cela, le prochain import remplacerait la correction."""
        super().save_model(request, obj, form, change)
        saisis = {c: form.cleaned_data[c] for c in form.changed_data if c in CHAMPS}
        if "statut_verification" in form.changed_data:
            saisis |= {"fiabilite": form.cleaned_data["statut_verification"], "verifiee_le": timezone.localdate().isoformat()}
        if saisis:
            source = obj.sources.filter(source=SourceEntreprise.SAISIE_MANUELLE).first() or SourceEntreprise(
                entreprise=obj, source=SourceEntreprise.SAISIE_MANUELLE, champs={})
            source.champs = {**source.champs, **saisis}
            source.date_collecte = timezone.now()
            source.save()
            recalculer(obj)


@admin.register(JournalImport)
class JournalImportAdmin(admin.ModelAdmin):
    """Consultation seulement : le journal est écrit par les commandes d'import."""
    list_display = ("source", "operation", "statut", "debut", "fin", "compteurs")
    list_filter = ("source", "statut")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
