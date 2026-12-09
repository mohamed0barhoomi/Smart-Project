"""Vitesse et robustesse de l'appel LLM : délai par appel, bascule rapide de modèle, compte à rebours du quota."""
from unittest.mock import patch

import requests
from django.conf import settings
from django.test import SimpleTestCase, TestCase

from ai import pipeline
from Chat_App import groq_client
from Chat_App.groq_client import ErreurLLM

from .test_ia import FauxLLM, QuotaGroqTests

MESSAGES = [{"role": "user", "content": "x"}]


class DelaiEtBasculeTests(TestCase):
    def test_delai_par_defaut_30_secondes(self):
        self.assertEqual(settings.GROQ_TIMEOUT, 30)

    def test_le_delai_est_transmis_a_chaque_appel(self):
        reponse = QuotaGroqTests.reponse(200, contenu='{"a": 1}')
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["m1"], GROQ_TIMEOUT=30), \
                patch.object(groq_client.requests, "post", return_value=reponse) as post:
            groq_client.appeler_llm(MESSAGES, format_json=True)
        self.assertEqual(post.call_args.kwargs["timeout"], 30)

    def test_modele_trop_lent_bascule_sur_le_suivant(self):
        """Un modèle qui dépasse le délai ne bloque pas : on passe aussitôt au suivant, sans attente."""
        ok = QuotaGroqTests.reponse(200, contenu='{"a": 1}')
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["lent", "rapide"]), \
                patch.object(groq_client.requests, "post", side_effect=[requests.Timeout("lent"), ok]) as post, \
                patch.object(groq_client.time, "sleep") as dormir:
            data, modele = groq_client.appeler_llm(MESSAGES, format_json=True)
        self.assertEqual((data, modele), ({"a": 1}, "rapide"))
        self.assertEqual([c.kwargs["json"]["model"] for c in post.call_args_list], ["lent", "rapide"])
        dormir.assert_not_called()

    def test_tous_les_modeles_expirent_message_clair(self):
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["a", "b"], GROQ_TIMEOUT=30), \
                patch.object(groq_client.requests, "post", side_effect=requests.Timeout("x")):
            with self.assertRaises(ErreurLLM) as e:
                groq_client.appeler_llm(MESSAGES)
        self.assertIn("délai dépassé (30 s)", str(e.exception))

    def test_reponse_429_bascule_immediatement_sur_le_modele_suivant(self):
        r429 = QuotaGroqTests.reponse(429, {"retry-after": "5"})
        ok = QuotaGroqTests.reponse(200, contenu='{"a": 1}')
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["m1", "m2"]), \
                patch.object(groq_client.requests, "post", side_effect=[r429, ok]), \
                patch.object(groq_client.time, "sleep") as dormir:
            _, modele = groq_client.appeler_llm(MESSAGES, format_json=True)
        self.assertEqual(modele, "m2")
        dormir.assert_not_called()

    def test_reasoning_effort_seulement_pour_gpt_oss(self):
        ok = QuotaGroqTests.reponse(200, contenu="texte")
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["openai/gpt-oss-20b", "qwen/x"], GROQ_REASONING_EFFORT="low"), \
                patch.object(groq_client.requests, "post", side_effect=[requests.Timeout("x"), ok]) as post:
            groq_client.appeler_llm(MESSAGES)
        premier, second = (c.kwargs["json"] for c in post.call_args_list)
        self.assertEqual(premier["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", second)

    def test_ordre_des_modeles_par_defaut_le_plus_rapide_d_abord(self):
        self.assertEqual(settings.GROQ_MODELS[0], "openai/gpt-oss-20b")


class CompteAReboursTests(SimpleTestCase):
    def test_signal_appele_chaque_seconde(self):
        vus = []
        groq_client.definir_signal_attente(vus.append)
        try:
            with patch.object(groq_client.time, "sleep") as dormir:
                groq_client._attendre(3)
        finally:
            groq_client.definir_signal_attente(None)
        self.assertEqual(vus, [3, 2, 1])
        self.assertEqual(dormir.call_count, 3)

    def test_sans_signal_une_seule_attente(self):
        with patch.object(groq_client.time, "sleep") as dormir:
            groq_client._attendre(7)
        dormir.assert_called_once_with(7)

    def test_le_pipeline_affiche_le_compte_a_rebours_dans_la_progression(self):
        """Quand l'API annonce une limite de débit, la barre de progression reçoit « nouvel essai dans X s »."""
        messages, deja = [], []
        faux = FauxLLM()
        original = faux.__call__

        def avec_attente(msgs, format_json=False):
            if not deja:                          # simule une attente du quota pendant le 1er appel
                deja.append(1)
                with patch.object(groq_client.time, "sleep"):
                    groq_client._attendre(2)
            return original(msgs, format_json)

        with patch("ai.llm.appeler_llm", avec_attente):
            pipeline.generer("Projet : Cabinet", "Cabinet", progression=lambda e, p, m: messages.append((e, p, m)))
        attentes = [m for _, _, m in messages if "Limite de l'API atteinte" in m]
        self.assertEqual(attentes, ["Limite de l'API atteinte, nouvel essai dans 2 s…", "Limite de l'API atteinte, nouvel essai dans 1 s…"])
        # le signal est retiré à la fin : aucune fuite vers un autre appel du même thread
        self.assertIsNone(getattr(groq_client._local, "signal", None))
