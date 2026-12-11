from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


def validate_gmail(value):
    """Accepte uniquement les adresses qui se terminent par @gmail.com."""
    if not value.lower().endswith("@gmail.com"):
        raise ValidationError(
            "L'adresse e-mail doit se terminer par @gmail.com.",
            code="invalid_gmail",
        )


class User(AbstractUser):
    ROLE_CHOICES = [
        ("USER", "Client"),
        ("ADMIN", "Administrateur"),
    ]

    email = models.EmailField("adresse e-mail", unique=True, validators=[validate_gmail])
    telephone = models.CharField("téléphone", max_length=20, blank=True)
    role = models.CharField("rôle", max_length=10, choices=ROLE_CHOICES, default="USER")

    @property
    def libelle_role(self):
        """Rôle affiché : un super-utilisateur (createsuperuser) est toujours un administrateur."""
        return "Administrateur" if self.is_superuser else self.get_role_display()

    def __str__(self):
        return f"{self.username} ({self.libelle_role})"


class VisageUtilisateur(models.Model):
    """Empreinte du visage d'un utilisateur pour la connexion Face ID (US-30).
    On ne stocke pas de photo : seulement 128 nombres calculés par face-api.js dans le navigateur."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="visage")
    descripteur = models.JSONField("empreinte du visage")   # liste de 128 nombres
    created_at = models.DateTimeField("enregistré le", auto_now=True)
    last_used = models.DateTimeField("dernière connexion", null=True, blank=True)

    class Meta:
        verbose_name = "visage (Face ID)"
        verbose_name_plural = "visages (Face ID)"

    def __str__(self):
        return f"Visage de {self.user.username}"
