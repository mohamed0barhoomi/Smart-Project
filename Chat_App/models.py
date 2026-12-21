from django.db import models

from Projet_App.models import Projet


class Message(models.Model):
    """Un message du chat d'un projet (écrit par l'utilisateur ou par l'IA)."""

    ROLE_CHOICES = [
        ("user", "Utilisateur"),
        ("assistant", "Assistant"),
    ]

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    contenu = models.TextField()
    # Nom du modèle Groq qui a répondu (utile pour montrer le fallback)
    modele = models.CharField(max_length=100, blank=True)
    # Réponse de l'assistant : {"pret": bool, "couverture": {...}, "questions": [...]} (voir ai/prompts/chat.py)
    meta = models.JSONField(null=True, blank=True)
    # Message de l'utilisateur dicté à la voix (micro)
    dicte = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.role} : {self.contenu[:40]}"


class Generation(models.Model):
    """Une exécution de la génération IA d'un projet (permet d'afficher la progression en direct)."""

    STATUT_CHOICES = [
        ("en_cours", "En cours"),
        ("terminee", "Terminée"),
        ("clarification", "Questions de clarification"),
        ("erreur", "Erreur"),
    ]

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="generations")
    statut = models.CharField(max_length=15, choices=STATUT_CHOICES, default="en_cours")
    etape = models.CharField(max_length=20, blank=True)
    pourcentage = models.PositiveSmallIntegerField(default=0)
    message = models.TextField(blank=True)          # libellé de l'étape, ou message d'erreur final
    modele = models.CharField(max_length=200, blank=True)
    secours = models.BooleanField(default=False)    # générateur historique utilisé
    avertissements = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Génération {self.pk} ({self.statut})"
