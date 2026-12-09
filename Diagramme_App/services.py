"""Gestion de l'historique des versions d'un diagramme (utilisé par les vues, l'éditeur et l'IA)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import DiagrammeVersion

# Les sauvegardes automatiques successives sont fusionnées dans une même version pendant ce délai
FUSION_AUTO = timedelta(minutes=10)


def dernier_numero(diagramme):
    derniere = diagramme.versions.first()          # ordering = -numero
    return derniere.numero if derniere else 0


def assurer_historique(diagramme):
    """Crée la version initiale d'un diagramme qui n'a pas encore d'historique (anciens diagrammes)."""
    if not diagramme.versions.exists():
        DiagrammeVersion.objects.create(
            diagramme=diagramme, numero=1, titre=diagramme.titre, code_plantuml=diagramme.code_plantuml,
            modele=diagramme.modele, origine="initiale", commentaire="Version initiale")


@transaction.atomic
def enregistrer_version(diagramme, code, origine="manuel", commentaire="", titre=None, modele=None):
    """Enregistre `code` comme code courant du diagramme et l'ajoute à l'historique.

    Renvoie la version créée ou mise à jour, ou None si rien n'a changé.
    Une sauvegarde automatique ne crée pas une version par frappe : si la dernière version est elle-même
    une sauvegarde automatique récente, elle est mise à jour."""
    assurer_historique(diagramme)
    code = code.strip()
    titre = (titre or diagramme.titre).strip()
    if (code == diagramme.code_plantuml.strip() and titre == diagramme.titre and modele == diagramme.modele
            and origine in ("auto", "manuel")):
        return None

    derniere = diagramme.versions.first()
    if origine == "auto" and derniere.origine == "auto" and timezone.now() - derniere.created_at < FUSION_AUTO:
        derniere.code_plantuml, derniere.titre, derniere.modele = code, titre, modele
        derniere.save(update_fields=["code_plantuml", "titre", "modele"])
        version = derniere
    else:
        version = DiagrammeVersion.objects.create(
            diagramme=diagramme, numero=derniere.numero + 1, titre=titre, code_plantuml=code,
            modele=modele, origine=origine, commentaire=commentaire[:255])

    diagramme.code_plantuml, diagramme.titre, diagramme.modele = code, titre, modele
    diagramme.save(update_fields=["code_plantuml", "titre", "modele", "updated_at"])
    return version


def restaurer_version(diagramme, numero):
    """Restaure une ancienne version : le contenu est recopié dans une NOUVELLE version (l'historique n'est jamais réécrit)."""
    ancienne = diagramme.versions.get(numero=numero)
    return enregistrer_version(diagramme, ancienne.code_plantuml, "restauration",
                               f"Restauration de la version {numero}", titre=ancienne.titre, modele=ancienne.modele) \
        or diagramme.versions.first()


# --------------------------------------------------------------------------------------- traçabilité besoins <-> cas
def synchroniser_liens(diagramme):
    """Reconstruit la table LienTracabilite d'un diagramme à partir de son modèle visuel (source de vérité).
    Seuls les besoins FONCTIONNELS du MÊME projet sont retenus (un identifiant étranger est ignoré). Renvoie le nombre de liens."""
    from Besoin_App.models import Besoin

    from ai import modele_diagramme
    from .models import Diagramme, LienTracabilite

    LienTracabilite.objects.filter(diagramme=diagramme).delete()
    if diagramme.type_diagramme != "usecase" or not diagramme.modele:
        return 0
    liens = modele_diagramme.liens_du_modele(diagramme.modele)
    valides = set(Besoin.objects.filter(projet_id=diagramme.projet_id, type_besoin="F", pk__in={pk for _, _, pk in liens})
                  .values_list("pk", flat=True))
    lignes, vus = [], set()
    for element_id, nom, pk in liens:
        if pk in valides and (element_id, pk) not in vus:
            vus.add((element_id, pk))
            lignes.append(LienTracabilite(diagramme=diagramme, element_id=element_id, cas_nom=nom[:150], besoin_id=pk))
    LienTracabilite.objects.bulk_create(lignes)
    if lignes and not diagramme.suivi_besoins:       # dès qu'un lien existe, la couverture de ce diagramme est exacte
        Diagramme.objects.filter(pk=diagramme.pk).update(suivi_besoins=True)
        diagramme.suivi_besoins = True
    return len(lignes)


def purger_besoin_des_modeles(projet_id, besoin_pk):
    """Un besoin vient d'être supprimé : on le retire des modèles des diagrammes du projet (les versions de l'historique
    gardent leur contenu d'origine ; les liens SQL sont déjà supprimés en cascade)."""
    from ai import modele_diagramme
    from .models import Diagramme

    for d in Diagramme.objects.filter(projet_id=projet_id, type_diagramme="usecase", modele__isnull=False):
        if modele_diagramme.retirer_besoins(d.modele, [besoin_pk]):
            Diagramme.objects.filter(pk=d.pk).update(modele=d.modele)
