from django.core.validators import MinLengthValidator
from django.db import models

from Projet_App.models import Projet

# Serveur public PlantUML qui transforme le code texte en image SVG.
PLANTUML_SERVEUR = "https://www.plantuml.com/plantuml/svg/"


class Diagramme(models.Model):
    """Un diagramme UML stocké sous forme de code PlantUML.

    PlantUML est un langage texte pour décrire des diagrammes UML, par exemple :
        @startuml
        actor Client
        Client --> (Passer commande)
        @enduml
    Le texte est facile à stocker en base, à modifier dans un formulaire,
    et un serveur PlantUML le transforme en image.
    """

    TYPE_CHOICES = [
        ("usecase", "Diagramme de cas d'utilisation"),
        ("classe", "Diagramme de classes"),
    ]
    SOURCE_CHOICES = [
        ("ia", "Généré par l'IA"),
        ("manuel", "Ajouté manuellement"),
    ]

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="diagrammes")
    type_diagramme = models.CharField("Type", max_length=10, choices=TYPE_CHOICES)
    titre = models.CharField(
        max_length=150,
        validators=[MinLengthValidator(3, "Le titre doit contenir au moins 3 caractères.")],
    )
    code_plantuml = models.TextField("Code PlantUML")
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="manuel")
    # Modele JSON (elements, relations, positions) de l'editeur visuel : source de verite quand il est present.
    # Null = diagramme jamais ouvert dans l'editeur visuel (converti a la demande depuis code_plantuml).
    modele = models.JSONField(null=True, blank=True)
    # True = les liens cas d'utilisation <-> besoins de ce diagramme sont suivis (générés par l'IA ou saisis à la main) :
    # la couverture affichée dans l'Aperçu est alors exacte. False = ancien diagramme, couverture estimée par mots-clés.
    suivi_besoins = models.BooleanField("Liens avec les besoins suivis", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type_diagramme", "-updated_at"]
        indexes = [models.Index(fields=["projet", "type_diagramme"], name="diag_projet_type_idx")]

    def __str__(self):
        return self.titre

    @property
    def image_url(self):
        """URL de l'image du diagramme.

        Le serveur PlantUML accepte le code encodé en hexadécimal précédé de « ~h ».
        .encode("utf-8").hex() transforme le texte en suite de caractères 0-9a-f,
        ce qui peut être placé sans problème dans une URL.
        """
        return PLANTUML_SERVEUR + "~h" + self.code_plantuml.encode("utf-8").hex()


class DiagrammeVersion(models.Model):
    """Une version enregistrée d'un diagramme (historique, restauration)."""

    ORIGINE_CHOICES = [
        ("initiale", "Version initiale"),
        ("manuel", "Enregistrement manuel"),
        ("auto", "Sauvegarde automatique"),
        ("ia", "Amélioration par l'IA"),
        ("restauration", "Restauration"),
    ]

    diagramme = models.ForeignKey(Diagramme, on_delete=models.CASCADE, related_name="versions")
    numero = models.PositiveIntegerField()
    titre = models.CharField(max_length=150)
    code_plantuml = models.TextField()
    modele = models.JSONField(null=True, blank=True)       # modele visuel de cette version (positions comprises)
    origine = models.CharField(max_length=12, choices=ORIGINE_CHOICES, default="manuel")
    commentaire = models.CharField(max_length=255, blank=True)   # instruction donnée à l'IA, version restaurée...
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-numero"]
        constraints = [models.UniqueConstraint(fields=["diagramme", "numero"], name="version_numero_unique")]

    def __str__(self):
        return f"{self.diagramme_id} v{self.numero}"


class LienTracabilite(models.Model):
    """Traçabilité : un cas d'utilisation d'un diagramme couvre un besoin fonctionnel.

    C'est une projection SQL des liens portés par le modèle visuel (`element["besoins"]`, liste d'identifiants de besoins) :
    elle est reconstruite à chaque enregistrement du diagramme (voir services.synchroniser_liens). La suppression d'un
    besoin ou d'un diagramme supprime ses liens (CASCADE)."""

    diagramme = models.ForeignKey(Diagramme, on_delete=models.CASCADE, related_name="liens_besoins")
    element_id = models.CharField("Identifiant du cas dans le modèle", max_length=40)
    cas_nom = models.CharField("Nom du cas d'utilisation", max_length=150)
    besoin = models.ForeignKey("Besoin_App.Besoin", on_delete=models.CASCADE, related_name="liens_cas")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["diagramme", "element_id", "besoin"], name="lien_tracabilite_unique")]
        indexes = [models.Index(fields=["besoin"], name="lien_trac_besoin_idx")]

    def __str__(self):
        return f"{self.cas_nom} ↔ besoin {self.besoin_id}"
