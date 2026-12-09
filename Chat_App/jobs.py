"""
Exécution de la génération IA avec suivi de progression.

`executer_generation()` fait tout le travail et met à jour le modèle Generation à chaque étape ;
la page de chat l'interroge toutes les secondes (voir vue `statut_generation`) pour afficher
« Analyse… », « Génération des besoins… », etc.
Deux modes : synchrone (formulaire classique, sans JavaScript) ou dans un thread (barre de progression).
"""
import logging
import threading
from datetime import timedelta

from django.db import close_old_connections
from django.utils import timezone

from ai.pipeline import ClarificationNecessaire

from .generateur import generer_analyse
from .groq_client import ErreurLLM
from .models import Generation, Message

logger = logging.getLogger(__name__)

DELAI_ABANDON = timedelta(minutes=10)      # une génération « en cours » plus ancienne est considérée comme perdue


def generation_en_cours(projet):
    """Renvoie la génération active du projet (en la marquant en erreur si elle est trop ancienne)."""
    for gen in projet.generations.filter(statut="en_cours"):
        if timezone.now() - gen.updated_at > DELAI_ABANDON:
            Generation.objects.filter(pk=gen.pk).update(statut="erreur", message="La génération a été interrompue.")
        else:
            return gen
    return None


def executer_generation(gen_id):
    """Exécute la génération `gen_id` jusqu'au bout et enregistre le statut final. Ne lève jamais d'exception."""
    close_old_connections()
    try:
        gen = Generation.objects.select_related("projet").get(pk=gen_id)
        projet = gen.projet

        def progression(etape, pct, message):
            Generation.objects.filter(pk=gen_id).update(etape=etape, pourcentage=pct, message=message)

        try:
            bilan = generer_analyse(projet, progression)
            Generation.objects.filter(pk=gen_id).update(
                statut="terminee", etape="termine", pourcentage=100, message="Terminé", modele=bilan.modele[:200],
                secours=bilan.secours, avertissements=bilan.avertissements)
        except ClarificationNecessaire as e:
            # Les questions apparaissent dans le chat comme un message de l'assistant
            texte = ("Ma description est encore trop vague pour générer des diagrammes fiables. "
                     "Pouvez-vous préciser :\n" + "\n".join(f"- {q}" for q in e.questions))
            Message.objects.create(projet=projet, role="assistant", contenu=texte, modele="clarification")
            Generation.objects.filter(pk=gen_id).update(statut="clarification", pourcentage=100, message=texte)
        except ErreurLLM as e:
            Generation.objects.filter(pk=gen_id).update(statut="erreur", message=f"La génération a échoué : {e}")
        except Exception as e:  # noqa: BLE001 - dernier filet : l'utilisateur voit une erreur propre
            logger.exception("Erreur inattendue pendant la génération")
            Generation.objects.filter(pk=gen_id).update(
                statut="erreur", message=f"La réponse de l'IA n'a pas pu être traitée ({e}). Réessayez.")
    finally:
        close_old_connections()


def lancer_en_arriere_plan(gen):
    threading.Thread(target=executer_generation, args=(gen.pk,), daemon=True).start()
