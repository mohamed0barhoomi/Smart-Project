from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Diagramme, DiagrammeVersion


@receiver(post_save, sender=Diagramme)
def creer_version_initiale(sender, instance, created, raw=False, **kwargs):
    """Tout nouveau diagramme (formulaire, génération IA, admin...) reçoit sa version 1."""
    if created and not raw:
        DiagrammeVersion.objects.create(
            diagramme=instance, numero=1, titre=instance.titre, code_plantuml=instance.code_plantuml,
            origine="initiale", commentaire="Version initiale")


@receiver(post_save, sender=Diagramme)
def synchroniser_liens_besoins(sender, instance, created, raw=False, update_fields=None, **kwargs):
    """Chaque enregistrement d'un diagramme (éditeur, IA, restauration, génération) met à jour ses liens avec les besoins."""
    if raw or (update_fields is not None and "modele" not in update_fields and "type_diagramme" not in update_fields):
        return
    from . import services
    services.synchroniser_liens(instance)


@receiver(post_delete, sender="Besoin_App.Besoin")
def purger_besoin_supprime(sender, instance, **kwargs):
    from . import services
    services.purger_besoin_des_modeles(instance.projet_id, instance.pk)
