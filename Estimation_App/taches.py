"""
Génération automatique des estimations (tâche de fond, même principe que Chat_App/jobs.py).

    situation(projet)                 état du projet vis-à-vis de l'estimation (prêt ? à jour ? en cours ? erreur ?)
    assurer(projet, declencheur)      lance une génération SI elle est nécessaire, et renvoie l'estimation en cours (ou None)
    executer(estimation_id)           fait le travail : lecture du projet, appel IA, arithmétique, enregistrement

Règles :
    - données insuffisantes                    -> rien n'est lancé (la page liste les données manquantes) ;
    - dernière estimation à jour (même empreinte) -> rien n'est lancé, aucun appel à Groq ;
    - une génération déjà en cours              -> on la réutilise (contrainte d'unicité en base = verrou) ;
    - dernier essai en erreur pour la même empreinte -> pas de nouvel essai automatique (bouton « Réessayer »).
Une génération « en cours » depuis plus de DELAI_ABANDON est considérée comme interrompue.
"""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone
from pydantic import ValidationError

from Chat_App.groq_client import ErreurLLM, definir_signal_attente

from . import calcul, donnees, ia
from .models import Estimation

logger = logging.getLogger(__name__)

DELAI_ABANDON = timedelta(minutes=10)


def _marquer_abandons(projet):
    limite = timezone.now() - DELAI_ABANDON
    Estimation.objects.filter(projet=projet, etat="en_cours", updated_at__lt=limite).update(
        etat="erreur", ia_statut="erreur", erreur_ia="L'analyse a été interrompue. Réessayez.", message="Interrompue")


def situation(projet):
    """Tout ce dont la page a besoin pour décider quoi afficher."""
    _marquer_abandons(projet)
    collecte = donnees.collecter(projet)
    evaluation = donnees.evaluer(collecte)
    qs = Estimation.objects.filter(projet=projet)
    derniere = qs.filter(etat="terminee").first()
    derniere_tentative = qs.exclude(etat="en_cours").first()
    empreinte = donnees.empreinte(projet)
    return {
        "evaluation": evaluation, "empreinte": empreinte,
        "derniere": derniere,
        "en_cours": qs.filter(etat="en_cours").first(),
        "a_jour": bool(derniere and derniere.empreinte == empreinte),
        # Erreur plus récente que la dernière réussite, sur les mêmes données : on n'insiste pas automatiquement
        "erreur": derniere_tentative if (derniere_tentative and derniere_tentative.etat == "erreur"
                                         and derniere_tentative.empreinte == empreinte) else None,
    }


def assurer(projet, declencheur, s=None):
    """Lance la génération si nécessaire. Renvoie l'estimation en cours, ou None si rien n'est à faire."""
    s = s or situation(projet)
    if s["en_cours"]:
        return s["en_cours"]
    if not s["evaluation"]["suffisant"] or s["a_jour"]:
        return None
    if s["erreur"] and declencheur != "relance":
        return None
    numero = Estimation.objects.filter(projet=projet).count() + 1
    try:
        with transaction.atomic():
            estimation = Estimation.objects.create(
                projet=projet, libelle=f"Estimation n° {numero}", etat="en_cours", origine="ia", declencheur=declencheur,
                empreinte=s["empreinte"], pourcentage=5, message="Préparation de l'analyse…")
    except IntegrityError:                          # une autre requête vient de lancer la génération : on la réutilise
        return Estimation.objects.filter(projet=projet, etat="en_cours").first()
    if getattr(settings, "IA_TACHES_SYNCHRONES", False):
        executer(estimation.pk)
        estimation.refresh_from_db()
    else:
        threading.Thread(target=executer, args=(estimation.pk,), daemon=True).start()
    return estimation


def _progression(pk, pct, message):
    Estimation.objects.filter(pk=pk, etat="en_cours").update(pourcentage=pct, message=message[:200], updated_at=timezone.now())


def executer(estimation_id):
    """Exécute la génération jusqu'au bout. Ne lève jamais d'exception : l'état final est toujours enregistré."""
    close_old_connections()
    definir_signal_attente(lambda restant: _progression(estimation_id, 50, f"Limite de l'API atteinte, nouvel essai dans {restant} s…"))
    try:
        estimation = Estimation.objects.select_related("projet").get(pk=estimation_id)
        projet = estimation.projet
        _progression(estimation_id, 15, "Lecture des besoins et des diagrammes du projet…")
        collecte = donnees.collecter(projet)
        evaluation = donnees.evaluer(collecte)
        if not evaluation["suffisant"]:
            _echec(estimation_id, "Les données du projet ne suffisent plus pour estimer : " + " ".join(m["texte"] for m in evaluation["manquants"]))
            return
        reference = calcul.reference_ucp(collecte["analyse"])
        _progression(estimation_id, 35, "Analyse du projet par l'IA (coût, délai, risques)…")
        resultat = ia.estimer(donnees.contexte_ia(collecte, evaluation), reference)
        _progression(estimation_id, 90, "Vérification de la cohérence et enregistrement…")
        _enregistrer(estimation, resultat, evaluation, reference)
    except ErreurLLM as e:
        _echec(estimation_id, f"L'IA n'a pas pu répondre : {e}")
    except ValidationError:
        _echec(estimation_id, "L'IA a renvoyé une réponse inexploitable, même après correction. Réessayez dans un instant.")
    except Estimation.DoesNotExist:
        pass
    except Exception as e:  # noqa: BLE001 - dernier filet : jamais d'estimation bloquée « en cours »
        logger.exception("Erreur inattendue pendant l'estimation %s", estimation_id)
        _echec(estimation_id, f"L'analyse n'a pas pu aboutir ({e}). Réessayez.")
    finally:
        definir_signal_attente(None)
        close_old_connections()


def _enregistrer(estimation, resultat, evaluation, reference):
    e, c = resultat.estimation, resultat.chiffres
    avertissements = list(resultat.avertissements)
    if c["taille_equipe"] > 1:
        avertissements.append("Le délai suppose que le travail se répartit entre les membres de l'équipe sans perte "
                              "(en pratique, ajouter des personnes ne réduit pas le délai proportionnellement).")
    estimation.detail = {
        "version": ia.VERSION_PROMPT,
        "postes": c["postes"],
        "repartition": c["postes"],
        "niveau_risque": e.niveau_risque,
        "justification_risque": e.justification_risque,
        "justification_parametres": e.parametres.justification,
        "jours_ouvres": str(c["jours_ouvres"]),
        "jours_calendaires": c["jours_calendaires"],
        "reference_ucp": {k: str(v) for k, v in reference.items()} if reference else None,
        "completude": evaluation["completude"],
        "criteres_completude": evaluation["criteres"],
        "limites": evaluation["limites"],
        "compteurs": evaluation["compteurs"],
        "avertissements": avertissements,
    }
    for champ in ("taux_journalier", "taille_equipe", "disponibilite", "jours_par_semaine", "marge_risque",
                  "charge_brute_jh", "charge_jh", "cout_hors_marge", "cout_total", "duree_semaines"):
        setattr(estimation, champ, c[champ])
    if reference:
        estimation.uucw, estimation.uaw, estimation.tcf, estimation.ecf, estimation.ucp = (
            reference["uucw"], reference["uaw"], reference["tcf"], reference["ecf"], reference["ucp"])
    estimation.resume_ia = e.resume
    estimation.hypotheses = e.hypotheses
    estimation.risques = [r.model_dump() for r in e.risques]
    estimation.recommandations = e.recommandations
    estimation.modele_ia = ", ".join(sorted(resultat.modeles))[:200]
    estimation.ia_statut, estimation.erreur_ia = "ok", ""
    estimation.version_methode = ia.VERSION_PROMPT
    estimation.etat, estimation.pourcentage, estimation.message = "terminee", 100, "Terminé"
    estimation.save()


def _echec(estimation_id, message):
    logger.warning("Estimation %s en erreur : %s", estimation_id, message)
    Estimation.objects.filter(pk=estimation_id).update(
        etat="erreur", ia_statut="erreur", erreur_ia=message[:1000], message="Erreur", pourcentage=100, updated_at=timezone.now())
