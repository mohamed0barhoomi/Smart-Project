"""Plan d'action et brouillons de message. Organisations et projets fictifs ; IA simulée au moment où la requête partirait chez Groq."""
import json
from unittest import mock

from django.urls import reverse

from Besoin_App.models import Besoin
from Chat_App.groq_client import ErreurLLM
from UtilisateursApp.models import User

from . import plan_action as plan, recommandation as reco
from .test_pages import Base, organisation

TEXTE = ("Plateforme web qui relie étudiants, jeunes diplômés et recruteurs. Elle analyse les CV et recommande des offres de stage : dépôt de CV et suivi des candidatures pour les recruteurs. "
         "Le système utilise l'intelligence artificielle. Contact : Zohra Testeuse, porteur@example.com, +216 20 123 456.")
MESSAGE = ("Bonjour, je prépare une plateforme web d'offres de stage pour les étudiants, avec dépôt de CV et suivi des candidatures. Votre activité me semble proche de ce projet. "
           "%s Je reste disponible pour vous présenter le projet et répondre à vos questions. Cordialement,")


class PlanBase(Base):
    def setUp(self):
        super().setUp()
        User.objects.filter(pk=self.user.pk).update(first_name="Zohra", last_name="Testeuse")
        self.user.refresh_from_db()
        self.concurrent = organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        self.prestataire = organisation("Codéa", "Développement de logiciels sur mesure pour ses clients. Contact : info@codea.tn",
                                        [("Machine learning", "DECLAREE", "Machine learning"), ("Intelligence artificielle", "DECLAREE", "Intelligence artificielle"), ("Développement web", "DECLAREE", "Développement web")], secteur="Services informatiques")
        self.partenaire = organisation("Institut Supérieur d'Informatique de Fictiville", "Formations en informatique.", type_organisation="ENSEIGNEMENT")
        self.p = self.projet(TEXTE, nom="Stagio")
        for titre in ("Déposer un CV et en extraire les compétences par intelligence artificielle", "Recommander des offres grâce au machine learning"):
            Besoin.objects.create(projet=self.p, titre=titre, description=titre, type_besoin="F", priorite_moscow="must")
        self.adresse = reverse("entreprise:plan_action", args=[self.p.pk])
        choisies = plan.candidates(reco.recommander(self.p))
        self.numeros = {x.entreprise.nom: i for i, x in enumerate(choisies, 1)}
        self.relations = {x.entreprise.nom: x.categorie for x in choisies}

    def ia(self, *reponses):
        return mock.patch("ai.llm.appeler_llm", side_effect=[r if isinstance(r, Exception) else (r, "modele-fictif") for r in reponses])

    def etape(self, e, phrase, citation, action="message"):
        return {"organisation": self.numeros[e.nom], "phrase": phrase.format(e.nom), "citation": citation, "action": action}

    def bonnes(self):
        return [self.etape(self.partenaire, "Proposez à l'{} une collaboration sur les offres de stage.", "Formations en informatique"),
                self.etape(self.prestataire, "Vérifiez avec {} si le développement web de votre projet l'intéresse.", "Développement de logiciels sur mesure"),
                self.etape(self.concurrent, "Comparez votre suivi des candidatures à celui de {} pour trouver une différence.", "suivi des candidatures", "message")]

    def message(self, e, relation, **plus):
        return self.client.post(reverse("entreprise:brouillon_message", args=[self.p.pk, e.pk]), {"relation": relation, **plus})


class PlanTests(PlanBase):
    def test_trois_etapes_et_jamais_de_message_a_un_concurrent(self):
        with self.ia({"etapes": self.bonnes()}) as appel:
            html = self.client.post(self.adresse).json()["html"]
        self.assertEqual((appel.call_count, html.count("plan-numero"), html.count("data-message="), html.count("Voir la fiche")), (1, 3, 2, 1))
        self.assertIn(f"/entreprises/{self.concurrent.pk}/?projet={self.p.pk}&amp;relation=concurrent", html)
        self.assertNotIn(reverse("entreprise:brouillon_message", args=[self.p.pk, self.concurrent.pk]), html)

    def test_ni_nom_ni_email_ni_telephone_envoyes(self):
        with self.ia({"etapes": self.bonnes()}) as appel:
            self.client.post(self.adresse)
        with self.ia({"objet": "Demande de devis", "message": MESSAGE % "Pouvez-vous me faire parvenir un devis ?"}) as redige:
            self.assertEqual(self.message(self.prestataire, "prestataire").status_code, 200)
        for envoi in (appel, redige):
            texte = json.dumps(envoi.call_args.args[0], ensure_ascii=False).lower()
            for secret in ("zohra", "testeuse", "porteur@", "example.com", "20 123 456", "info@codea"):
                self.assertNotIn(secret, texte)
            self.assertIn("dépôt de cv", texte)
        self.assertNotIn("Jobix", json.dumps(redige.call_args.args[0], ensure_ascii=False))      # une seule organisation par message

    def test_masquer_sans_accents_ni_casse_et_sans_toucher_aux_mots(self):
        self.user.first_name, self.user.last_name = "Héla", "Ben Test"
        self.assertEqual(plan.masquer("Projet de HELA BEN TEST, porteur. Tester depuis 2014-2026.", self.user), "Projet de [retiré], [retiré]. Tester depuis 2014-2026.")

    def test_etapes_refusees(self):
        bonnes = self.bonnes()
        e, c = self.prestataire, "Développement de logiciels sur mesure"
        mauvaises = {
            "hors liste": {**bonnes[1], "organisation": 99}, "sans nom": {**bonnes[1], "phrase": "Demandez un devis à cette entreprise pour votre projet."},
            "citation": self.etape(e, "Demandez un devis à {} pour votre projet.", "blockchain et robotique"),
            "prix": self.etape(e, "Demandez à {} un devis de 5000 pour votre projet.", c), "monnaie": self.etape(e, "Demandez à {} un devis en euros pour votre projet.", c),
            "contact": self.etape(e, "Écrivez à {} sur contact@codea.tn pour votre projet.", c), "personne": self.etape(e, "Demandez un devis à Karim chez {} pour votre projet.", c),
            "deux phrases": self.etape(e, "Lisez la fiche de {}. Demandez un devis pour votre projet.", c), "anglais": self.etape(e, "Ask {} for a quote about web development.", c), "sans impératif": self.etape(e, "Vous demandez un devis à {} pour votre projet.", c),
            "concurrent": self.etape(self.concurrent, "Proposez un partenariat à {} pour votre projet de stage.", "suivi des candidatures")}
        for cas, mauvaise in mauvaises.items():
            autres = [b for b in bonnes if b["organisation"] != (self.numeros["Jobix"] if cas == "concurrent" else self.numeros[e.nom])]
            with self.subTest(cas), self.ia(*[{"etapes": [*autres, mauvaise]}] * 2) as appel, self.assertLogs(plan.logger, "WARNING"):
                r = self.client.post(self.adresse)
                self.assertEqual((r.status_code, appel.call_count), (503, 2))
                self.assertIn("pas pu être créé", r.json()["erreur"])

    def test_une_etape_refusee_est_redemandee(self):
        bonnes = self.bonnes()
        with self.ia({"etapes": bonnes[:2]}, {"etapes": bonnes[2:]}) as appel, self.assertLogs(plan.logger, "WARNING"):
            self.assertEqual(self.client.post(self.adresse).status_code, 200)
        self.assertIn("Réponse refusée", appel.call_args.args[0][-1]["content"])

    def test_pannes_et_reponses_illisibles(self):
        for reponses in ((ErreurLLM("clé secrète gsk_123"),), ({"etapes": "non"}, {})):
            with self.subTest(reponses), self.ia(*reponses), self.assertLogs(plan.logger, "WARNING") as journal:
                r = self.client.post(self.adresse)
            self.assertEqual(r.status_code, 503)
            self.assertNotIn("gsk_", r.content.decode() + str(journal.output))
        self.assertEqual(self.client.get(reverse("entreprise:recommandations", args=[self.p.pk])).status_code, 200)

    def test_attente_du_quota_limitee(self):
        with self.assertRaises(ErreurLLM), plan._attente_courte():
            from Chat_App.groq_client import _attendre
            _attendre(plan.ATTENTE_MAX + 5)

    def test_trop_peu_d_organisations_n_appelle_pas_l_ia(self):
        self.concurrent.delete()
        self.partenaire.delete()
        with self.ia() as appel:
            self.assertIn("pas assez", self.client.post(self.adresse).json()["erreur"])
        appel.assert_not_called()

    def test_acces_et_page(self):
        page = self.client.get(reverse("entreprise:recommandations", args=[self.p.pk]))
        self.assertContains(page, 'id="plan-ouvrir"')
        self.assertNotContains(page, "Corriger")
        self.assertEqual(self.client.get(f"{reverse('entreprise:recommandations', args=[self.p.pk])}profil/").status_code, 404)      # page supprimée
        with self.ia() as appel:
            self.assertEqual(self.client.get(self.adresse).status_code, 405)
            self.client.force_login(User.objects.create_user("autre", "autre@example.com", "MotDePasse!123"))
            self.assertEqual((self.client.post(self.adresse).status_code, self.message(self.prestataire, "prestataire").status_code), (404, 404))
            self.client.logout()
            self.assertEqual(self.client.post(self.adresse).status_code, 302)
        appel.assert_not_called()


class MessageTests(PlanBase):
    DEMANDE = "Pouvez-vous me faire parvenir un devis ?"

    def test_brouillon_signe_et_adapte(self):
        with self.ia({"objet": "Demande de devis", "message": MESSAGE % self.DEMANDE + "\nZohra Dupont"}) as appel:
            r = self.message(self.prestataire, "prestataire", autre=1).json()
        self.assertTrue(r["message"].endswith("Cordialement,\n[Votre nom]"))
        self.assertLess(len(r["message"].split()), plan.MOTS_MAX)
        self.assertIn("demander un devis", appel.call_args.args[0][0]["content"])
        self.assertIn("formulation différente", appel.call_args.args[0][0]["content"])
        with self.ia({"objet": "Collaboration", "message": MESSAGE % "Seriez-vous ouverts à une collaboration ?"}) as appel:
            self.assertEqual(self.message(self.partenaire, "partenaire").status_code, 200)
        self.assertIn("proposer une collaboration", appel.call_args.args[0][0]["content"])
        self.assertIn("éligible", plan.BUTS[reco.INVESTISSEUR][0])

    def test_jamais_pour_un_concurrent_ni_hors_recommandation(self):
        inconnue = organisation("Zed", "Boulangerie.")
        with self.ia() as appel:
            for e, relation in ((self.concurrent, "concurrent"), (self.concurrent, "partenaire"), (inconnue, "prestataire"), (self.prestataire, "x"), (self.prestataire, "")):
                self.assertEqual(self.message(e, relation).status_code, 503)
        appel.assert_not_called()

    def test_brouillons_refuses(self):
        for cas, ajout in {"sans devis": "Merci.", "nom": f"{self.DEMANDE} J'ai parlé avec Karim.", "chiffre": f"{self.DEMANDE} Il y a 300 utilisateurs.", "experience": f"{self.DEMANDE} Nos clients attendent.",
                           "experience 2": f"{self.DEMANDE} Avec dix ans d'expérience, je suis prêt.", "prix": f"{self.DEMANDE} Le budget est en dinars.", "lien": f"{self.DEMANDE} Voir www.stagio.tn.",
                           "crochets": f"{self.DEMANDE} [Nom du contact]", "long": self.DEMANDE + " Je vous remercie pour votre attention." * 15}.items():
            with self.subTest(cas), self.ia(*[{"objet": "Demande", "message": MESSAGE % ajout}] * 2) as appel, self.assertLogs(plan.logger, "WARNING"):
                r = self.message(self.prestataire, "prestataire")
                self.assertEqual((r.status_code, appel.call_count), (503, 2))
                self.assertIn("pas pu être écrit", r.json()["erreur"])
