"""Contrôles de qualité des données. Lecture seule : rien n'est corrigé automatiquement."""
from collections import Counter
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from .doublons import detecter
from .extraction_capacites import HORS_PERIMETRE
from .fiches import CHAMPS, IDENTIFIANTS, Fiche
from .models import CapaciteEntreprise, Entreprise, JournalImport, SourceEntreprise
from .profil_organisation import _disciplines

ANCIENNETE_MAX = 365        # jours


NOMS_CHAMPS = {"nom": "nom", "autres_noms": "autres noms", "type_organisation": "type", "secteur": "secteur", "description": "description", "presentation": "présentation", "effectif": "effectif",
               "site_web": "site web", "logo_url": "logo", "pays": "pays", "ville": "ville", "adresse": "adresse", "lei": "LEI", "wikidata_id": "Wikidata", "ror_id": "ROR",
               "identifiant_legal": "identifiant légal", "capacites": "services et technologies"}


def identite(entreprise):
    """{libelle, couleur, details} : est-ce bien elle, et existe-t-elle ? Ne dit rien de ses services."""
    libelle, couleur, detail = {
        Entreprise.VERIFIEE: ("vérifiée", "success", "Un registre, un annuaire reconnu ou son site officiel confirme qu'elle existe."),
        Entreprise.ANCIENNE: ("à confirmer", "danger", "Ses données sont anciennes : rien ne prouve qu'elle existe encore."),
    }.get(entreprise.statut_verification, ("non vérifiée", "warning", "Aucune source officielle ne confirme son identité."))
    details = [detail]
    if entreprise.site_signale:
        details.append("L'adresse de son site a été reprise par un tiers.")
        couleur = "danger"
    return {"libelle": libelle, "couleur": couleur, "details": details}


def informations(entreprise, capacites, sources):
    """{libelle, couleur, connus, manques} : ce qu'on sait de son activité. Même « détaillées », ces informations sont déclarées, pas vérifiées."""
    connus, manques = [], []
    decrite = len(entreprise.description) >= 60 or bool(entreprise.presentation)
    (connus if decrite else manques).append("Activité décrite." if decrite else "Activité peu ou pas décrite.")

    declarees = sum(c.preuve == CapaciteEntreprise.DECLAREE for c in capacites)
    deduites = sum(c.preuve == CapaciteEntreprise.DEDUITE for c in capacites)
    verifiees = len(capacites) - declarees - deduites
    offre = bool(declarees or verifiees)
    if entreprise.type_organisation == "ENSEIGNEMENT":
        offre = bool(_disciplines(entreprise)) or offre
        (connus if offre else manques).append("Spécialités connues par son nom, ses programmes ou ses publications." if offre else "Spécialités inconnues.")
    elif entreprise.type_organisation in HORS_PERIMETRE:
        offre = True                                     # un fonds ou un incubateur ne vend pas de service technique
    if capacites:
        connus.append("Services et technologies : " + ", ".join(f"{n} {nom}{'s' if n > 1 else ''}" for n, nom in ((verifiees, "vérifié"), (declarees, "déclaré"), (deduites, "déduit")) if n) + ".")
        if not verifiees:
            manques.append("Aucun de ces services n'a été vérifié.")
    elif entreprise.type_organisation not in HORS_PERIMETRE:
        manques.append("Aucun service ni technologie connu.")
    for valeur, nom in ((entreprise.secteur, "Secteur"), (entreprise.ville, "Ville")):
        if not valeur:
            manques.append(f"{nom} non renseigné{'e' if nom == 'Ville' else ''}.")
    if not sources:
        manques.append("Aucune source enregistrée.")
    elif max(s.date_collecte for s in sources) < timezone.now() - timedelta(days=ANCIENNETE_MAX):
        manques.append("Non relues depuis plus d'un an.")
    libelle, couleur = ("détaillées", "success") if decrite and offre else ("partielles", "warning") if decrite or capacites or offre and entreprise.type_organisation == "ENSEIGNEMENT" else ("très limitées", "danger")
    return {"libelle": libelle, "couleur": couleur, "connus": connus, "manques": manques}


def anomalies():
    """[(entreprise, texte)] : fiches sans origine, valeurs invalides ou sans source, données anciennes."""
    trouvees = []
    limite = timezone.now() - timedelta(days=ANCIENNETE_MAX)
    for e in Entreprise.objects.prefetch_related("sources", "capacites").order_by("pk"):
        sources = list(e.sources.all())
        valeurs = {c: getattr(e, c) for c in CHAMPS if getattr(e, c)}
        if not sources:
            trouvees.append((e, "aucune source : ces données ne peuvent pas être vérifiées"))
        else:
            fournis = {c for s in sources for c in s.champs}
            sans = sorted(set(valeurs) - fournis)
            if sans:
                trouvees.append((e, f"valeur sans source : {', '.join(sans)}"))
            if max(s.date_collecte for s in sources) < limite:
                trouvees.append((e, f"non revue depuis plus de {ANCIENNETE_MAX} jours"))
        for avertissement in Fiche(source=SourceEntreprise.SAISIE_MANUELLE, champs=valeurs).avertissements:
            trouvees.append((e, avertissement))
        if not e.pays:
            trouvees.append((e, "pays inconnu"))
        if any(c.source_id is None for c in e.capacites.all()):
            trouvees.append((e, "capacité sans source"))
    return trouvees


def rapport():
    total = Entreprise.objects.count()
    compter = lambda qs, champ: {x[champ] or "(inconnu)": x["n"] for x in qs.values(champ).annotate(n=Count("pk")).order_by("-n", champ)}
    remplis = {c: Entreprise.objects.exclude(**{c: ""}).count() for c in CHAMPS}
    avec = lambda type_: CapaciteEntreprise.objects.filter(type_capacite=type_).values("entreprise").distinct().count()
    nombres_sources = Counter(Entreprise.objects.annotate(n=Count("sources")).values_list("n", flat=True))
    return {
        "total": total,
        "remplissage": {c: round(100 * n / total) if total else 0 for c, n in remplis.items()},
        "avec_identifiant_officiel": Entreprise.objects.exclude(**{c: "" for c in IDENTIFIANTS}).count(),
        "avec_capacites": {libelle: avec(type_) for type_, libelle in CapaciteEntreprise.TYPES},
        "preuves": compter(CapaciteEntreprise.objects, "preuve"),
        "par_pays": compter(Entreprise.objects, "pays"),
        "par_type": compter(Entreprise.objects, "type_organisation"),
        "par_source": compter(SourceEntreprise.objects, "source"),
        "par_verification": {libelle: Entreprise.objects.filter(statut_verification=code).count()
                             for code, libelle in Entreprise.STATUTS_VERIFICATION},
        "informations": dict(Counter(informations(e, list(e.capacites.all()), list(e.sources.all()))["libelle"] for e in Entreprise.objects.prefetch_related("capacites", "sources"))),
        "nombre_de_sources": {str(n): nombres_sources[n] for n in sorted(nombres_sources)},
        "doublons_possibles": len(detecter()),
        "anomalies": len(anomalies()),
        "imports_interrompus": JournalImport.objects.exclude(statut=JournalImport.TERMINE).count(),
    }
