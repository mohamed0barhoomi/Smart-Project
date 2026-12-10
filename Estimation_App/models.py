"""
Modèles du module Estimation.

- Estimation : une estimation (coût, charge, délai, risques, résumé) d'un projet, produite AUTOMATIQUEMENT par l'IA
  (Groq) à partir des données du projet (voir taches.py). Les paramètres absents des données (taux journalier, équipe,
  marge...) sont des HYPOTHÈSES proposées par l'IA. Python ne fait que l'arithmétique et les contrôles de cohérence.
  Plusieurs estimations par projet : chaque génération crée une ligne, les précédentes restent dans l'historique.
  `empreinte` = SHA-256 des données importantes du projet au moment de l'analyse : si elle change, l'estimation est obsolète.
- Reclamation : message envoyé par un utilisateur via le bouton « Help », traité par l'administrateur dans l'admin Django.

Aucun modèle existant n'est dupliqué : les besoins et les diagrammes sont seulement LUS au moment du calcul,
et une copie des données utilisées est gardée dans `Estimation.detail` pour que l'historique reste exact.
"""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinLengthValidator, MinValueValidator
from django.db import models
from django.urls import reverse

from Projet_App.models import Projet


class Estimation(models.Model):
    NIVEAU_CHOICES = [
        ("debutant", "Débutante"),
        ("intermediaire", "Intermédiaire"),
        ("confirme", "Confirmée"),
    ]
    PERIMETRE_CHOICES = [
        ("must", "Must uniquement (MVP)"),
        ("must_should", "Must + Should"),
        ("must_should_could", "Must + Should + Could"),
    ]
    STATUT_CHOICES = [
        ("brouillon", "Prête à valider"),
        ("validee", "Validée"),
    ]
    IA_STATUT_CHOICES = [
        ("non_generee", "Non générée"),
        ("ok", "Générée"),
        ("erreur", "Erreur"),
    ]
    ETAT_CHOICES = [
        ("en_cours", "Analyse en cours"),
        ("terminee", "Terminée"),
        ("erreur", "Erreur"),
    ]
    ORIGINE_CHOICES = [
        ("ia", "Analyse automatique par l'IA"),
        ("manuelle", "Paramètres saisis (ancienne méthode)"),
    ]
    DECLENCHEUR_CHOICES = [
        ("generation", "Fin de la génération IA du projet"),
        ("page", "Ouverture de la page Estimation"),
        ("relance", "Relance par l'utilisateur"),
    ]

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="estimations")
    libelle = models.CharField("Libellé", max_length=120, blank=True)

    # --- Génération automatique -------------------------------------------------------------------
    etat = models.CharField(max_length=10, choices=ETAT_CHOICES, default="terminee")
    origine = models.CharField(max_length=10, choices=ORIGINE_CHOICES, default="ia")
    declencheur = models.CharField(max_length=12, choices=DECLENCHEUR_CHOICES, blank=True)
    empreinte = models.CharField("Empreinte des données", max_length=64, blank=True, db_index=True)
    pourcentage = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=200, blank=True)          # étape en cours, affichée dans l'indicateur de chargement

    # --- Paramètres (hypothèses de l'IA ; saisis dans l'ancienne méthode) ---------------------------
    taux_journalier = models.DecimalField(
        "Taux journalier (TND / jour-homme)", max_digits=10, decimal_places=3, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))])
    taille_equipe = models.PositiveSmallIntegerField(
        "Taille de l'équipe", default=3, validators=[MinValueValidator(1), MaxValueValidator(50)])
    marge_risque = models.DecimalField(
        "Marge de risque (%)", max_digits=5, decimal_places=2, default=Decimal("15"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    niveau_equipe = models.CharField("Niveau de l'équipe", max_length=15, choices=NIVEAU_CHOICES, default="intermediaire")
    perimetre = models.CharField("Périmètre", max_length=20, choices=PERIMETRE_CHOICES, default="must_should_could")
    heures_par_point = models.DecimalField(
        "Heures par UCP", max_digits=5, decimal_places=2, default=Decimal("20"),
        validators=[MinValueValidator(Decimal("1")), MaxValueValidator(Decimal("100"))])
    heures_par_jour = models.DecimalField(
        "Heures par jour", max_digits=4, decimal_places=2, default=Decimal("8"),
        validators=[MinValueValidator(Decimal("1")), MaxValueValidator(Decimal("24"))])
    jours_par_semaine = models.PositiveSmallIntegerField(
        "Jours ouvrés par semaine", default=5, validators=[MinValueValidator(1), MaxValueValidator(7)])
    disponibilite = models.PositiveSmallIntegerField(
        "Disponibilité de l'équipe (%)", default=100, validators=[MinValueValidator(1), MaxValueValidator(100)])

    # --- Résultats (copiés depuis le moteur de calcul) ------------------------------------------
    uucw = models.DecimalField("UUCW", max_digits=10, decimal_places=2, default=0)
    uaw = models.DecimalField("UAW", max_digits=10, decimal_places=2, default=0)
    tcf = models.DecimalField("TCF", max_digits=5, decimal_places=3, default=0)
    ecf = models.DecimalField("ECF", max_digits=5, decimal_places=3, default=0)
    ucp = models.DecimalField("UCP", max_digits=10, decimal_places=2, default=0)
    charge_brute_jh = models.DecimalField("Charge brute (JH)", max_digits=10, decimal_places=2, default=0)
    charge_jh = models.DecimalField("Charge avec marge (JH)", max_digits=10, decimal_places=2, default=0)
    cout_hors_marge = models.DecimalField("Coût hors marge (TND)", max_digits=14, decimal_places=3, default=0)
    cout_total = models.DecimalField("Coût total (TND)", max_digits=14, decimal_places=3, default=0)
    duree_semaines = models.DecimalField("Durée (semaines)", max_digits=8, decimal_places=2, default=0)
    # Instantané complet : besoins (complexité, source), acteurs, facteurs, périmètres, avertissements...
    detail = models.JSONField(default=dict, blank=True)
    version_methode = models.CharField(max_length=20, default="ucp-1.0")
    statut = models.CharField(max_length=10, choices=STATUT_CHOICES, default="brouillon")
    validee_le = models.DateTimeField(null=True, blank=True)

    # --- Résumé IA (facultatif : les chiffres restent disponibles si l'IA échoue) -----------------
    ia_statut = models.CharField("Statut IA", max_length=12, choices=IA_STATUT_CHOICES, default="non_generee")
    resume_ia = models.TextField("Résumé", blank=True)
    hypotheses = models.JSONField(default=list, blank=True)
    risques = models.JSONField(default=list, blank=True)          # [{"risque", "impact", "mitigation"}]
    recommandations = models.JSONField(default=list, blank=True)
    modele_ia = models.CharField(max_length=200, blank=True)
    erreur_ia = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["projet", "-created_at"], name="estim_projet_date_idx")]
        constraints = [
            # Verrou : jamais deux générations simultanées pour le même projet
            models.UniqueConstraint(fields=["projet"], condition=models.Q(etat="en_cours"), name="une_estimation_en_cours_par_projet"),
        ]

    def __str__(self):
        return self.libelle or f"Estimation {self.pk} – {self.projet}"

    def get_absolute_url(self):
        return reverse("estimation_detail", args=[self.projet_id, self.pk])


class Reclamation(models.Model):
    STATUT_CHOICES = [
        ("nouvelle", "Nouvelle"),
        ("en_cours", "En cours de traitement"),
        ("traitee", "Traitée"),
    ]

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reclamations")
    # Projet ouvert au moment du clic sur « Help » (facultatif ; la réclamation survit à la suppression du projet)
    projet = models.ForeignKey(Projet, on_delete=models.SET_NULL, null=True, blank=True, related_name="reclamations")
    objet = models.CharField(
        "Objet", max_length=150, validators=[MinLengthValidator(5, "L'objet doit contenir au moins 5 caractères.")])
    description = models.TextField(
        "Description", validators=[MinLengthValidator(20, "Décrivez votre problème en au moins 20 caractères.")])
    page_origine = models.CharField("Page d'origine", max_length=255, blank=True)
    statut = models.CharField(max_length=10, choices=STATUT_CHOICES, default="nouvelle")
    reponse_admin = models.TextField("Réponse de l'administrateur", blank=True)
    created_at = models.DateTimeField("Envoyée le", auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "réclamation"
        indexes = [models.Index(fields=["statut", "-created_at"], name="reclam_statut_date_idx")]

    def __str__(self):
        return f"{self.objet} ({self.utilisateur})"
