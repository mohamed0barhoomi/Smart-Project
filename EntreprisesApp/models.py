"""
Données sur les organisations réelles (entreprises, universités, incubateurs...) et leur provenance.

- Entreprise          : l'organisation. Seul le nom est obligatoire : une information inconnue reste VIDE,
                        elle n'est jamais inventée pour satisfaire la base.
- SourceEntreprise    : d'où viennent les informations (une ligne par source), avec l'adresse, la licence et la date.
- CapaciteEntreprise  : ce que l'organisation propose (services, technologies, produits), avec un niveau de preuve.
- ProfilProjet        : ce dont un projet a besoin, lu dans le projet lui-même (voir profil_projet.py).

La RELATION avec un projet (client potentiel, partenaire, prestataire, investisseur, concurrent) n'est volontairement
PAS un champ d'Entreprise : elle dépend du projet analysé et se calcule pour chacun.
"""
import re

from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from . import corrections as corr, normalisation
from .correspondance import canonique, normaliser, normaliser_nom
from .vocabulaire_projet import COMPETENCES_GENERALES
from .pays import nom_pays


class Entreprise(models.Model):
    """Une organisation réelle."""

    # Ce que l'organisation EST (sa nature), et non sa relation avec un projet.
    TYPES_ORGANISATION = [
        ("ENTREPRISE", "Entreprise"),
        ("ENSEIGNEMENT", "Établissement d'enseignement"),
        ("RECHERCHE", "Centre de recherche"),
        ("INVESTISSEUR", "Fonds ou société d'investissement"),
        ("INCUBATEUR", "Incubateur, accélérateur ou pépinière"),
        ("PUBLIC", "Organisme public"),
        ("ASSOCIATION", "Association ou ONG"),
    ]
    # Porte sur l'IDENTITÉ (l'organisation existe et c'est bien elle), pas sur chaque information de la fiche.
    # Calculé à partir des sources (voir fusion.recalculer).
    NON_VERIFIEE, VERIFIEE, ANCIENNE = "NON_VERIFIEE", "VERIFIEE", "ANCIENNE"
    STATUTS_VERIFICATION = [
        (NON_VERIFIEE, "Non vérifiée"),                # source collaborative, sans contrôle officiel
        (VERIFIEE, "Identité vérifiée"),               # registre, annuaire ou site officiel, à la date indiquée
        (ANCIENNE, "Données anciennes, à confirmer"),  # l'organisation a existé ; rien ne prouve qu'elle existe encore
    ]

    # --- Identité
    nom = models.CharField("nom", max_length=255)
    nom_normalise = models.CharField(max_length=255, editable=False, db_index=True)     # recherche
    cle_nom = models.CharField(max_length=255, editable=False, db_index=True)           # doublons : nom sans forme juridique
    autres_noms = models.JSONField("autres noms", default=list, blank=True)
    type_organisation = models.CharField("type d'organisation", max_length=20, choices=TYPES_ORGANISATION, blank=True)
    secteur = models.CharField("secteur", max_length=100, blank=True)
    description = models.TextField("description", blank=True)
    effectif = models.CharField("effectif", max_length=50, blank=True, help_text="Seulement si une source l'indique.")

    # --- Présence en ligne
    site_web = models.URLField("site web", max_length=500, blank=True)
    domaine = models.CharField(max_length=255, editable=False, db_index=True)           # doublons : déduit du site web
    logo_url = models.URLField("logo", max_length=500, blank=True)
    # Adresse reprise par un tiers : conservée comme donnée, mais plus jamais proposée en lien ni lue. Le signalement porte
    # sur un domaine précis : il cesse de lui-même si l'adresse de l'organisation change.
    domaine_suspect = models.CharField("domaine signalé", max_length=255, blank=True,
                                       help_text="Domaine qui n'appartient plus à l'organisation (ex. : exemple.com).")
    motif_suspect = models.TextField("motif du signalement", blank=True)
    date_suspect = models.DateField("signalé le", null=True, blank=True)

    # --- Localisation
    pays = models.CharField("pays", max_length=2, blank=True, db_index=True,
                            validators=[RegexValidator(r"^[A-Z]{2}$", "Code pays ISO à deux lettres (ex. : TN).")])
    ville = models.CharField("ville", max_length=100, blank=True)
    adresse = models.CharField("adresse", max_length=255, blank=True)

    # --- Identifiants officiels (uniques quand ils sont connus)
    lei = models.CharField("LEI", max_length=20, blank=True)
    wikidata_id = models.CharField("identifiant Wikidata", max_length=20, blank=True)
    ror_id = models.CharField("identifiant ROR", max_length=20, blank=True)
    identifiant_legal = models.CharField("identifiant légal", max_length=50, blank=True,
                                         help_text="Numéro au registre du commerce du pays.")

    # --- Vérification et dates
    statut_verification = models.CharField("vérification", max_length=15, choices=STATUTS_VERIFICATION,
                                           default=NON_VERIFIEE)
    date_verification = models.DateTimeField("vérifiée le", null=True, blank=True)
    date_creation = models.DateTimeField("date de création", auto_now_add=True)
    date_modification = models.DateTimeField("modifiée le", auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "entreprise"
        verbose_name_plural = "entreprises"
        indexes = [models.Index(fields=["type_organisation", "pays"], name="entreprise_type_pays_idx")]
        constraints = [
            # Deux organisations peuvent porter le même nom, mais pas dans le même pays
            models.UniqueConstraint(fields=["nom", "pays"], name="entreprise_nom_pays_unique",
                                    violation_error_message="Une entreprise porte déjà ce nom dans ce pays."),
            models.UniqueConstraint(fields=["lei"], condition=~Q(lei=""), name="entreprise_lei_unique"),
            models.UniqueConstraint(fields=["wikidata_id"], condition=~Q(wikidata_id=""), name="entreprise_wikidata_unique"),
            models.UniqueConstraint(fields=["ror_id"], condition=~Q(ror_id=""), name="entreprise_ror_unique"),
        ]

    def save(self, *args, **kwargs):
        self.nom_normalise, self.cle_nom = normaliser_nom(self.nom), normalisation.cle_nom(self.nom)
        self.domaine = normalisation.domaine(self.site_web)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "nom_normalise", "cle_nom", "domaine"}
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("entreprise:entreprise_detail", args=[self.pk])

    @property
    def site_signale(self):
        """Vrai si l'adresse actuelle est celle qui a été signalée : elle ne doit pas être affichée comme un lien."""
        return bool(self.domaine_suspect) and self.domaine_suspect == self.domaine

    @property
    def nom_pays(self):
        return nom_pays(self.pays)

    @property
    def initiales(self):
        """« ST » pour Sofrecom Tunisie : tient lieu de logo, sans charger d'image extérieure."""
        mots = [m for m in re.findall(r"\w+", self.nom) if len(m) > 2 or m.isupper()] or re.findall(r"\w+", self.nom)
        return "".join(m[0] for m in mots[:2]).upper() if len(mots) > 1 else "".join(mots)[:2].upper()

    @property
    def lieu(self):
        """« Tunis, Tunisie », « Tunisie », « Tunis » ou « »."""
        return ", ".join(v for v in (self.ville, self.nom_pays) if v)

    @property
    def presentation(self):
        """La source qui cite comment l'organisation se présente sur son site (voir presentations.py), ou None. Jamais si son adresse est signalée."""
        return None if self.site_signale or not self.pk else next((s for s in self.sources.all() if s.champs.get("presentation")), None)

    def __str__(self):
        return self.nom


class SourceEntreprise(models.Model):
    """Une source qui a fourni des informations sur une organisation."""

    SAISIE_MANUELLE = "saisie_manuelle"
    SOURCES = [
        ("wikidata", "Wikidata"),
        ("gleif", "GLEIF (LEI)"),
        ("ror", "ROR"),
        ("data_gov_tn", "Données ouvertes tunisiennes (data.gov.tn)"),
        ("startup_tunisia", "Startup Tunisia (portail officiel)"),
        ("opencorporates", "OpenCorporates"),
        ("site_officiel", "Site officiel"),
        ("fichier", "Fichier importé"),
        ("analyse_description", "Analyse de la description"),
        (SAISIE_MANUELLE, "Saisie par un administrateur"),
    ]

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="sources")
    source = models.CharField("source", max_length=20, choices=SOURCES)
    identifiant_externe = models.CharField("identifiant dans la source", max_length=255, blank=True)
    url = models.URLField("adresse", max_length=500, blank=True)
    licence = models.CharField("licence", max_length=100, blank=True)
    # Ce que la source a fourni : {"ville": "Tunis", "capacites": [...], ...}. Les champs de l'entreprise en sont déduits
    # (voir fusion.recalculer) : la fusion ne perd donc jamais l'origine d'une valeur.
    champs = models.JSONField("champs fournis", default=dict, blank=True)
    date_collecte = models.DateTimeField("collectée le")

    class Meta:
        ordering = ["source", "pk"]
        verbose_name = "source"
        constraints = [
            models.UniqueConstraint(fields=["entreprise", "source", "identifiant_externe"], name="source_entreprise_unique"),
        ]
        indexes = [models.Index(fields=["source", "identifiant_externe"], name="source_identifiant_idx")]

    def __str__(self):
        return f"{self.get_source_display()} – {self.entreprise}"


class CapaciteEntreprise(models.Model):
    """Un service, une technologie ou un produit proposé par une organisation."""

    SERVICE, TECHNOLOGIE, PRODUIT = "SERVICE", "TECHNOLOGIE", "PRODUIT"
    TYPES = [(SERVICE, "Service"), (TECHNOLOGIE, "Technologie"), (PRODUIT, "Produit")]
    VERIFIEE, DECLAREE, DEDUITE = "VERIFIEE", "DECLAREE", "DEDUITE"
    PREUVES = [
        (VERIFIEE, "Vérifiée"),                       # lue dans une source citée
        (DECLAREE, "Déclarée"),         # l'organisation le dit elle-même, ou saisie sans preuve
        (DEDUITE, "Déduite, à confirmer"),            # par une règle ou par l'IA ; jamais présentée comme un fait
    ]

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="capacites")
    type_capacite = models.CharField("type", max_length=12, choices=TYPES)
    libelle = models.CharField("libellé", max_length=200)
    # Terme de référence : « JS » et « JavaScript » donnent la même valeur
    libelle_normalise = models.CharField(max_length=200, editable=False, db_index=True)
    preuve = models.CharField("niveau de preuve", max_length=10, choices=PREUVES, default=DECLAREE)
    source = models.ForeignKey(SourceEntreprise, on_delete=models.SET_NULL, null=True, blank=True, related_name="capacites")
    extrait = models.TextField("extrait de la source", blank=True)
    date_ajout = models.DateTimeField("ajoutée le", auto_now_add=True)

    class Meta:
        ordering = ["type_capacite", "libelle"]
        verbose_name = "capacité"
        constraints = [
            models.UniqueConstraint(fields=["entreprise", "type_capacite", "libelle_normalise"], name="capacite_unique"),
        ]

    @staticmethod
    def cle(libelle):
        """Valeur comparable d'un libellé : le terme de référence, ou le texte simplifié s'il n'est pas en alphabet latin."""
        simple = normaliser_nom(libelle)
        return canonique(normaliser(libelle)) if simple.isascii() else simple

    def save(self, *args, **kwargs):
        self.libelle_normalise = self.cle(self.libelle)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.libelle


class JournalImport(models.Model):
    """Historique des imports et des synchronisations. Le curseur permet de reprendre un import interrompu."""

    IMPORT, SYNCHRONISATION = "import", "synchronisation"
    EN_COURS, TERMINE, INTERROMPU = "en_cours", "termine", "interrompu"

    source = models.CharField("source", max_length=20, choices=SourceEntreprise.SOURCES)
    operation = models.CharField("opération", max_length=20, choices=[(IMPORT, "Import"), (SYNCHRONISATION, "Synchronisation")])
    statut = models.CharField("statut", max_length=12, default=EN_COURS,
                              choices=[(EN_COURS, "En cours"), (TERMINE, "Terminé"), (INTERROMPU, "Interrompu")])
    options = models.JSONField("options", default=dict, blank=True)
    curseur = models.JSONField("curseur", default=dict, blank=True)
    compteurs = models.JSONField("compteurs", default=dict, blank=True)
    messages = models.JSONField("messages", default=list, blank=True)
    erreur = models.TextField("erreur", blank=True)
    debut = models.DateTimeField("début", auto_now_add=True)
    fin = models.DateTimeField("fin", null=True, blank=True)

    class Meta:
        ordering = ["-debut", "-pk"]
        verbose_name = "journal d'import"
        verbose_name_plural = "journaux d'import"

    def __str__(self):
        return f"{self.get_operation_display()} {self.get_source_display()} du {self.debut:%d/%m/%Y}"


class ProfilProjet(models.Model):
    """Domaines, compétences, technologies, besoins et publics d'un projet. `analyse` se recalcule ; `corrections` appartient à l'utilisateur."""

    projet = models.OneToOneField("Projet_App.Projet", on_delete=models.CASCADE, related_name="profil_entreprises")
    empreinte = models.CharField("empreinte du contenu", max_length=64)
    version = models.CharField("version des règles", max_length=16)
    analyse = models.JSONField("analyse locale", default=dict)
    # Décisions de l'utilisateur : ni l'analyse ni l'IA n'y touchent (voir corrections.py)
    corrections = models.JSONField("corrections de l'utilisateur", default=dict, blank=True)
    # Propositions de l'IA, sans effet tant que l'utilisateur ne les a pas acceptées
    complements_ia = models.JSONField("compléments de l'IA", default=dict, blank=True)
    modele_ia = models.CharField("modèle d'IA", max_length=100, blank=True)
    date_ia = models.DateTimeField("analysé par l'IA le", null=True, blank=True)
    date_modification = models.DateTimeField("mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "profil de projet"
        verbose_name_plural = "profils de projet"

    def _corrige(self, categorie, elements):
        return corr.appliquer(categorie, elements, self.corrections)

    @property
    def domaines(self):
        return self._corrige("domaines", self.analyse.get("domaines", []))

    @property
    def publics(self):
        return self._corrige("publics", self.analyse.get("publics", []))

    @property
    def competences(self):
        return self._corrige("competences", self.analyse.get("competences", []))

    @property
    def technologies(self):
        return self._corrige("technologies", self.analyse.get("technologies", []))

    @property
    def besoins(self):
        """Besoins concrets (« Paiement en ligne », « Facturation »). Une compétence retirée n'est plus un besoin ; une compétence confirmée en est un."""
        gardes = [e for e in self.analyse.get("besoins_concrets", []) if corr.etat(self.corrections, e["libelle"], ["competences"]) != corr.RETIRE]
        besoins = self._corrige("besoins", gardes)
        connus = {e["libelle"] for e in besoins} | COMPETENCES_GENERALES
        return besoins + [e for e in self.competences if e.get("etat") and e["libelle"] not in connus]

    @property
    def contradictions(self):
        """Celles que l'utilisateur n'a pas encore tranchées."""
        return [c for c in self.analyse.get("contradictions", []) if not corr.etat(self.corrections, c["libelle"], ["competences", "besoins"])]

    @property
    def suffisant(self):
        """
        Faux si le projet est trop vague pour lui recommander des organisations sans inventer. Un besoin concret suffit, même écrit avec
        des mots inhabituels ; un domaine seul ou des mots généraux (« une plateforme cloud innovante ») ne suffisent pas.
        Un projet qui se contredit n'est pas vague : ses recommandations restent faibles et la contradiction est signalée.
        """
        if self.besoins or self.contradictions or self.domaines and (self.competences or self.technologies):
            return True
        precises = [c for c in self.competences if c["libelle"] not in COMPETENCES_GENERALES]
        return bool(precises or self.technologies) and len(self.competences) + len(self.technologies) >= 2

    def __str__(self):
        return f"Profil de {self.projet}"
