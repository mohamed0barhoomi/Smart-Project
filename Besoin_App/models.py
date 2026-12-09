from django.core.validators import MinLengthValidator
from django.db import models

from Projet_App.models import Projet


class Besoin(models.Model):
    TYPE_CHOICES = [
        ("F", "Fonctionnel"),
        ("NF", "Non fonctionnel"),
    ]
    PRIORITE_CHOICES = [
        ("haute", "Haute"),
        ("moyenne", "Moyenne"),
        ("basse", "Basse"),
    ]
    # Catégories des besoins non fonctionnels (norme ISO 25010).
    # « ergonomie » et « disponibilite » sont conservées : elles existent déjà en base
    # (équivalents historiques de « utilisabilite » et « fiabilite »).
    CATEGORIE_CHOICES = [
        ("", "—"),
        ("performance", "Performance"),
        ("securite", "Sécurité"),
        ("utilisabilite", "Utilisabilité"),
        ("fiabilite", "Fiabilité"),
        ("maintenabilite", "Maintenabilité"),
        ("portabilite", "Portabilité"),
        ("ergonomie", "Ergonomie (ancien)"),
        ("disponibilite", "Disponibilité (ancien)"),
        ("autre", "Autre"),
    ]
    MOSCOW_CHOICES = [
        ("", "—"),
        ("must", "Must (indispensable)"),
        ("should", "Should (important)"),
        ("could", "Could (souhaitable)"),
        ("wont", "Won't (hors périmètre actuel)"),
    ]
    SOURCE_CHOICES = [
        ("ia", "Généré par l'IA"),
        ("manuel", "Ajouté manuellement"),
    ]

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="besoins")
    type_besoin = models.CharField("Type", max_length=2, choices=TYPE_CHOICES, default="F")
    titre = models.CharField(
        max_length=150,
        validators=[MinLengthValidator(5, "Le titre doit contenir au moins 5 caractères.")],
    )
    description = models.TextField(blank=True)
    priorite = models.CharField("Priorité", max_length=10, choices=PRIORITE_CHOICES, default="moyenne")
    categorie = models.CharField(
        "Catégorie", max_length=20, choices=CATEGORIE_CHOICES, blank=True,
        help_text="Uniquement pour les besoins non fonctionnels.",
    )
    # Priorité MoSCoW (optionnelle) : complète « priorite » sans la remplacer
    priorite_moscow = models.CharField("MoSCoW", max_length=6, choices=MOSCOW_CHOICES, blank=True, default="")
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="manuel")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type_besoin", "pk"]
        # Index sur les champs utilisés par la recherche et les filtres
        indexes = [
            models.Index(fields=["projet", "type_besoin"], name="besoin_projet_type_idx"),
            models.Index(fields=["projet", "categorie"], name="besoin_projet_cat_idx"),
            models.Index(fields=["created_at"], name="besoin_created_idx"),
            models.Index(fields=["updated_at"], name="besoin_updated_idx"),
        ]

    def __str__(self):
        return self.titre

    @property
    def code(self):
        """Identifiant lisible affiché dans l'interface : BF-01, BNF-03...
        @property permet de l'utiliser comme un attribut : {{ besoin.code }}"""
        prefixe = "BF" if self.type_besoin == "F" else "BNF"
        rang = Besoin.objects.filter(
            projet_id=self.projet_id, type_besoin=self.type_besoin, pk__lt=self.pk
        ).count() + 1
        return f"{prefixe}-{rang:02d}"
