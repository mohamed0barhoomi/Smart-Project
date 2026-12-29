"""Recommandations et sites signalés. Toutes les organisations de ce fichier sont FICTIVES : elles éprouvent les règles, pas la qualité réelle."""
import json
import re
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.urls import reverse

from Projet_App.models import Projet as ProjetModele
from UtilisateursApp.models import User

from . import controle_site, portee, recommandation as reco, scenarios_fictifs, specialites, vocabulaire_besoins as vb
from .correspondance import normaliser
from .fusion import fusionner, recalculer
from .management.commands import evaluer_recommandations as mesure
from .models import CapaciteEntreprise, Entreprise, ProfilProjet, SourceEntreprise
from .profil_organisation import EDITEUR, OPERATEUR, PRESTATAIRE as REALISE, UTILISATEUR, lire, lire_toutes
from .recommandation import CLIENT, CONCURRENT, ELEVEE, FAIBLE, FORTE, INVESTISSEUR, MOYENNE, PARTENAIRE, PRESTATAIRE

DECLAREE, DEDUITE = CapaciteEntreprise.DECLAREE, CapaciteEntreprise.DEDUITE


def organisation(nom, description="", capacites=(), **champs):
    """capacites : [(libellé, preuve[, extrait])]"""
    champs = {"type_organisation": "ENTREPRISE", "pays": "TN", "statut_verification": "VERIFIEE", **champs}
    e = Entreprise.objects.create(nom=nom, description=description, **champs)
    for libelle, preuve, *extrait in capacites:
        CapaciteEntreprise.objects.create(entreprise=e, type_capacite="SERVICE", libelle=libelle, preuve=preuve, extrait=extrait[0] if extrait else "")
    return e


def projet(nom="", description="", besoins=()):
    return reco.Projet(scenarios_fictifs.passages((nom or "Projet", description, list(besoins))))


def scenario(code):
    return reco.Projet(scenarios_fictifs.passages(scenarios_fictifs.CALIBRAGE[code]))


class Base(TestCase):
    def evaluer(self, p):
        self.resultat = reco.evaluer(p, lire_toutes(Entreprise.objects.all()))
        return self.resultat

    def trouver(self, p, categorie, entreprise):
        return next((x for x in self.evaluer(p).par_categorie[categorie] if x.entreprise == entreprise), None)

    def raison(self, entreprise, categorie):
        return " ".join(r for e, c, r in self.resultat.ecartees if (e, c) == (entreprise, categorie))


class RolesTests(Base):
    def role(self, *args, **champs):
        e = organisation("Org", *args, **champs)
        return set(lire(e, list(e.capacites.all())).roles)

    def test_vendre_exploiter_realiser_utiliser(self):
        self.assertIn(EDITEUR, self.role("Logiciel SaaS de gestion pour les restaurants."))
        self.assertIn(OPERATEUR, self.role("A marketplace for second-hand clothes.", pays="FR"))
        self.assertEqual(self.role("banque tunisienne", pays="MA"), {UTILISATEUR})
        self.assertIn(REALISE, self.role("Développement de logiciels pour les entreprises.", pays="DZ"))

    def test_fiche_vide_aucun_role_suppose(self):
        self.assertEqual(self.role("entreprise tunisienne"), set())

    def test_enseigner_n_est_pas_realiser(self):
        e = organisation("École du code", "Centre de cours.", [("Formation en développement logiciel", DECLAREE), ("Formation en intelligence artificielle", DECLAREE)])
        org = lire(e, list(e.capacites.all()))
        self.assertNotIn(REALISE, org.roles)
        self.assertEqual(org.fournit, {})


class PrestataireTests(Base):
    def test_declaree_compte_plus_que_deduite(self):
        texte = "Développement de logiciels sur mesure pour les entreprises de la région."
        a = organisation("Declare", texte, [("Commerce en ligne", DECLAREE, "Nous créons des boutiques en ligne")])
        b = organisation("Deduit", texte, [("Commerce en ligne", DEDUITE, "E-commerce")])
        p = scenario("commerce")
        ra, rb = self.trouver(p, PRESTATAIRE, a), self.trouver(p, PRESTATAIRE, b)
        self.assertGreater(ra.score, rb.score)
        self.assertEqual([m.niveau_preuve for m in ra.motifs][0], "Déclarée")
        self.assertEqual([m.niveau_preuve for m in rb.motifs][0], "Déduite, à confirmer")
        self.assertEqual(rb.force, FAIBLE)
        self.assertFalse(any("Vérifiée" == m.niveau_preuve for x in (ra, rb) for m in x.motifs))

    def test_manque_signale_mais_pas_eliminatoire(self):
        e = organisation("Atelier", "Développement de logiciels sur mesure pour les entreprises de la région.", [("Commerce en ligne", DECLAREE)])
        rec = self.trouver(scenario("commerce"), PRESTATAIRE, e)
        self.assertIn("Paiement en ligne", rec.manques)
        self.assertEqual(rec.correspondances, ["Commerce en ligne"])
        sans = organisation("Sans lien précis", "Développement de logiciels sur mesure pour les entreprises de la région.")
        self.assertIsNone(self.trouver(scenario("sante"), PRESTATAIRE, sans))
        self.assertIn("offre générale", self.raison(sans, PRESTATAIRE))

    def test_developpement_web_ne_suffit_pas(self):
        e = organisation("Webix", "Agence de développement web et mobile pour les entreprises.", [("Développement web", DECLAREE), ("Développement mobile", DECLAREE)])
        for code in scenarios_fictifs.CALIBRAGE:
            self.assertIsNone(self.trouver(scenario(code), PRESTATAIRE, e), code)

    def test_ia_citee_sans_precision_reste_faible(self):
        services = [("Intelligence artificielle", DECLAREE, "AI Solutions"), ("Développement web", DECLAREE, "Product management, web development and AI solutions.")]
        vague = organisation("Musix", "One-stop-shop for music monetization through fan based sales.", services)
        precis = organisation("Lexix", "Développement de logiciels sur mesure pour les entreprises.", [("Traitement du langage naturel", DECLAREE)])
        p = scenario("recrutement")
        self.assertIn(self.trouver(p, PRESTATAIRE, precis).force, (FORTE, MOYENNE))
        rec = self.trouver(p, PRESTATAIRE, vague)
        self.assertTrue(rec is None or rec.force == FAIBLE)

    def test_travailler_sur_commande_ne_cree_pas_de_correspondance(self):
        e = organisation("Atelier", "Développement de logiciels sur mesure pour les entreprises.", [("Traitement du langage naturel", DEDUITE, "text")])
        rec = self.trouver(scenario("recrutement"), PRESTATAIRE, e)
        precis = sum(m.points for m in rec.motifs if m.explication.startswith("Besoin couvert"))
        self.assertLessEqual(max(m.points for m in rec.motifs if not m.explication.startswith("Besoin couvert")), precis)

    def test_place_de_marche_pas_prestataire_e_commerce(self):
        e = organisation("Souk", "A marketplace for second-hand clothes, available as a mobile application.", [("Commerce en ligne", DECLAREE)])
        p = scenario("commerce")
        self.assertIsNone(self.trouver(p, PRESTATAIRE, e))
        self.assertIn("place de marché", self.raison(e, PRESTATAIRE))
        self.assertIsNotNone(self.trouver(p, CONCURRENT, e))

    def test_utilisateur_de_technologie_pas_prestataire(self):
        e = organisation("Banque Alpha", "banque tunisienne", [("Paiement en ligne", DEDUITE, "Our electronic payment platform")])
        self.assertIsNone(self.trouver(scenario("commerce"), PRESTATAIRE, e))
        self.assertIn("ne la vend pas", self.raison(e, PRESTATAIRE))

    def test_role_inconnu_pas_devine(self):
        e = organisation("Mystère", "entreprise tunisienne", [("Vision par ordinateur", DECLAREE)])
        self.assertIsNone(self.trouver(scenario("sante"), PRESTATAIRE, e))
        self.assertIn("rôle inconnu", self.raison(e, PRESTATAIRE))

    def test_technologie_enfermee_dans_un_autre_produit(self):
        e = organisation("Agri", "Logiciel de suivi agricole qui analyse les parcelles.", [("Vision par ordinateur", DECLAREE)])
        rec = self.trouver(scenario("sante"), PRESTATAIRE, e)
        self.assertTrue(rec is None or rec.force == FAIBLE)

    def test_vendeur_du_meme_produit_concurrent_pas_prestataire(self):
        e = organisation("Ecolix", "Logiciel de gestion scolaire : suivi des absences et bulletins de notes.", [("Gestion scolaire", DECLAREE)])
        p = scenario("education")
        self.assertIsNone(self.trouver(p, PRESTATAIRE, e))
        self.assertEqual(self.trouver(p, CONCURRENT, e).force, FORTE)


class ConcurrentTests(Base):
    def test_meme_secteur_seul_ne_suffit_pas(self):
        e = organisation("Assistance", "Plateforme de mise en relation avec des aides à domicile.", secteur="Santé numérique")
        self.assertIsNone(self.trouver(scenario("sante"), CONCURRENT, e))

    def test_meme_marche_et_memes_fonctions(self):
        e = organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        rec = self.trouver(scenario("recrutement"), CONCURRENT, e)
        self.assertEqual(rec.force, FORTE)
        self.assertIn("Offres d'emploi ou de stage", rec.correspondances)

    def test_vendre_en_ligne_sur_un_autre_marche(self):
        e = organisation("Sejours", "A marketplace for booking guesthouses and travel.", secteur="Tourisme numérique")
        self.assertIsNone(self.trouver(scenario("commerce"), CONCURRENT, e))

    def test_cours_meme_matiere_ou_rien(self):
        p = reco.Projet(scenarios_fictifs.passages(scenarios_fictifs.FINAL["cours"]))          # cours de programmation
        langues = organisation("Parlix", "Online language learning platform.", secteur="Éducation numérique")
        medecine = organisation("Medix", "Medical education platform for students of medicine, with a learning platform.", secteur="Éducation numérique")
        inconnue = organisation("Coursix", "Plateforme de cours en ligne.", secteur="Éducation numérique")
        meme = organisation("Codix", "Formations en développement logiciel et design.", secteur="Formation numérique")
        for e in (langues, medecine):
            self.assertIsNone(self.trouver(p, CONCURRENT, e))
            self.assertIn("enseigne autre chose", self.raison(e, CONCURRENT))
        self.assertEqual(self.trouver(p, CONCURRENT, inconnue).force, FAIBLE)
        rec = self.trouver(p, CONCURRENT, meme)
        self.assertEqual(rec.force, MOYENNE)
        self.assertTrue(any("Même matière" in m.explication for m in rec.motifs))

    def test_boutiques_qui_vendent_autre_chose(self):
        p = projet(description="Boutique en ligne de vêtements, avec un panier et le paiement par carte bancaire.")
        pieces = organisation("Autox", "Online sales site of auto parts, an online store.", secteur="Commerce en ligne")
        mode = organisation("Modix", "Online store for fashion brands.", secteur="Commerce en ligne")
        self.assertIsNone(self.trouver(p, CONCURRENT, pieces))
        self.assertIn("vend autre chose", self.raison(pieces, CONCURRENT))
        self.assertTrue(any("Mêmes produits" in m.explication for m in self.trouver(p, CONCURRENT, mode).motifs))

    def test_logiciel_de_maintenance(self):
        p = reco.Projet(scenarios_fictifs.passages(scenarios_fictifs.FINAL["maintenance"]))
        e = organisation("Gmaox", "Arck CMMS, a maintenance solution designed for Industry 4.0, predicts failures.", secteur="Industrie avancée et robotique")
        voisin = organisation("Robotix", "Robot mobile autonome de surveillance.", secteur="Industrie avancée et robotique")
        self.assertEqual(self.trouver(p, CONCURRENT, e).force, MOYENNE)
        self.assertIsNone(self.trouver(p, CONCURRENT, voisin))

    def test_un_etablissement_n_est_pas_un_concurrent(self):
        organisation("Université A", type_organisation="ENSEIGNEMENT")
        self.assertEqual(self.evaluer(scenario("education")).par_categorie[CONCURRENT], [])


class ClientPartenaireTests(Base):
    def test_client_seulement_si_le_projet_nomme_ce_public(self):
        hopital = organisation("Hôpital A", secteur="Santé", type_organisation="")
        rec = self.trouver(scenario("sante"), CLIENT, hopital)
        self.assertEqual((rec.force, rec.confiance), (MOYENNE, FAIBLE))
        self.assertIsNone(self.trouver(scenario("commerce"), CLIENT, hopital))

    def test_nature_seule_jamais_forte(self):
        organisation("Université A", type_organisation="ENSEIGNEMENT")
        organisation("Hôpital A", secteur="Santé", type_organisation="")
        for code in scenarios_fictifs.CALIBRAGE:
            for categorie in (CLIENT, PARTENAIRE):
                self.assertFalse([x for x in self.evaluer(scenario(code)).par_categorie[categorie] if x.force == FORTE])

    def test_une_preuve_ne_sert_pas_deux_relations(self):
        hopital = organisation("Hôpital A", secteur="Santé", type_organisation="")
        p = projet(description="Application web pour les médecins et les patients : dossier patient, protection des données de santé.")
        self.assertIsNotNone(self.trouver(p, CLIENT, hopital))
        self.assertIsNone(self.trouver(p, PARTENAIRE, hopital))
        self.assertIn("aucune preuve distincte", self.raison(hopital, PARTENAIRE))

    def test_partenaire_par_complement(self):
        livreur = organisation("Livrix", "Intelligent last mile delivery platform for shops in Tunisia.", secteur="Mobilité")
        rec = self.trouver(scenario("commerce"), PARTENAIRE, livreur)
        self.assertEqual(rec.force, FORTE)
        self.assertIn("livraison", rec.motifs[0].projet.lower())
        self.assertIsNone(self.trouver(scenario("commerce"), CONCURRENT, livreur))

    def test_deux_relations_deux_preuves(self):
        e = organisation("Serre", "Logiciel de suivi des cultures et de pilotage de l'irrigation.", secteur="Technologies agricoles")
        p = reco.Projet(scenarios_fictifs.passages(scenarios_fictifs.CONTROLE["agriculture"]))
        concurrent, partenaire = self.trouver(p, CONCURRENT, e), self.trouver(p, PARTENAIRE, e)
        self.assertFalse(set(concurrent.correspondances) & set(partenaire.correspondances))
        self.assertTrue(any("aussi un concurrent" in r for r in partenaire.reserves))


class InvestisseurTests(Base):
    def fonds(self, nom, description, *capacites):
        return organisation(nom, description, [(c, DECLAREE) for c in capacites], type_organisation="INVESTISSEUR", secteur="Capital-investissement")

    def test_secteur_technologie_et_stade(self):
        e = self.fonds("Fonds A", "Société de gestion ; TIC, éducation, santé.", "Capital-amorçage")
        self.assertEqual(self.trouver(scenario("sante"), INVESTISSEUR, e).force, FORTE)

    def test_fonds_generaliste_a_part_et_fonds_etabli_refuse(self):
        b = self.fonds("Fonds B", "SICAR ; tous secteurs.", "Capital-amorçage")
        self.assertIsNone(self.trouver(scenario("sante"), INVESTISSEUR, b))
        self.assertEqual(self.resultat.generalistes, [b])
        self.assertIsNone(self.trouver(scenario("sante"), INVESTISSEUR, self.fonds("Fonds C", "SICAR ; tous secteurs.", "Capital-transmission")))

    def test_secteur_exclu(self):
        e = self.fonds("Fonds D", "SICAR ; tous secteurs sauf commerce.", "Capital-amorçage")
        self.assertIsNone(self.trouver(scenario("commerce"), INVESTISSEUR, e))
        self.assertIn("exclut", self.raison(e, INVESTISSEUR))
        self.trouver(scenario("sante"), INVESTISSEUR, e)
        self.assertNotIn("exclut", self.raison(e, INVESTISSEUR))

    def test_fonds_regional_seulement_dans_sa_region(self):
        e = self.fonds("Fonds R", "SICAR régionale ; Centre-Ouest, tous secteurs.", "Capital-création")
        texte = "Plateforme web de vente en ligne pour les artisans{} : panier et paiement en ligne."
        self.assertIsNone(self.trouver(projet(description=texte.format("")), INVESTISSEUR, e))
        self.assertIsNone(self.trouver(projet(description=texte.format(" de Bizerte")), INVESTISSEUR, e))
        rec = self.trouver(projet(description=texte.format(" de Kasserine")), INVESTISSEUR, e)
        self.assertEqual(rec.force, FORTE)
        self.assertIn("Kasserine", rec.exigences[0])

    def test_une_connexion_securisee_n_est_pas_un_theme_cybersecurite(self):
        e = self.fonds("Fonds Y", "Fonds deep tech ; cybersécurité.", "Capital-amorçage")
        texte = "Application web de gestion scolaire pour les enseignants."
        self.assertIsNone(self.trouver(projet(description=texte, besoins=[("Se connecter avec une authentification forte", "must"), ("Activer l'authentification à deux facteurs", "must")]), INVESTISSEUR, e))
        self.assertIsNotNone(self.trouver(projet(description="Service web de cybersécurité pour les banques.", besoins=[("Tester la cybersécurité d'un site", "must")]), INVESTISSEUR, e))

    def test_listes_differentes_pour_projets_differents(self):
        sante = self.fonds("Fonds S", "Société de gestion ; santé.", "Capital-amorçage")
        agri = self.fonds("Fonds T", "Société de gestion ; développement agricole.", "Capital-amorçage")
        agriculture = reco.Projet(scenarios_fictifs.passages(scenarios_fictifs.CONTROLE["agriculture"]))
        noms = lambda p: [x.entreprise for x in self.evaluer(p).par_categorie[INVESTISSEUR]]
        self.assertEqual((noms(scenario("sante")), noms(agriculture)), ([sante], [agri]))

    def test_early_stage_n_est_pas_un_stage(self):
        e = organisation("Incub", "Supports startups in the early stage phase.", type_organisation="INCUBATEUR")
        self.assertIsNone(self.trouver(scenario("recrutement"), INVESTISSEUR, e))
        self.assertEqual(self.resultat.generalistes, [e])                # et non « finance le recrutement »


SPECIALITES = {"lu_le": "2026-12-28", "etablissements": {
    "info": {"publications": 900, "recherche": [{"champ": "Computer Science", "sous_champ": "Software", "publications": 80}, {"champ": "Medicine", "sous_champ": "Genetics", "publications": 5}]},
    "peu": {"publications": 12, "recherche": [{"champ": "Computer Science", "sous_champ": "Software", "publications": 12}]},
    "prog": {"publications": 0, "recherche": [], "programmes": ["Licence en Informatique"]}}}


@patch("EntreprisesApp.specialites.donnees", lambda: SPECIALITES)
class EtablissementsTests(Base):
    def ecole(self, nom, ror=""):
        return organisation(nom, type_organisation="ENSEIGNEMENT", ror_id=ror)

    def test_pas_interchangeables(self):
        info, prog, nom = self.ecole("Université Un", "info"), self.ecole("Université Deux", "prog"), self.ecole("Institut d'Informatique")
        inconnue, medecine = self.ecole("Université Trois"), self.ecole("Faculté de médecine")
        p = scenario("recrutement")                                       # étudiants, et lecture de CV par IA
        for e in (info, prog, nom):
            self.assertEqual(self.trouver(p, PARTENAIRE, e).force, MOYENNE, e.nom)
        for e in (inconnue, medecine):
            rec = self.trouver(p, PARTENAIRE, e)
            self.assertEqual((rec.force, rec.confiance), (FAIBLE, FAIBLE), e.nom)

    def test_filiere_nommee_par_le_projet(self):
        p = projet(description="Plateforme de cours en ligne pour les étudiants en médecine : anatomie, examens blancs et paiement en ligne.")
        info, medecine = self.ecole("Université Un", "info"), self.ecole("Faculté de médecine")
        self.assertIsNone(self.trouver(p, PARTENAIRE, info))
        self.assertIn("spécialité connue différente", self.raison(info, PARTENAIRE))
        self.assertEqual(self.trouver(p, PARTENAIRE, medecine).force, MOYENNE)

    def test_preuve_citee_et_publications_trop_rares(self):
        rec = self.trouver(scenario("recrutement"), PARTENAIRE, self.ecole("Université Un", "info"))
        motif = next(m for m in rec.motifs if "Spécialité" in m.explication)
        self.assertIn("OpenAlex", motif.organisation)
        self.assertEqual((motif.preuve, rec.confiance), (DEDUITE, MOYENNE))        # des publications ne sont pas une déclaration
        self.assertEqual(self.trouver(scenario("recrutement"), PARTENAIRE, self.ecole("Université Quatre", "peu")).force, FAIBLE)


class LireSpecialitesTests(TestCase):
    def test_fichier_refait_sans_ecrire_en_base(self):
        organisation("Université Un", type_organisation="ENSEIGNEMENT", ror_id="abc")
        sujet = {"count": 7, "field": {"display_name": "Computer Science"}, "subfield": {"display_name": "Software"}}
        reponse = {"results": [{"id": "https://openalex.org/I1", "ror": "https://ror.org/abc", "works_count": 70, "topics": [sujet, sujet]}]}
        with TemporaryDirectory() as dossier, patch("EntreprisesApp.specialites.FICHIER", Path(dossier) / "s.json"), \
                patch("EntreprisesApp.management.commands.lire_specialites.lire_json", return_value=reponse) as lire_json:
            call_command("lire_specialites", stdout=StringIO())
            ecrit = json.loads((Path(dossier) / "s.json").read_text(encoding="utf-8"))
        specialites.donnees.cache_clear()
        self.assertEqual(lire_json.call_count, 1)
        self.assertEqual(ecrit["etablissements"]["abc"]["recherche"], [{"champ": "Computer Science", "sous_champ": "Software", "publications": 14}])
        self.assertEqual(CapaciteEntreprise.objects.count() + SourceEntreprise.objects.count(), 0)

    def test_programmes_sans_avis_ni_temoignages(self):
        blocs = ["Licence en Informatique", "Avis : inscription en Licence en Informatique", "My Master in Computer Science was great", "Départements", "Nos Masters"]
        self.assertEqual(specialites.programmes(blocs, normaliser), ["Licence en Informatique"])


class BesoinsTechniquesTests(Base):
    """Phrases naturelles -> besoin technique, et ce que cela change pour les prestataires seulement."""

    def test_formulations_naturelles(self):
        for libelle, phrases in {
            "Paiement en ligne": ["Régler sa course par carte", "Payer le billet en ligne", "Pay for the ticket online", "Accept payments from members"],
            "Gestion d'entreprise (ERP, CRM)": ["Traitement des commandes du magasin", "Process incoming orders"],
            "Cloud": ["Héberger l'application chez un prestataire", "Host the web application", "Daily backup of the database"],
            "Cybersécurité": ["Protéger le site contre les attaques", "Détecter une intrusion", "Run a security audit every year"],
            "Analyse de données": ["Croiser les données de plusieurs services", "Clean the survey data"],
            "Machine learning": ["Prévoir la demande de la semaine", "Forecast energy use"],
            "Traitement du langage naturel": ["Un chatbot répond aux visiteurs", "Summarize a long document"],
            "Vision par ordinateur": ["Reconnaître une plante sur une photo", "Recognise the plant in a picture", "Read text from a scan with OCR"],
            "Reconnaissance vocale": ["Transcrire une réunion", "Turn speech to text"],
            "API et intégration": ["Synchroniser les stocks avec le logiciel de caisse", "Integrate the app with our accounting software"],
            "Signature électronique": ["Signer le contrat en ligne", "Sign the lease electronically"],
        }.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertTrue(vb.demande(libelle, normaliser(phrase)))

    def test_phrases_sans_rapport(self):
        for libelle, phrase in [
            ("Paiement en ligne", "Payer la salle en espèces"), ("Paiement en ligne", "Afficher le règlement en ligne"),
            ("Géolocalisation", "Écrire un nom sur une carte de crédit"), ("Machine learning", "Use clear and predictable names"), ("Cloud", "Trouver un hébergement pour la nuit"),
            ("Analyse de données", "Traitement des données personnelles"), ("Cybersécurité", "Se connecter avec un mot de passe"),
            ("Analyse de données", "Explain the process so that data can be read"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertFalse(vb.demande(libelle, normaliser(phrase)))

    def test_negation_exclusion_futur(self):
        """(phrase, ce qui est demandé maintenant, exclu, envisagé pour plus tard)"""
        PAY, SIGN, CARTE, CLOUD, CHAT, SMS = "Paiement en ligne", "Signature électronique", "Géolocalisation", "Cloud", "Traitement du langage naturel", "Messagerie et notifications"
        cas = [
            # demandes
            ("The project needs online payment.", {PAY}, set(), set()), ("L'utilisateur pourra payer en ligne.", {PAY}, set(), set()), ("Payer sans contact par carte bancaire.", {PAY}, set(), set()),
            ("Le service ne peut pas fonctionner sans paiement en ligne.", {PAY}, set(), set()), ("The shop cannot work without online payment.", {PAY}, set(), set()),
            ("Online payment is not only useful but required.", {PAY}, set(), set()), ("Reduce no-shows with SMS reminders.", {SMS}, set(), set()),
            ("Signer le contrat sans se déplacer.", {SIGN}, set(), set()),
            # exclusions
            ("Online payment is not included in the project.", set(), {PAY}, set()), ("The app will not include online payment, chatbot or SMS.", set(), {PAY, CHAT, SMS}, set()),
            ("Online payment: out of scope.", set(), {PAY}, set()), ("We do not need cloud hosting because we have servers.", set(), {CLOUD}, set()),
            ("Le paiement en ligne n'est pas prévu.", set(), {PAY}, set()), ("L'application ne gère pas le paiement en ligne.", set(), {PAY}, set()),
            ("Le paiement en ligne, le chatbot et les SMS ne sont pas inclus.", set(), {PAY, CHAT, SMS}, set()), ("Pas inclus dans le projet : le paiement en ligne, les SMS.", set(), {PAY, SMS}, set()),
            ("Hors périmètre\n- paiement en ligne\n- chatbot\n\nVoir les arrêts sur une carte.", {CARTE}, {PAY, CHAT}, set()), ("Paiement en ligne.\nNon inclus dans cette version.", set(), {PAY}, set()),
            # dans la même phrase
            ("Le paiement en ligne n'est pas inclus, une carte interactive montre les arrêts.", {CARTE}, {PAY}, set()), ("Pas de paiement en ligne, mais une carte interactive.", {CARTE}, {PAY}, set()),
            ("The interactive map shows the stops and online payment is excluded.", {CARTE}, {PAY}, set()),
            # plus tard ou facultatif
            ("The project may support electronic signatures later.", set(), set(), {SIGN}), ("The chatbot will be added in a later version.", set(), set(), {CHAT}),
            ("Signature électronique (optionnelle).", set(), set(), {SIGN}), ("À terme, un chatbot sera ajouté.", set(), set(), {CHAT}),
            ("Un chatbot pourrait être envisagé.", set(), set(), {CHAT}), ("Évolutions possibles :\n* chatbot\n* SMS", set(), set(), {CHAT, SMS}), ("Online payment is optional.", set(), set(), {PAY}),
            # ni demandé, ni exclu
            ("L'association n'a pas de paiement en ligne.", set(), set(), set()), ("Show the price so that I don't have to pay by card.", set(), set(), set()),
        ]
        for texte, *attendu in cas:
            lues = portee.lire(texte)
            with self.subTest(texte=texte):
                trouve = [{x for x in vb.BESOINS if any(vb.demande(x, getattr(l, partie)) for l in lues)} for partie in ("actuel", "exclu", "futur")]
                self.assertEqual(trouve, attendu)

    def test_exclu_futur_contradiction(self):
        payo = organisation("Payo", "Solution de paiement en ligne pour les commerçants.", [("Paiement en ligne", DECLAREE), ("Liens de paiement", DECLAREE)], secteur="Paiement en ligne")
        essai = lambda *besoins, description="Louer un vélo pour la journée.": self.trouver(projet("Vélos", description, [(b, "must") for b in besoins]), PRESTATAIRE, payo)
        self.assertEqual(essai("Régler la location par carte").force, MOYENNE)
        self.assertIsNone(essai("Voir les vélos sur une carte", "Le paiement en ligne n'est pas inclus"))
        futur = essai("Voir les vélos sur une carte", "Le paiement en ligne pourrait être ajouté plus tard")
        self.assertTrue(futur is None or futur.force == FAIBLE)
        contredit = essai("Le paiement en ligne est exclu", description="Louer un vélo avec paiement en ligne.")
        self.assertEqual(contredit.force, FAIBLE)
        self.assertTrue(any("exclut" in x for x in contredit.reserves))
        self.assertTrue(any("se contredit" in m for m in self.resultat.messages))

    def test_vague_ou_inhabituel(self):
        suffisant = lambda description, *besoins: projet("Projet", description, [(b, "must") for b in besoins]).profil.suffisant
        for vague in [("Une application web et mobile moderne.", "Facile et rapide"), ("An innovative AI-powered cloud platform.", "It should be scalable"), ("Améliorer la santé des gens.", "Une belle interface"),
                      ("Un blog.", "Pas de paiement en ligne"), ("Un outil utile.", "Un chatbot sera peut-être ajouté plus tard")]:
            with self.subTest(vague=vague):
                self.assertFalse(suffisant(*vague))
        for concret in [("Louer un vélo.", "Régler la location par carte"), ("Aider les copropriétés.", "Signer le contrat en ligne"), ("Dons de livres.", "Voir les points de collecte sur une carte")]:
            with self.subTest(concret=concret):
                self.assertTrue(suffisant(*concret))

    def test_autres_relations_inchangees(self):
        """Le vocabulaire des prestataires n'entre ni dans le profil enregistré, ni dans les besoins lus par les autres relations."""
        p = projet("Billetterie", "Application web pour un festival.", [("Régler sa place par carte", "must")])
        self.assertNotIn("Paiement en ligne", [b[0] for b in p.besoins])
        self.assertIn("Paiement en ligne", [b[0] for b in p.besoins_techniques])

    def test_capacite_deduite_reste_deduite(self):
        e = organisation("Lecture", "Éditeur d'un logiciel.", [("Vision par ordinateur", CapaciteEntreprise.DEDUITE)])
        org = next(o for o in lire_toutes(Entreprise.objects.all()) if o.entreprise == e)
        self.assertEqual({c.preuve for c in org.services["Vision par ordinateur"]}, {CapaciteEntreprise.DEDUITE})

    def test_api_de_paiement_n_est_pas_une_integration(self):
        e = organisation("Payo", "Solution de paiement en ligne.", [("API de paiement", DECLAREE)])
        org = next(o for o in lire_toutes(Entreprise.objects.all()) if o.entreprise == e)
        self.assertNotIn("API et intégration", org.services)


class MesureTests(Base):
    def test_jeux_separes(self):
        mise_au_point, evaluation = mesure.jeu("developpement"), mesure.jeu("evaluation")
        self.assertFalse(set(mise_au_point) & set(evaluation))
        self.assertFalse({s[1] for s, _ in mise_au_point.values()} & {s[1] for s, _ in evaluation.values()})
        self.assertGreaterEqual(sum(not reponses for _, reponses in evaluation.values()), 3)          # projets sans réponse attendue

    def test_justes_fausses_manquees(self):
        organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        projets = {"p": (scenarios_fictifs.CALIBRAGE["recrutement"], {CONCURRENT: {"attendus": ["Absente"], "acceptables": []}})}
        ligne = next(l for l in mesure.noter(projets, lire_toutes(Entreprise.objects.all())) if l[1] == CONCURRENT)
        self.assertEqual(ligne[2:], ([], ["Jobix"], {"Absente": "absente"}, 1))
        projets["p"][1][CONCURRENT]["attendus"] = ["Jobix"]
        ligne = next(l for l in mesure.noter(projets, lire_toutes(Entreprise.objects.all())) if l[1] == CONCURRENT)
        self.assertEqual(ligne[2:], (["Jobix"], [], {}, 1))

    def test_projets_sans_rapport(self):
        organisation("Atelier", "Développement de logiciels sur mesure.", [("Paiement en ligne", DECLAREE), ("Intelligence artificielle", DECLAREE)])
        organisation("Fonds", "Société de gestion ; TIC, santé.", [("Capital-amorçage", DECLAREE)], type_organisation="INVESTISSEUR")
        for code, (s, reponses) in mesure.jeu("evaluation").items():
            if not reponses:
                self.assertFalse(any(self.evaluer(reco.Projet(scenarios_fictifs.passages(s))).par_categorie.values()), code)


class ResultatTests(Base):
    def test_categories_vides_acceptees_et_projet_vague(self):
        organisation("Fabrique", "entreprise tunisienne")
        r = self.evaluer(scenario("finance"))
        self.assertEqual(set(r.par_categorie), set(reco.CATEGORIES))
        self.assertFalse(any(r.par_categorie.values()))
        organisation("Atelier", "Développement de logiciels sur mesure.")
        r = self.evaluer(projet("tessstt", "tessttt"))
        self.assertFalse(any(r.par_categorie.values()))
        self.assertIn("trop vague", r.messages[0])

    def test_force_et_confiance_independantes(self):
        texte = "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures."
        sure = organisation("Sure", texte, secteur="Recrutement en ligne")
        douteuse = organisation("Douteuse", texte, secteur="Recrutement en ligne", statut_verification="NON_VERIFIEE")
        a, b = (self.trouver(scenario("recrutement"), CONCURRENT, e) for e in (sure, douteuse))
        self.assertEqual((a.force, a.score), (b.force, b.score))
        self.assertEqual((a.confiance, b.confiance), (ELEVEE, MOYENNE))
        self.assertIn("identité non vérifiée", b.raisons_confiance)

    def test_chaque_preuve_cite_le_projet_et_l_organisation(self):
        organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        organisation("Atelier", "Développement de logiciels sur mesure.", [("Traitement du langage naturel", DECLAREE)])
        organisation("Université A", type_organisation="ENSEIGNEMENT")
        recs = [x for liste in self.evaluer(scenario("recrutement")).par_categorie.values() for x in liste]
        self.assertGreaterEqual(len(recs), 3)
        for x in recs:
            self.assertTrue(x.motifs)
            self.assertTrue(all(m.projet and m.organisation and m.points > 0 for m in x.motifs))
            # Chaque motif cite un passage du projet, avec l'endroit
            self.assertTrue(all(re.match(r"(BF-\d+|Description|Nom du projet) : « .+ »", e) for e in x.exigences), x.exigences)
            self.assertRegex(x.pourquoi, r"Appuyé sur : (BF-\d+|Description|Nom du projet)")

    def test_meme_resultat_deux_fois_et_rien_en_base(self):
        organisation("Atelier", "Développement de logiciels sur mesure.", [("Commerce en ligne", DECLAREE)])
        lire_ = lambda: [(c, x.entreprise.pk, x.score, x.force) for c, liste in self.evaluer(scenario("commerce")).par_categorie.items() for x in liste]
        with self.assertNumQueries(6):
            self.assertEqual(lire_(), lire_())

    def test_projet_enregistre_et_commande(self):
        user = User.objects.create_user("porteur", "porteur@example.com", "MotDePasse!123")
        p = ProjetModele.objects.create(nom="Stages", description=scenarios_fictifs.CALIBRAGE["recrutement"][1], proprietaire=user)
        organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        self.assertEqual(reco.recommander(p).par_categorie[CONCURRENT][0].entreprise.nom, "Jobix")
        self.assertEqual(ProfilProjet.objects.count(), 1)
        sortie = StringIO()
        call_command("recommander", p.pk, stdout=sortie, no_color=True)
        self.assertIn("Jobix [forte", sortie.getvalue())
        call_command("recommander", "--scenarios", stdout=sortie, no_color=True)
        with self.assertRaises(CommandError):
            call_command("recommander", 99999, stdout=sortie)


class SiteSignaleTests(Base):
    def setUp(self):
        self.e = organisation("Sejours", "A marketplace for wellness stays.", site_web="https://sejours.example.com")
        self.source = SourceEntreprise.objects.create(entreprise=self.e, source="startup_tunisia", date_collecte="2026-12-01T00:00:00Z",
                                                      champs={"nom": "Sejours", "site_web": "https://sejours.example.com", "pays": "TN"})

    def signaler(self):
        call_command("signaler_site", self.e.pk, "--motif", "Domaine racheté", stdout=StringIO())
        self.e.refresh_from_db()

    def page(self):
        self.client.force_login(User.objects.create_user("lecteur", "lecteur@example.com", "MotDePasse!123"))
        return self.client.get(reverse("entreprise:entreprise_detail", args=[self.e.pk])).content.decode()

    def test_lien_desactive_donnees_gardees(self):
        self.signaler()
        page = self.page()
        self.assertNotIn('href="https://sejours.example.com', page)
        self.assertIn("Domaine racheté", page)
        self.assertEqual(self.e.site_web, "https://sejours.example.com")

    def test_survit_au_recalcul_et_cesse_si_l_adresse_change(self):
        self.signaler()
        recalculer(self.e)
        self.e.refresh_from_db()
        self.assertTrue(self.e.site_signale)
        self.source.champs["site_web"] = "https://nouveau.example.com"
        self.source.save()
        recalculer(Entreprise.objects.get(pk=self.e.pk))
        self.e.refresh_from_db()
        self.assertFalse(self.e.site_signale)

    def test_retirer_et_motif_obligatoire(self):
        with self.assertRaises(CommandError):
            call_command("signaler_site", self.e.pk, stdout=StringIO())
        self.signaler()
        call_command("signaler_site", self.e.pk, "--retirer", stdout=StringIO())
        self.assertIn('href="https://sejours.example.com', self.page())

    def test_plus_rien_n_est_lu_sur_ce_site(self):
        self.signaler()
        decision, _ = controle_site.controler({"pages": []}, self.e, [])
        self.assertEqual(decision, controle_site.NON_CONFIRME)

    def test_fusion_garde_le_signalement(self):
        self.signaler()
        gardee = fusionner(organisation("Sejours SARL", pays="FR"), self.e)
        self.assertEqual(gardee.domaine_suspect, "sejours.example.com")

    def test_recommandation_limitee(self):
        self.signaler()
        rec = self.trouver(scenario("commerce"), CONCURRENT, self.e)
        self.assertEqual((rec.force, rec.confiance), (FAIBLE, FAIBLE))
