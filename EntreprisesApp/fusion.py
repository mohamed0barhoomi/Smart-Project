"""
Enregistrement des fiches et fusion d'entreprises, sans jamais perdre l'origine d'une valeur.

Principe : chaque source garde ses propres valeurs (SourceEntreprise.champs). Les champs et les capacités d'une
entreprise en sont le RÉSULTAT, recalculé après chaque changement. Une source plus fiable l'emporte ; si elle retire
une valeur, celle de la source suivante réapparaît.
"""
from dataclasses import dataclass, field
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from .doublons import CERTAIN, candidats
from .fiches import CHAMPS, IDENTIFIANTS
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise

# De la plus fiable à la moins fiable. « fichier » : sélection relue par une personne, page consultée à l'appui. Une correction faite par un administrateur l'emporte toujours, même vide.
PRIORITE = ("saisie_manuelle", "site_officiel", "gleif", "ror", "fichier", "startup_tunisia", "wikidata", "data_gov_tn", "opencorporates",
            "analyse_description")
# Exception : GLEIF donne la raison sociale (« ARAB TUNISIAN BANK SA »), moins lisible que le nom usuel
PRIORITE_NOM = ("saisie_manuelle", "site_officiel", "ror", "fichier", "startup_tunisia", "wikidata", "data_gov_tn", "opencorporates", "gleif", "analyse_description")
_PREUVES = (CapaciteEntreprise.VERIFIEE, CapaciteEntreprise.DECLAREE, CapaciteEntreprise.DEDUITE)

CREEE, MISE_A_JOUR, INCHANGEE, CONFLIT, ECARTEE = "créée", "mise à jour", "inchangée", "conflit", "écartée"


class FusionImpossible(ValueError):
    pass


@dataclass
class Resultat:
    action: str
    entreprise: Entreprise | None = None
    message: str = ""
    a_verifier: list = field(default_factory=list)       # doublons probables : [(entreprise, Rapprochement)]


# ---------------------------------------------------------------- Recalcul à partir des sources
def _triees(sources, priorite=PRIORITE):
    return sorted(sources, key=lambda s: (priorite.index(s.source), -s.date_collecte.timestamp(), s.pk))


def _verification(sources):
    """(statut, date) : le choix d'un administrateur, sinon la meilleure preuve parmi les sources."""
    def statut(s):
        return s.champs.get("fiabilite", Entreprise.NON_VERIFIEE)

    # Une source qui ne donne que des compléments lus sur le site ne dit rien de l'identité
    sources = [s for s in sources if set(s.champs) - {"capacites", "presentation", "ville", "adresse"}] or sources
    manuelles = [s for s in sources if s.source == SourceEntreprise.SAISIE_MANUELLE and "fiabilite" in s.champs]
    ordre = (Entreprise.VERIFIEE, Entreprise.NON_VERIFIEE, Entreprise.ANCIENNE)
    meilleur = min(map(statut, manuelles or sources), key=ordre.index)
    if meilleur != Entreprise.VERIFIEE:
        return meilleur, None
    return meilleur, max(_date_verification(s) for s in manuelles or sources if statut(s) == meilleur)


def _date_verification(source):
    jour = source.champs.get("verifiee_le")
    return timezone.make_aware(datetime.fromisoformat(jour)) if jour else source.date_collecte


def recalculer(entreprise, champs_retires=()):
    """Recalcule les champs et les capacités. `champs_retires` : champs vidés si plus aucune source ne les fournit."""
    sources = list(entreprise.sources.all())
    for champ in CHAMPS:
        for s in _triees(sources, PRIORITE_NOM if champ == "nom" else PRIORITE):
            valeur = s.champs.get(champ)
            # Une valeur VIDE saisie par un administrateur est une correction : elle masque les autres sources
            if valeur or (valeur == "" and champ != "nom" and s.source == SourceEntreprise.SAISIE_MANUELLE):
                setattr(entreprise, champ, valeur)
                break
        else:
            if champ in champs_retires and champ != "nom":
                setattr(entreprise, champ, "")
    noms = [entreprise.nom, *(nom for s in _triees(sources) for nom in (s.champs.get("nom"), *s.champs.get("autres_noms", [])) if nom)]
    entreprise.autres_noms = list(dict.fromkeys(noms))[1:]
    if sources:
        entreprise.statut_verification, entreprise.date_verification = _verification(sources)
    entreprise.save()
    _recalculer_capacites(entreprise, sources)


def _recalculer_capacites(entreprise, sources):
    """Une ligne par capacité, rattachée à la source qui en donne la meilleure preuve."""
    exclues = {tuple(x) for s in sources for x in s.champs.get("capacites_exclues", [])}
    voulues = {}
    for s in _triees(sources):
        for c in s.champs.get("capacites", []):
            cle = (c["type"], CapaciteEntreprise.cle(c["libelle"]))
            if cle not in exclues and (cle not in voulues or _PREUVES.index(c["preuve"]) < _PREUVES.index(voulues[cle][1]["preuve"])):
                voulues[cle] = (s, c)
    for ligne in entreprise.capacites.all():
        trouvee = voulues.pop((ligne.type_capacite, ligne.libelle_normalise), None)
        if trouvee is None:
            if ligne.source_id:                          # une ligne sans source n'est pas gérée ici : on la laisse
                ligne.delete()
            continue
        s, c = trouvee
        nouvelles = {"source_id": s.pk, "libelle": c["libelle"], "preuve": c["preuve"], "extrait": c.get("extrait", "")}
        if any(getattr(ligne, k) != v for k, v in nouvelles.items()):
            for k, v in nouvelles.items():
                setattr(ligne, k, v)
            ligne.save()
    for (type_, _), (s, c) in voulues.items():
        CapaciteEntreprise.objects.create(entreprise=entreprise, source=s, type_capacite=type_, libelle=c["libelle"],
                                          preuve=c["preuve"], extrait=c.get("extrait", ""))


# ---------------------------------------------------------------- Enregistrement d'une fiche
def integrer(fiche, controler=False, enrichir=False, collectee_le=None):
    """Crée ou met à jour l'entreprise décrite par la fiche. Relancer avec la même fiche ne change rien.

    controler : ne crée pas une entreprise dont l'identification est insuffisante (Fiche.insuffisance).
    enrichir  : ne crée jamais d'entreprise, complète seulement celles qui existent.
    collectee_le : quand la source a été lue, si ce n'est pas maintenant (import d'un aperçu).
    Renvoie un Resultat. « conflit » : rien n'est écrit, une personne doit trancher."""
    try:
        with transaction.atomic():
            return _integrer(fiche, controler, enrichir, collectee_le or timezone.now())
    except IntegrityError as e:                          # dernier filet : la transaction est annulée, l'import continue
        return Resultat(CONFLIT, message=f"« {fiche.get('nom')} » refusée par la base : {e}")


def _integrer(fiche, controler, enrichir, collectee_le):
    connue = None
    if fiche.identifiant_externe:
        connue = SourceEntreprise.objects.select_related("entreprise").filter(
            source=fiche.source, identifiant_externe=fiche.identifiant_externe).first()
    proches = [(e, r) for e, r in candidats(fiche) if not connue or e.pk != connue.entreprise_id]
    certains = [(e, r) for e, r in proches if r.niveau == CERTAIN]
    if connue is None and len(certains) > 1:
        noms = ", ".join(f"n° {e.pk} {e.nom}" for e, _ in certains)
        return Resultat(CONFLIT, message=f"« {fiche.get('nom')} » correspond à plusieurs entreprises : {noms}", a_verifier=certains)

    entreprise = connue.entreprise if connue else certains[0][0] if certains else None
    if entreprise is None:
        raison = "absente de la base (enrichissement seul)" if enrichir else fiche.insuffisance() if controler else ""
        if raison:
            return Resultat(ECARTEE, message=f"{fiche.get('nom')} : {raison}")
    probables = [(e, r) for e, r in proches if entreprise is None or e.pk != entreprise.pk]
    conflit = _identifiant_pris(fiche, entreprise) or _nom_pris(fiche, entreprise)
    if conflit:
        return Resultat(CONFLIT, entreprise, conflit, probables)

    champs = dict(fiche.champs)
    if fiche.autres_noms:
        champs["autres_noms"] = fiche.autres_noms
    if fiche.capacites:
        champs["capacites"] = fiche.capacites
    if fiche.fiabilite != Entreprise.NON_VERIFIEE:
        champs["fiabilite"] = fiche.fiabilite
    if fiche.verifiee_le:
        champs["verifiee_le"] = fiche.verifiee_le
    action = MISE_A_JOUR if entreprise else CREEE
    if entreprise is None:
        entreprise = Entreprise.objects.create(nom=fiche.get("nom"), pays=fiche.get("pays"))
    source = connue or entreprise.sources.filter(source=fiche.source, identifiant_externe=fiche.identifiant_externe).first()
    nouvelles = {"champs": champs, "url": fiche.url, "licence": fiche.licence}
    if source and all(getattr(source, k) == v for k, v in nouvelles.items()):
        source.date_collecte = max(source.date_collecte, collectee_le)       # revue, sans changement
        source.save(update_fields=["date_collecte"])
        _, date = _verification(list(entreprise.sources.all()))
        Entreprise.objects.filter(pk=entreprise.pk).update(date_verification=date)       # la fiche, elle, n'a pas changé
        return Resultat(INCHANGEE, entreprise, a_verifier=probables)
    source = source or SourceEntreprise(entreprise=entreprise, source=fiche.source, identifiant_externe=fiche.identifiant_externe)
    anciens = set(source.champs)
    for k, v in nouvelles.items():
        setattr(source, k, v)
    source.date_collecte = collectee_le
    source.save()
    recalculer(entreprise, champs_retires=anciens)
    return Resultat(action, entreprise, a_verifier=probables)


def _identifiant_pris(fiche, entreprise):
    for champ in IDENTIFIANTS:
        if fiche.get(champ):
            autre = Entreprise.objects.filter(**{champ: fiche.get(champ)}).exclude(pk=getattr(entreprise, "pk", None)).first()
            if autre:
                return f"{champ} {fiche.get(champ)} appartient déjà à l'entreprise n° {autre.pk} {autre.nom}"
    return ""


def _nom_pris(fiche, entreprise):
    """La base refuse deux entreprises de même nom dans le même pays : on le signale au lieu d'échouer."""
    pays = fiche.get("pays") or getattr(entreprise, "pays", "")
    autre = Entreprise.objects.filter(nom=fiche.get("nom"), pays=pays).exclude(pk=getattr(entreprise, "pk", None)).first()
    return f"« {fiche.get('nom')} » existe déjà dans ce pays (n° {autre.pk}) sans certitude que ce soit la même" if autre else ""


# ---------------------------------------------------------------- Fusion de deux entreprises
def verifier_fusion(gardee, absorbee):
    """Lève FusionImpossible si un identifiant officiel prouve que ce sont deux organisations."""
    if gardee.pk == absorbee.pk:
        raise FusionImpossible("Il faut deux entreprises différentes.")
    for champ in IDENTIFIANTS:
        a, b = getattr(gardee, champ), getattr(absorbee, champ)
        if a and b and a != b:
            raise FusionImpossible(f"{champ} différents ({a} et {b}) : ce sont deux organisations distinctes.")


@transaction.atomic
def fusionner(gardee, absorbee):
    """Réunit deux fiches de la même organisation dans `gardee`, puis supprime `absorbee`. Toutes les sources sont conservées."""
    verifier_fusion(gardee, absorbee)
    for source in absorbee.sources.all():
        jumelle = gardee.sources.filter(source=source.source, identifiant_externe=source.identifiant_externe).first()
        if jumelle is None:
            source.entreprise = gardee
            source.save(update_fields=["entreprise"])
            continue
        listes = {}
        for cle in ("capacites", "capacites_exclues", "autres_noms"):
            valeurs = jumelle.champs.get(cle, []) + [v for v in source.champs.get(cle, []) if v not in jumelle.champs.get(cle, [])]
            if valeurs:
                listes[cle] = valeurs
        if source.champs.get("nom") and source.champs["nom"] != jumelle.champs.get("nom"):
            listes["autres_noms"] = [*listes.get("autres_noms", []), source.champs["nom"]]
        jumelle.champs = {**source.champs, **jumelle.champs, **listes}
        jumelle.url, jumelle.licence = jumelle.url or source.url, jumelle.licence or source.licence
        jumelle.save()
    deja = set(gardee.capacites.values_list("type_capacite", "libelle_normalise"))
    for c in absorbee.capacites.filter(source=None):
        if (c.type_capacite, c.libelle_normalise) not in deja:
            c.entreprise = gardee
            c.save()
    restes = {champ: getattr(absorbee, champ) for champ in CHAMPS}
    if absorbee.domaine_suspect and not gardee.domaine_suspect:
        for champ in ("domaine_suspect", "motif_suspect", "date_suspect"):
            setattr(gardee, champ, getattr(absorbee, champ))
    # Rechargée sans ses lignes déplacées, puis supprimée AVANT de reprendre ses identifiants uniques
    Entreprise.objects.get(pk=absorbee.pk).delete()
    for champ, valeur in restes.items():
        if valeur and not getattr(gardee, champ):
            setattr(gardee, champ, valeur)
    recalculer(gardee)
    return gardee
