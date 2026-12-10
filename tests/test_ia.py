"""Tests du pipeline IA avec un LLM simulé (aucun appel réseau)."""
import copy
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.test import TestCase
from django.urls import reverse
from pydantic import ValidationError

from ai import coherence, pipeline, plantuml, rendu
from ai.llm import appeler_structure
from ai.pipeline import ClarificationNecessaire, PipelineError
from ai.prompts.exemples import CABINET, EXEMPLE_VAGUE, EXEMPLES
from ai.schemas import Analyse, Besoins, Diagrammes, identifiant
from Besoin_App.models import Besoin
from Chat_App import generateur, jobs
from Chat_App.groq_client import ErreurLLM
from Chat_App.models import Generation, Message
from Projet_App.models import Projet


class FauxLLM:
    """Remplace ai.llm.appeler_llm : répond selon l'étape (repérée dans le prompt système).
    Chaque étape a une liste de réponses ; la dernière est répétée si la liste est épuisée."""

    def __init__(self, analyse=None, besoins=None, diagrammes=None):
        self.reponses = {
            "ÉTAPE 1": [analyse or CABINET["analyse"]],
            "ÉTAPE 2": [besoins or CABINET["besoins"]],
            "ÉTAPE 3": [diagrammes or CABINET["diagrammes"]],
        }
        self.appels = []

    def __call__(self, messages, format_json=False):
        etape = next(k for k in self.reponses if k in messages[0]["content"])
        self.appels.append((etape, messages))
        liste = self.reponses[etape]
        donnees = liste.pop(0) if len(liste) > 1 else liste[0]
        return copy.deepcopy(donnees), "faux-modele"

    def nb(self, etape):
        return sum(1 for e, _ in self.appels if e == etape)


class ExemplesTests(TestCase):
    """Les exemples few-shot doivent respecter les schémas et la cohérence : sinon ils apprendraient de mauvaises choses."""

    def test_exemples_valides(self):
        for ex in EXEMPLES:
            analyse = Analyse.model_validate(ex["analyse"])
            besoins = Besoins.model_validate(ex["besoins"])
            diagrammes = Diagrammes.model_validate(ex["diagrammes"])
            self.assertEqual(coherence.verifier(besoins, diagrammes, [a.nom for a in analyse.acteurs], [e.nom for e in analyse.entites]), [])
            self.assertEqual(coherence.normaliser(diagrammes)[1], [])
        vague = Analyse.model_validate(EXEMPLE_VAGUE["analyse"])
        self.assertFalse(vague.suffisant)

    @skipUnless(plantuml.jar_disponible(), "plantuml.jar ou Java absent")
    def test_exemples_compilent(self):
        for ex in EXEMPLES:
            d = Diagrammes.model_validate(ex["diagrammes"])
            for code in (rendu.usecase_vers_plantuml(d.usecase, "Système"), rendu.classes_vers_plantuml(d.classes)):
                v = plantuml.verifier(code)
                self.assertTrue(v.valide and v.verifie, f"{v} \n{code}")


class SchemaTests(TestCase):
    def test_bnf_doit_etre_mesurable(self):
        donnees = copy.deepcopy(CABINET["besoins"])
        donnees["besoins_non_fonctionnels"][0]["critere_mesurable"] = "le plus rapide possible"
        with self.assertRaisesRegex(ValidationError, "valeur chiffrée"):
            Besoins.model_validate(donnees)

    def test_synonymes_categorie_et_moscow(self):
        donnees = copy.deepcopy(CABINET["besoins"])
        donnees["besoins_non_fonctionnels"][0]["categorie"] = "Sécurité"
        donnees["besoins_non_fonctionnels"][1]["categorie"] = "ergonomie"
        donnees["besoins_fonctionnels"][0]["priorite_moscow"] = "Must have"
        b = Besoins.model_validate(donnees)
        self.assertEqual(b.besoins_non_fonctionnels[0].categorie, "securite")
        self.assertEqual(b.besoins_non_fonctionnels[1].categorie, "utilisabilite")
        self.assertEqual(b.besoins_fonctionnels[0].priorite_moscow, "must")

    def test_categorie_inconnue_et_ids_en_double(self):
        donnees = copy.deepcopy(CABINET["besoins"])
        donnees["besoins_non_fonctionnels"][0]["categorie"] = "magie"
        with self.assertRaises(ValidationError):
            Besoins.model_validate(donnees)
        donnees = copy.deepcopy(CABINET["besoins"])
        donnees["besoins_fonctionnels"][1]["id"] = "BF1"
        with self.assertRaisesRegex(ValidationError, "double"):
            Besoins.model_validate(donnees)

    def test_analyse_insuffisante_exige_des_questions(self):
        with self.assertRaises(ValidationError):
            Analyse.model_validate({"domaine": "x?", "suffisant": False, "questions_clarification": []})
        with self.assertRaises(ValidationError):
            Analyse.model_validate({"domaine": "Domaine", "suffisant": True})   # aucun acteur

    def test_identifiant(self):
        self.assertEqual(identifiant("bon de commande"), "BonDeCommande")
        self.assertEqual(identifiant("Élève"), "Eleve")
        self.assertEqual(identifiant("3D"), "C3D")


class LLMStructureTests(TestCase):
    def test_relance_avec_message_d_erreur(self):
        mauvais = {"domaine": "Domaine", "suffisant": True}      # acteurs manquants
        appels = []

        def faux(messages, format_json=False):
            appels.append(messages)
            return (mauvais if len(appels) == 1 else CABINET["analyse"]), "m"

        with patch("ai.llm.appeler_llm", faux):
            analyse, modele = appeler_structure([{"role": "user", "content": "x"}], Analyse)
        self.assertEqual(len(appels), 2)
        self.assertIn("acteurs", appels[1][-1]["content"])       # l'erreur est renvoyée au LLM
        self.assertEqual(analyse.domaine, CABINET["analyse"]["domaine"])

    def test_echec_apres_trois_tentatives(self):
        appels = []

        def faux(messages, format_json=False):
            appels.append(1)
            return {"domaine": "Domaine", "suffisant": True}, "m"

        with patch("ai.llm.appeler_llm", faux), self.assertRaises(ValidationError):
            appeler_structure([{"role": "user", "content": "x"}], Analyse)
        self.assertEqual(len(appels), 3)


class CoherenceTests(TestCase):
    def setUp(self):
        self.besoins = Besoins.model_validate(CABINET["besoins"])

    def test_bf_non_couvert_et_acteur_inconnu(self):
        d = copy.deepcopy(CABINET["diagrammes"])
        d["usecase"]["cas"][3]["besoins"] = []                    # BF4 plus couvert
        d["usecase"]["cas"][0]["acteurs"].append("Alien")         # acteur hors périmètre
        problemes = coherence.verifier(self.besoins, Diagrammes.model_validate(d))
        self.assertTrue(any("BF4" in p for p in problemes))
        self.assertTrue(any("Alien" in p for p in problemes))

    def test_entite_sans_classe(self):
        problemes = coherence.verifier(self.besoins, Diagrammes.model_validate(CABINET["diagrammes"]), (), ["Rendez-vous", "Ordonnance"])
        self.assertEqual(len([p for p in problemes if "Ordonnance" in p]), 1)      # Rendez-vous = RendezVous : OK

    def test_classe_orpheline_doublon_et_relation_inconnue(self):
        d = copy.deepcopy(CABINET["diagrammes"])
        d["classes"]["classes"].append({"nom": "Facture"})                # orpheline
        d["classes"]["classes"].append({"nom": "patient"})                # doublon de Patient (même identifiant)
        d["classes"]["relations"].append({"de": "Patient", "vers": "Fantome", "type": "association"})
        diag, corrections = coherence.normaliser(Diagrammes.model_validate(d))
        self.assertEqual(len(corrections), 2)
        self.assertEqual([c.nom for c in diag.classes.classes].count("patient"), 0)
        problemes = coherence.verifier(self.besoins, diag)
        self.assertEqual([p for p in problemes if "orpheline" in p].__len__(), 1)


    def test_classes_sans_relations_rejetees_par_le_schema(self):
        d = copy.deepcopy(CABINET["diagrammes"])
        d["classes"]["relations"] = []
        with self.assertRaisesRegex(ValueError, "aucune relation"):
            Diagrammes.model_validate(d)

    def test_trop_peu_de_relations_par_rapport_aux_classes(self):
        d = copy.deepcopy(CABINET["diagrammes"])
        nb = len(d["classes"]["classes"])
        d["classes"]["relations"] = d["classes"]["relations"][:1]            # 1 relation pour nb classes
        problemes = coherence.verifier(self.besoins, Diagrammes.model_validate(d))
        aggreges = [p for p in problemes if "relation(s) pour" in p]
        self.assertEqual(len(aggreges), 1)
        self.assertIn(f"au moins {nb - 1}", aggreges[0])
        # un diagramme correct ne déclenche rien
        self.assertFalse(any("relation(s) pour" in p for p in coherence.verifier(self.besoins, Diagrammes.model_validate(CABINET["diagrammes"]))))

    def test_relations_vers_classes_inconnues_comptent_comme_manquantes(self):
        d = copy.deepcopy(CABINET["diagrammes"])
        for r in d["classes"]["relations"][:-1]:
            r["vers"] = "ClasseInventee"                                   # supprimées par normaliser() : il n'en reste qu'une
        diag, _ = coherence.normaliser(Diagrammes.model_validate(d))
        self.assertTrue(any("relation(s) pour" in p for p in coherence.verifier(self.besoins, diag)))


class PipelineTests(TestCase):
    def lancer(self, faux, **kw):
        with patch("ai.llm.appeler_llm", faux):
            return pipeline.generer("Projet : Cabinet", "Cabinet", **kw)

    def test_succes_et_progression(self):
        faux, etapes = FauxLLM(), []
        res = self.lancer(faux, progression=lambda e, p, m: etapes.append((e, p, m)))
        self.assertEqual([e for e, _, _ in etapes], ["analyse", "besoins", "diagrammes"])
        self.assertIn("Analyse", etapes[0][2])
        self.assertTrue(res.plantuml_usecase.startswith("@startuml") and res.plantuml_classes.endswith("@enduml"))
        self.assertIn('"1" -- "0..*"', res.plantuml_classes)           # multiplicités
        self.assertIn("- id : int", res.plantuml_classes)               # attributs typés
        self.assertEqual((faux.nb("ÉTAPE 1"), faux.nb("ÉTAPE 2"), faux.nb("ÉTAPE 3")), (1, 1, 1))

    def test_diagrammes_generes_depuis_analyse_et_besoins_pas_prompt_brut(self):
        faux = FauxLLM()
        self.lancer(faux)
        etape3 = next(m for e, m in faux.appels if e == "ÉTAPE 3")
        derniere = etape3[-1]["content"]
        self.assertIn("Besoins fonctionnels", derniere)
        self.assertNotIn("Projet : Cabinet", derniere)

    def test_prompt_vague_demande_clarification(self):
        faux = FauxLLM(analyse=EXEMPLE_VAGUE["analyse"])
        with self.assertRaises(ClarificationNecessaire) as ctx:
            self.lancer(faux)
        self.assertEqual(len(ctx.exception.questions), 3)
        self.assertEqual(faux.nb("ÉTAPE 2"), 0)             # rien n'est généré

    def test_auto_correction_plantuml(self):
        faux = FauxLLM()
        verdicts = iter([plantuml.Verification(False, "Syntax Error?", 3), plantuml.Verification(True)] + [plantuml.Verification(True)] * 10)
        with patch("ai.pipeline.plantuml.verifier", lambda code: next(verdicts)):
            res = self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 2)
        dernier = [m for e, m in faux.appels if e == "ÉTAPE 3"][1][-1]["content"]
        self.assertIn("invalide", dernier)
        self.assertIn("ligne 3", dernier)                   # la ligne fautive est transmise au LLM
        self.assertEqual(res.avertissements and [a for a in res.avertissements if "Cohérence" in a], [])

    def test_trois_echecs_plantuml_leve_pipeline_error(self):
        faux = FauxLLM()
        with patch("ai.pipeline.plantuml.verifier", lambda code: plantuml.Verification(False, "boom", 2)):
            with self.assertRaisesRegex(PipelineError, "3 tentatives"):
                self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 3)

    def test_incoherence_corrigee_au_second_essai(self):
        mauvais = copy.deepcopy(CABINET["diagrammes"])
        mauvais["usecase"]["cas"][3]["besoins"] = []         # BF4 non couvert
        faux = FauxLLM()
        faux.reponses["ÉTAPE 3"] = [mauvais, CABINET["diagrammes"]]
        res = self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 2)
        self.assertEqual(res.avertissements and [a for a in res.avertissements if "Cohérence" in a], [])

    def test_classes_sans_relations_relance_la_generation_avec_ce_retour(self):
        sans_relations = copy.deepcopy(CABINET["diagrammes"])
        sans_relations["classes"]["relations"] = []
        faux = FauxLLM()
        faux.reponses["ÉTAPE 3"] = [sans_relations, CABINET["diagrammes"]]
        res = self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 2)                              # relancé avec l'erreur
        retour = [m for e, m in faux.appels if e == "ÉTAPE 3"][1][-1]["content"]
        self.assertIn("aucune relation", retour)
        self.assertIn("au moins", retour)
        self.assertGreater(res.plantuml_classes.count("--"), 0)              # le résultat final a des relations
        self.assertEqual([a for a in res.avertissements if "Cohérence" in a], [])

    def test_trop_peu_de_relations_relance_la_generation_avec_ce_retour(self):
        peu = copy.deepcopy(CABINET["diagrammes"])
        peu["classes"]["relations"] = peu["classes"]["relations"][:1]
        faux = FauxLLM()
        faux.reponses["ÉTAPE 3"] = [peu, CABINET["diagrammes"]]
        res = self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 2)
        retour = [m for e, m in faux.appels if e == "ÉTAPE 3"][1][-1]["content"]
        self.assertIn("relation(s) pour", retour)
        self.assertEqual([a for a in res.avertissements if "Cohérence" in a], [])

    def test_incoherence_persistante_devient_avertissement(self):
        mauvais = copy.deepcopy(CABINET["diagrammes"])
        mauvais["usecase"]["cas"][3]["besoins"] = []
        faux = FauxLLM(diagrammes=mauvais)
        res = self.lancer(faux)
        self.assertEqual(faux.nb("ÉTAPE 3"), 3)
        self.assertTrue(any("BF4" in a for a in res.avertissements))

    def test_erreur_api_remonte(self):
        def panne(messages, format_json=False):
            raise ErreurLLM("hors service")
        with patch("ai.llm.appeler_llm", panne), self.assertRaises(ErreurLLM):
            pipeline.generer("x", "x")


class GenerationTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.client.force_login(self.u)
        self.p = Projet.objects.create(nom="Cabinet", proprietaire=self.u)
        Message.objects.create(projet=self.p, role="user", contenu=CABINET["entree"])

    def test_enregistrement_moscow_categories_et_remplacement(self):
        Besoin.objects.create(projet=self.p, titre="Ancien IA", source="ia")
        Besoin.objects.create(projet=self.p, titre="Mon besoin manuel", source="manuel")
        with patch("ai.llm.appeler_llm", FauxLLM()):
            bilan = generateur.generer_analyse(self.p)
        self.assertFalse(bilan.secours)
        self.assertEqual(self.p.besoins.filter(source="manuel").count(), 1)
        self.assertFalse(self.p.besoins.filter(titre="Ancien IA").exists())
        bf = self.p.besoins.get(titre="Prendre un rendez-vous en ligne")
        self.assertEqual((bf.type_besoin, bf.priorite_moscow, bf.priorite), ("F", "must", "haute"))
        bnf = self.p.besoins.get(titre="Disponibilité du service")
        self.assertEqual((bnf.categorie, bnf.priorite_moscow), ("fiabilite", "should"))
        self.assertIn("Critère mesurable : disponibilité >= 99,5 % par mois", bnf.description)
        self.assertEqual(self.p.diagrammes.filter(source="ia").count(), 2)

    def test_secours_quand_pipeline_echoue(self):
        ancien = {"besoins_fonctionnels": [{"titre": "Besoin historique", "description": "d", "priorite": "haute"}],
                  "besoins_non_fonctionnels": [], "cas_utilisation": {}, "classes": {}}
        with patch("Chat_App.generateur.pipeline.generer", side_effect=PipelineError("boom")), \
                patch("Chat_App.generateur.appeler_llm", return_value=(ancien, "legacy-model")):
            bilan = generateur.generer_analyse(self.p)
        self.assertTrue(bilan.secours)
        self.assertEqual(bilan.modele, "legacy-model")
        self.assertTrue(self.p.besoins.filter(titre="Besoin historique").exists())
        self.assertEqual(self.p.diagrammes.count(), 2)

    def test_secours_quand_api_en_panne_puis_erreur_si_les_deux_echouent(self):
        with patch("Chat_App.generateur.pipeline.generer", side_effect=ErreurLLM("down")), \
                patch("Chat_App.generateur.appeler_llm", side_effect=ErreurLLM("down aussi")):
            with self.assertRaises(ErreurLLM):
                generateur.generer_analyse(self.p)

    def test_job_clarification(self):
        gen = Generation.objects.create(projet=self.p)
        with patch("ai.llm.appeler_llm", FauxLLM(analyse=EXEMPLE_VAGUE["analyse"])):
            jobs.executer_generation(gen.pk)
        gen.refresh_from_db()
        self.assertEqual(gen.statut, "clarification")
        self.assertTrue(self.p.messages.filter(role="assistant", modele="clarification", contenu__contains="Quelle est").exists())
        self.assertFalse(self.p.besoins.exists())

    def test_job_succes_progression_et_vues(self):
        gen = Generation.objects.create(projet=self.p)
        with patch("ai.llm.appeler_llm", FauxLLM()):
            jobs.executer_generation(gen.pk)
        r = self.client.get(reverse("statut_generation", args=[self.p.pk, gen.pk]))
        data = r.json()
        self.assertEqual((data["statut"], data["pourcentage"], data["secours"]), ("terminee", 100, False))
        r = self.client.get(data["suite"], follow=True)
        self.assertContains(r, "Besoins et diagrammes générés")

    def test_job_erreur_api_propre(self):
        gen = Generation.objects.create(projet=self.p)
        with patch("Chat_App.jobs.generer_analyse", side_effect=ErreurLLM("hors ligne")):
            jobs.executer_generation(gen.pk)
        gen.refresh_from_db()
        self.assertEqual(gen.statut, "erreur")
        self.assertIn("hors ligne", gen.message)

    def test_vue_asynchrone_et_garde_anti_doublon(self):
        with patch("Chat_App.views.lancer_en_arriere_plan") as lancer:
            r = self.client.post(reverse("generer", args=[self.p.pk]), {"async": "1"})
            r2 = self.client.post(reverse("generer", args=[self.p.pk]), {"async": "1"})
        self.assertEqual(r.json()["id"], r2.json()["id"])          # pas de seconde génération en parallèle
        self.assertEqual(lancer.call_count, 1)

    def test_statut_autre_utilisateur_404(self):
        gen = Generation.objects.create(projet=self.p)
        self.client.force_login(User.objects.create_user("bob", "b@x.fr", "pw12345678"))
        self.assertEqual(self.client.get(reverse("statut_generation", args=[self.p.pk, gen.pk])).status_code, 404)

    def test_vue_synchrone_clarification(self):
        with patch("ai.llm.appeler_llm", FauxLLM(analyse=EXEMPLE_VAGUE["analyse"])):
            r = self.client.post(reverse("generer", args=[self.p.pk]), follow=True)
        self.assertContains(r, "trop vague")
        self.assertContains(r, "Quelle est l")


@skipUnless(plantuml.jar_disponible(), "plantuml.jar ou Java absent")
class PlantumlJarTests(TestCase):
    def test_valide_et_invalide_avec_ligne(self):
        self.assertTrue(plantuml.verifier("@startuml\nclass A\nclass B\nA -- B\n@enduml").valide)
        v = plantuml.verifier("@startuml\nclass A {\n  - id : int\nA -- \n@enduml")
        self.assertFalse(v.valide)
        self.assertIsNotNone(v.ligne)

    def test_controle_minimal_sans_jar(self):
        with self.settings(PLANTUML_JAR="/inexistant.jar"):
            self.assertFalse(plantuml.verifier("pas du plantuml").valide)
            v = plantuml.verifier("@startuml\nclass A\n@enduml")
            self.assertTrue(v.valide and not v.verifie)


class QuotaGroqTests(TestCase):
    """429 (limite de tokens/minute) : on bascule sur le modèle suivant, puis on attend le quota si tous refusent."""

    @staticmethod
    def reponse(code, headers=None, contenu="{}"):
        import requests

        class R:
            status_code = code
            def __init__(s):
                s.headers = headers or {}
            def raise_for_status(s):
                if s.status_code >= 400:
                    err = requests.HTTPError(f"{s.status_code} error")
                    err.response = s
                    raise err
            def json(s):
                return {"choices": [{"message": {"content": contenu}}]}
        return R()

    def test_attend_le_quota_puis_reessaie(self):
        from Chat_App import groq_client
        r429 = self.reponse(429, {"x-ratelimit-reset-tokens": "1m4.5s"})
        reponses = [r429, r429, self.reponse(200, contenu='{"a": 1}')]
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["m1", "m2"]), \
                patch.object(groq_client.requests, "post", side_effect=reponses), \
                patch.object(groq_client.time, "sleep") as dormir:
            data, modele = groq_client.appeler_llm([{"role": "user", "content": "x"}], format_json=True)
        self.assertEqual((data, modele), ({"a": 1}, "m1"))
        dormir.assert_called_once_with(60)                    # 64,5 s annoncées, plafonné à 60 s

    def test_pas_d_attente_sans_limite_de_debit(self):
        from Chat_App import groq_client
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["m1", "m2"]), \
                patch.object(groq_client.requests, "post", side_effect=[self.reponse(404), self.reponse(500)]), \
                patch.object(groq_client.time, "sleep") as dormir:
            with self.assertRaises(ErreurLLM):
                groq_client.appeler_llm([{"role": "user", "content": "x"}])
        dormir.assert_not_called()
