from django.conf import settings
from django.db import models


class Entreprise(models.Model):
    """Une entreprise de la base, gérée par l'administrateur (CRUD).
    Elle servira plus tard à recommander des entreprises aux utilisateurs."""

    TYPES_OPPORTUNITE = [
        ("STAGE", "Stage"),
        ("EMPLOI", "Emploi"),
        ("ALTERNANCE", "Alternance"),
        ("FREELANCE", "Freelance"),
    ]

    nom = models.CharField("nom", max_length=150, unique=True)
    secteur = models.CharField("secteur", max_length=100)
    competences = models.TextField(
        "compétences",
        help_text="Compétences séparées par des virgules. Exemple : Python, Django, SQL",
    )
    localisation = models.CharField("localisation", max_length=100)
    type_opportunite = models.CharField("type d'opportunité", max_length=20, choices=TYPES_OPPORTUNITE)
    description = models.TextField("description", blank=True)
    site_web = models.URLField("site web", blank=True)
    date_creation = models.DateTimeField("date de création", auto_now_add=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "entreprise"
        verbose_name_plural = "entreprises"

    def liste_competences(self):
        return [c.strip() for c in self.competences.split(",") if c.strip()]

    def __str__(self):
        return self.nom

class ProfilRecommandation(models.Model):
    """Compétences et préférences d'un utilisateur pour la recommandation d'entreprises (US 15 et 18).

    Le modèle User n'a aucun champ de ce type : ce profil, facultatif et entièrement optionnel,
    est rangé ici pour ne pas toucher à l'application des utilisateurs."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="profil_recommandation", verbose_name="utilisateur")
    competences = models.TextField(
        "mes compétences", blank=True,
        help_text="Compétences séparées par des virgules. Exemple : Python, Django, SQL",
    )
    secteur_prefere = models.CharField("secteur préféré", max_length=100, blank=True)
    localisation_preferee = models.CharField("localisation préférée", max_length=100, blank=True)
    type_opportunite_prefere = models.CharField("type d'opportunité préféré", max_length=20, blank=True,
                                                choices=Entreprise.TYPES_OPPORTUNITE)
    date_modification = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "profil de recommandation"
        verbose_name_plural = "profils de recommandation"

    def liste_competences(self):
        return [c.strip() for c in self.competences.split(",") if c.strip()]

    def est_vide(self):
        return not (self.liste_competences() or self.secteur_prefere.strip()
                    or self.localisation_preferee.strip() or self.type_opportunite_prefere)

    def __str__(self):
        return f"Profil de recommandation de {self.user}"
