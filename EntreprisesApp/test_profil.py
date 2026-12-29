"""Profil d'un projet : lecture locale, preuves, mise à jour et compléments de l'IA (toujours simulée ici). Projets fictifs."""
import json
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from Besoin_App.models import Besoin
from Chat_App.groq_client import ErreurLLM
from Chat_App.models import Message
from Projet_App.models import Projet
from UtilisateursApp.models import User

from . import corrections, profil_ia, profil_projet as pp
from .models import ProfilProjet
from .profil_projet import Passage, analyser

SCENARIOS = {
    "recrutement": "Plateforme web qui relie étudiants et recruteurs. Elle analyse les CV et recommande des offres de stage.",
    "commerce": "Online store with a product catalog, a shopping cart and credit card payment. Sellers follow their orders on a dashboard.",
    "sante": "AI-powered web application that helps doctors read medical images of patients. Health data must stay private (GDPR).",
    "education": "Application de gestion scolaire : les enseignants saisissent les examens, les élèves consultent leur emploi du temps.",
    "finance": "Application mobile de suivi des dépenses et du budget, avec facturation et rapprochement bancaire pour les comptables.",
}
COMPETENCES_ATTENDUES = {
    "recrutement": {"Développement web", "Traitement du langage naturel", "Systèmes de recommandation"},
    "commerce": {"Commerce en ligne", "Paiement en ligne", "Analyse de données"},
    "sante": {"Intelligence artificielle", "Vision par ordinateur", "Protection des données", "Développement web"},
    "education": {"Gestion scolaire"},
    "finance": {"Développement mobile", "Gestion comptable et financière"},
}


def lire(texte, lieu="Description", poids=3):
    return analyser([Passage(lieu, texte, poids)])


def libelles(elements):
    return {e["libelle"] for e in elements}


class AnalyseLocaleTests(SimpleTestCase):
    def test_domaine_principal_des_cinq_scenarios(self):
        for code, texte in SCENARIOS.items():
            with self.subTest(code):
                self.assertEqual(lire(texte)["domaines"][0]["code"], code)

    def test_competences_des_cinq_scenarios(self):
        for code, texte in SCENARIOS.items():
            with self.subTest(code):
                self.assertLessEqual(COMPETENCES_ATTENDUES[code], libelles(lire(texte)["competences"]))

    def test_aucune_technologie_supposee(self):
        for code, texte in SCENARIOS.items():
            with self.subTest(code):
                self.assertEqual(lire(texte)["technologies"], [])

    def test_technologies_nommees(self):
        t = lire("API en Django et PostgreSQL, interface ReactJS, application React Native.")["technologies"]
        self.assertEqual(libelles(t), {"Django", "PostgreSQL", "React", "React Native"})

    def test_mots_courants_pas_pris_pour_des_technologies(self):
        t = lire("Users react to posts, go to the page, express their opinion, excel at work and rust is removed. JavaScript only.")
        self.assertEqual(libelles(t["technologies"]), {"JavaScript"})

    def test_mots_entiers_seulement(self):
        self.assertEqual(lire("Un projet capital, rapide et gastronomique.")["competences"], [])

    def test_exclusion_respectee(self):
        self.assertNotIn("Paiement en ligne", libelles(lire("Boutique sans paiement en ligne.")["competences"]))
        self.assertEqual(lire("The API works without Docker.")["technologies"], [])

    def test_chaque_element_a_une_preuve_presente_dans_le_texte(self):
        for texte in SCENARIOS.values():
            analyse = lire(texte)
            for categorie in ("domaines", "competences", "technologies", "publics"):
                for e in analyse[categorie]:
                    self.assertTrue(e["preuves"])
                    self.assertTrue(all(p["extrait"].rstrip("…") in texte for p in e["preuves"]))

    def test_citee_ou_deduite(self):
        origine = lambda texte: {e["libelle"]: e["origine"] for e in lire(texte)["competences"]}["Traitement du langage naturel"]
        self.assertEqual(origine("Uses natural language processing."), pp.CITEE)
        self.assertEqual(origine("Le système analyse les CV."), pp.DEDUITE)

    def test_repeter_un_mot_ne_change_pas_le_poids(self):
        self.assertEqual(lire("Paiement.")["competences"][0]["poids"], lire("Paiement. Paiement. Paiement.")["competences"][0]["poids"])

    def test_mot_isole_du_chat_ne_fait_pas_un_domaine(self):
        self.assertEqual(lire("La livraison est prévue en mai.", "Chat", 1)["domaines"], [])

    def test_texte_vague(self):
        analyse = lire("tessttt")
        self.assertFalse(ProfilProjet(analyse=analyse).suffisant)
        self.assertEqual((analyse["domaines"], analyse["competences"], analyse["technologies"]), ([], [], []))


class ProfilTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("porteur", "porteur@example.com", "MotDePasse!123")
        self.projet = Projet.objects.create(nom="Projet fictif", description=SCENARIOS["recrutement"], proprietaire=self.user)

    def besoin(self, titre, **champs):
        return Besoin.objects.create(projet=self.projet, titre=titre, description=titre, **{"type_besoin": "F", **champs})

    def test_enregistre_puis_reutilise(self):
        profil = pp.obtenir(self.projet)
        with mock.patch.object(pp, "analyser") as analyser_:
            self.assertEqual(pp.obtenir(self.projet).pk, profil.pk)
        analyser_.assert_not_called()

    def test_recalcule_si_le_projet_change(self):
        pp.obtenir(self.projet)
        self.besoin("Paiement par carte bancaire", priorite_moscow="must")
        profil = pp.obtenir(self.projet)
        paiement = next(c for c in profil.competences if c["libelle"] == "Paiement en ligne")
        self.assertEqual(paiement["preuves"][0]["lieu"], "BF-01")
        self.assertEqual(ProfilProjet.objects.count(), 1)

    def test_recalcule_si_les_regles_changent(self):
        pp.obtenir(self.projet)
        with mock.patch.object(pp, "version_vocabulaire", return_value="nouvelle"):
            self.assertEqual(pp.obtenir(self.projet).version, "nouvelle")

    def test_besoin_wont_ignore_mais_numerotation_conservee(self):
        self.besoin("Paiement en ligne", priorite_moscow="wont")
        second = self.besoin("Notification par SMS", priorite_moscow="must")
        passages = pp.collecter(self.projet)
        self.assertEqual([p.lieu for p in passages if p.lieu.startswith("BF")], ["BF-02"])
        self.assertEqual(second.code, "BF-02")
        self.assertNotIn("Paiement en ligne", libelles(pp.obtenir(self.projet).competences))

    def test_reponses_de_l_assistant_non_lues(self):
        Message.objects.create(projet=self.projet, role="assistant", contenu="Je propose Kubernetes et Stripe.")
        Message.objects.create(projet=self.projet, role="user", contenu="Je veux utiliser Docker.")
        self.assertEqual(libelles(pp.obtenir(self.projet).technologies), {"Docker"})

    def test_rien_ne_vient_de_l_utilisateur(self):
        autre = User.objects.create_user("autre", "autre@example.com", "MotDePasse!123", first_name="Python", last_name="Docker")
        avant = pp.obtenir(self.projet)
        self.projet.proprietaire = autre
        self.projet.save()
        apres = pp.obtenir(self.projet)
        self.assertEqual((avant.empreinte, avant.analyse), (apres.empreinte, apres.analyse))

    def test_supprime_avec_le_projet(self):
        pp.obtenir(self.projet)
        self.projet.delete()
        self.assertFalse(ProfilProjet.objects.exists())

    def test_manques_signales(self):
        vide = Projet.objects.create(nom="tessstt", description="tessttt", proprietaire=self.user)
        profil = pp.obtenir(vide)
        self.assertFalse(profil.suffisant)
        self.assertEqual(len(pp.manques(profil)), 4)

    def test_commande(self):
        sortie = StringIO()
        call_command("profil_projet", self.projet.pk, stdout=sortie, no_color=True)
        self.assertIn("Recrutement et emploi", sortie.getvalue())
        with self.assertRaises(CommandError):
            call_command("profil_projet", 99999, stdout=sortie)
        with self.assertRaises(CommandError):
            call_command("profil_projet", "--ia", stdout=sortie)


@override_settings(GROQ_API_KEY="cle-de-test")
class ComplementsIATests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("porteur", "porteur@example.com", "MotDePasse!123")
        self.projet = Projet.objects.create(nom="Projet fictif", proprietaire=self.user, description=(
            "Les visiteurs racontent leur journée à un robot qui leur répond. Le service tourne avec Zorglub. Pas de paiement prévu."))

    def enrichir(self, **propositions):
        reponse = profil_ia.Reponse(**{c: [{"libelle": a, "citation": b} for a, b in valeurs] for c, valeurs in propositions.items()})
        with mock.patch.object(profil_ia, "appeler_structure", return_value=(reponse, "modele-test")) as self.appel:
            return profil_ia.enrichir(self.projet)

    def test_proposition_prouvee_gardee_et_marquee(self):
        profil, message = self.enrichir(
            competences=[("traitement du langage naturel", "un robot qui leur répond")], technologies=[("Zorglub", "Le service tourne avec Zorglub")])
        attente = corrections.en_attente(profil)
        self.assertEqual([(c["libelle"], c["origine"]) for c in attente["competences"]], [("Traitement du langage naturel", "ia")])
        self.assertEqual(attente["competences"][0]["preuves"][0]["lieu"], "Description")
        self.assertEqual(libelles(attente["technologies"]), {"Zorglub"})
        self.assertEqual((profil.competences, profil.technologies), ([], []))          # rien ne compte avant l'accord de l'utilisateur
        self.assertEqual(profil.modele_ia, "modele-test")
        self.assertIn("2 proposition(s) à examiner sur 2", message)

    def test_inventions_rejetees(self):
        profil, message = self.enrichir(
            domaines=[("Astrologie", "Les visiteurs racontent leur journée")],
            competences=[("Blockchain", "Le projet utilise la blockchain"), ("Télépathie", "un robot qui leur répond"),
                         ("Paiement en ligne", "de paiement prévu"), ("Cloud", "Le")],
            technologies=[("React", "Le service tourne avec Zorglub")])
        self.assertEqual(corrections.en_attente(profil), {})
        self.assertIn("0 proposition(s) à examiner sur 6", message)

    def test_doublon_de_l_analyse_locale_ignore(self):
        self.projet.description = "Le système analyse les CV reçus."
        self.projet.save()
        profil, _ = self.enrichir(competences=[("NLP", "Le système analyse les CV reçus"),
                                               ("Traitement du langage naturel", "Le système analyse les CV reçus")])
        self.assertEqual([c["origine"] for c in profil.competences], [pp.DEDUITE])
        self.assertEqual(corrections.en_attente(profil), {})

    def test_panne_garde_le_profil_local(self):
        local = pp.obtenir(self.projet).analyse
        with mock.patch.object(profil_ia, "appeler_structure", side_effect=ErreurLLM("quota")), self.assertLogs(profil_ia.logger, "WARNING"):
            profil, message = profil_ia.enrichir(self.projet)
        self.assertEqual((profil.analyse, profil.date_ia), (local, None))
        self.assertIn("indisponible", message)

    @override_settings(GROQ_API_KEY="")
    def test_sans_cle_aucun_appel(self):
        _, message = self.enrichir()
        self.appel.assert_not_called()
        self.assertIn("non configurée", message)

    def test_complements_effaces_si_le_projet_change(self):
        self.enrichir(technologies=[("Zorglub", "Le service tourne avec Zorglub")])
        self.projet.description = "Autre projet."
        self.projet.save()
        profil = pp.obtenir(self.projet)
        self.assertEqual((profil.complements_ia, profil.modele_ia, profil.date_ia), ({}, "", None))

    def test_projet_modifie_pendant_l_appel(self):
        def modifier(*_):
            Projet.objects.filter(pk=self.projet.pk).update(description="Tout autre chose.")
            pp.obtenir(Projet.objects.get(pk=self.projet.pk))
            return profil_ia.Reponse(technologies=[{"libelle": "Zorglub", "citation": "Le service tourne avec Zorglub"}]), "modele-test"
        with mock.patch.object(profil_ia, "appeler_structure", side_effect=modifier):
            profil, message = profil_ia.enrichir(self.projet)
        self.assertEqual((profil.technologies, profil.complements_ia), ([], {}))
        self.assertIn("a changé", message)

    def test_aucune_donnee_de_l_utilisateur_envoyee(self):
        self.enrichir()
        envoye = json.dumps(self.appel.call_args.args[0], ensure_ascii=False)
        self.assertIn("Zorglub", envoye)
        self.assertNotIn("porteur", envoye)
