"""
Exécution des imports : page par page, avec un journal qui permet de reprendre après une panne.

Chaque page est enregistrée avec son curseur dans UNE transaction : une coupure ne laisse jamais une page à moitié
écrite. Relire une page déjà importée ne change rien (voir fusion.integrer).
"""
import logging
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .doublons import CERTAIN
from .fusion import CONFLIT, ECARTEE, integrer
from .models import JournalImport, SourceEntreprise
from .sources import CONNECTEURS
from .sources.base import OptionInvalide, par_lots
from .sources.http import SourceIndisponible, SourceRefusee

logger = logging.getLogger(__name__)
MESSAGES_MAX = 500


class ImportInterrompu(Exception):
    def __init__(self, journal, cause):
        super().__init__(str(cause))
        self.journal = journal


def _integrer_page(page, journal, collectee_le=None):
    compteurs, messages = Counter(journal.compteurs), list(journal.messages)
    for fiche in page.fiches:
        enrichir = bool(journal.options.get("enrichir"))
        resultat = integrer(fiche, controler=True, enrichir=enrichir, collectee_le=collectee_le)
        compteurs["lues"] += 1
        if resultat.action == ECARTEE:
            compteurs["écartées"] += 1
            if not enrichir:                             # sinon presque tout le registre finirait dans le journal
                messages.append(f"Écartée : {resultat.message}")
            continue
        compteurs[resultat.action] += 1
        messages += [f"{fiche.get('nom')} : {a}" for a in fiche.avertissements]
        if resultat.action == CONFLIT:
            messages.append(f"Conflit : {resultat.message}")
            continue
        for autre, r in resultat.a_verifier:
            compteurs["doublons à vérifier"] += 1
            messages.append(f"Doublon {r.niveau if r.niveau == CERTAIN else 'possible'} : n° {resultat.entreprise.pk} "
                            f"{resultat.entreprise.nom} et n° {autre.pk} {autre.nom} ({r.raison})")
    compteurs["écartées"] += len(page.rejets)
    messages += [f"Écartée : {r}" for r in page.rejets]
    journal.compteurs, journal.messages = dict(compteurs), messages[:MESSAGES_MAX]


def importer(source, options, reprendre=False, suivi=None):
    """Importe depuis `source` et renvoie le JournalImport. Lève OptionInvalide ou ImportInterrompu."""
    connecteur = CONNECTEURS[source]()
    if reprendre:
        journal = JournalImport.objects.filter(source=source, operation=JournalImport.IMPORT).first()     # le plus récent
        if journal is None or journal.statut == JournalImport.TERMINE:
            raise OptionInvalide("Aucun import interrompu à reprendre pour cette source.")
        options = journal.options
        connecteur.verifier_options(options)
        journal.statut, journal.erreur = JournalImport.EN_COURS, ""
        journal.save()
    else:
        connecteur.verifier_options(options)
        journal = JournalImport.objects.create(source=source, operation=JournalImport.IMPORT, options=options)

    def travail():
        limite = options.get("limite")
        lues = journal.compteurs.get("lues", 0)
        if limite and lues >= limite:
            return
        for page in connecteur.pages(options, journal.curseur):
            if limite:
                page.fiches = page.fiches[:limite - lues]
            with transaction.atomic():
                _integrer_page(page, journal)
                journal.curseur = page.curseur or {}
                journal.save()
            lues = journal.compteurs.get("lues", 0)
            if suivi:
                suivi(journal)
            if limite and lues >= limite:
                return
    return _executer(journal, travail)


def simuler(source, options):
    """Même traitement qu'un import, puis tout est annulé. Les appels réseau se font avant d'ouvrir la transaction."""
    connecteur = CONNECTEURS[source]()
    connecteur.verifier_options(options)
    pages, lues, limite = [], 0, options.get("limite")
    for page in connecteur.pages(options, {}):
        if limite:
            page.fiches = page.fiches[:limite - lues]
        pages.append(page)
        lues += len(page.fiches)
        if limite and lues >= limite:
            break
    journal = JournalImport(source=source, operation=JournalImport.IMPORT, options=options)
    with transaction.atomic():
        for page in pages:
            _integrer_page(page, journal)
        transaction.set_rollback(True)
    return journal


def synchroniser(source, jours=30, limite=None, suivi=None):
    """Relit les fiches de `source` non revues depuis `jours` jours. Une fiche disparue est signalée, jamais supprimée."""
    connecteur = CONNECTEURS[source]()
    if not connecteur.actualisable:
        raise OptionInvalide(f"La source « {source} » ne se synchronise pas : relancez un import.")
    anciennes = SourceEntreprise.objects.filter(source=source, date_collecte__lt=timezone.now() - timedelta(days=jours))
    identifiants = list(anciennes.exclude(identifiant_externe="").order_by("date_collecte", "pk")
                        .values_list("identifiant_externe", flat=True)[:limite])
    journal = JournalImport.objects.create(source=source, operation=JournalImport.SYNCHRONISATION,
                                           options={"jours": jours, "limite": limite})

    def travail():
        # Pas de curseur : ce qui est relu n'est plus « ancien », donc relancer la commande continue naturellement
        for lot in par_lots(identifiants, 1000 if source == "data_gov_tn" else 50):
            page = connecteur.actualiser(lot)
            presents = {f.identifiant_externe for f in page.fiches}
            absents = [i for i in lot if i not in presents]
            with transaction.atomic():
                _integrer_page(page, journal)
                if absents:
                    journal.compteurs["introuvables"] = journal.compteurs.get("introuvables", 0) + len(absents)
                    journal.messages = [*journal.messages, *(f"Introuvable dans la source : {i}" for i in absents)][:MESSAGES_MAX]
                journal.save()
            if suivi:
                suivi(journal)
    return _executer(journal, travail)


def _executer(journal, travail):
    try:
        travail()
    except BaseException as e:                           # y compris Ctrl+C : le journal doit rester exact
        journal.refresh_from_db()                        # dernier état réellement enregistré
        journal.statut, journal.fin = JournalImport.INTERROMPU, timezone.now()
        journal.erreur = str(e)[:500] or type(e).__name__
        journal.save()
        if isinstance(e, (SourceIndisponible, SourceRefusee, KeyError, TypeError)):    # KeyError/TypeError : format changé
            logger.warning("Import %s interrompu : %r", journal.source, e)
            cause = e if isinstance(e, (SourceIndisponible, SourceRefusee)) else f"format de réponse inattendu ({e!r})"
            raise ImportInterrompu(journal, cause) from e
        raise
    journal.statut, journal.fin, journal.curseur = JournalImport.TERMINE, timezone.now(), {}
    journal.save()
    return journal
