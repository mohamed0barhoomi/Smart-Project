"""Chat : réponses structurées (questions tant que la description est incomplète, « prêt à générer » ensuite)
et dictée vocale (transcription Whisper via Groq)."""
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from Chat_App.generateur import analyser_reponse_chat, repondre_au_chat
from Chat_App.groq_client import ErreurLLM
from Chat_App.models import Message
from Chat_App.transcription import nettoyer_transcription, transcrire_audio
from Projet_App.models import Projet

COUVERT = {"objectif": True, "acteurs": True, "fonctionnalites": True, "donnees": True, "contraintes": False}


class ReponseChatTests(TestCase):
    def test_incomplet_pose_les_questions(self):
        texte, meta = analyser_reponse_chat({
            "compris": "Une application de bibliothèque.", "pret": False,
            "couverture": {"objectif": True}, "questions": ["Qui utilise l'application ?", "Quelles données ?"]})
        self.assertFalse(meta["pret"])
        self.assertIn("j'ai besoin de quelques précisions", texte)
        self.assertIn("1. Qui utilise l'application ?", texte)
        self.assertIn("2. Quelles données ?", texte)

    def test_pret_dit_qu_on_peut_generer_et_propose_des_details(self):
        texte, meta = analyser_reponse_chat({"compris": "Bibliothèque.", "pret": True, "couverture": COUVERT,
                                             "questions": ["Combien d'emprunts au maximum ?"]})
        self.assertTrue(meta["pret"])
        self.assertIn("vous pouvez cliquer sur « Générer »", texte)
        self.assertIn("Pour des résultats plus précis", texte)

    def test_pret_refuse_si_un_element_essentiel_manque(self):
        couverture = dict(COUVERT, donnees=False)
        texte, meta = analyser_reponse_chat({"compris": "x", "pret": True, "couverture": couverture, "questions": ["Quelles données ?"]})
        self.assertFalse(meta["pret"])
        self.assertNotIn("Générer", texte)

    def test_booleens_tolerants_et_trois_questions_max(self):
        _, meta = analyser_reponse_chat({"compris": "x", "pret": "true",
                                         "couverture": {k: "oui" for k in COUVERT}, "questions": ["a", "b", "c", "d"]})
        self.assertTrue(meta["pret"])
        self.assertEqual(len(meta["questions"]), 3)

    def test_reponse_vide_rejetee(self):
        with self.assertRaises(ValueError):
            analyser_reponse_chat({"pret": False})


@override_settings(GROQ_API_KEY="cle-test")
class RepondreAuChatTests(TestCase):
    def setUp(self):
        u = get_user_model().objects.create_user("lea", "lea@gmail.com", "MotDePasse!123")
        self.p = Projet.objects.create(nom="Biblio", proprietaire=u)
        Message.objects.create(projet=self.p, role="user", contenu="Une bibliothèque")

    def test_reponse_structuree(self):
        donnees = {"compris": "Bibliothèque.", "pret": False, "couverture": {}, "questions": ["Qui ?"]}
        with patch("Chat_App.generateur.appeler_llm", return_value=(donnees, "m1")) as llm:
            texte, modele, meta = repondre_au_chat(self.p)
        self.assertEqual(modele, "m1")
        self.assertEqual(meta["questions"], ["Qui ?"])
        self.assertTrue(llm.call_args.kwargs.get("format_json"))

    def test_repli_en_texte_libre(self):
        reponses = [ErreurLLM("JSON invalide"), ("Bonjour, qui va utiliser l'application ?", "m2")]
        with patch("Chat_App.generateur.appeler_llm", side_effect=reponses):
            texte, modele, meta = repondre_au_chat(self.p)
        self.assertEqual((texte, modele, meta), ("Bonjour, qui va utiliser l'application ?", "m2", None))


class VueChatTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("lea", "lea@gmail.com", "MotDePasse!123")
        self.p = Projet.objects.create(nom="Biblio", proprietaire=self.user)
        self.client.force_login(self.user)

    def test_message_dicte_et_etat_pret(self):
        meta = {"pret": True, "couverture": COUVERT, "questions": []}
        with patch("Chat_App.views.repondre_au_chat", return_value=("Vous pouvez générer.", "m", meta)):
            self.client.post(reverse("chat", args=[self.p.pk]), {"contenu": "Une bibliothèque", "dicte": "1"})
        self.assertTrue(Message.objects.get(role="user").dicte)
        self.assertEqual(Message.objects.get(role="assistant").meta["pret"], True)
        r = self.client.get(reverse("chat", args=[self.p.pk]))
        self.assertContains(r, "prêt à générer")
        self.assertContains(r, "btn-pret")
        self.assertContains(r, 'class="est-ok"')
        self.assertContains(r, "dictee-bouton")

    def test_transcription(self):
        audio = SimpleUploadedFile("dictee.webm", b"\x1aE\xdf\xa3" * 50, content_type="audio/webm;codecs=opus")
        with patch("Chat_App.views.transcrire_audio", return_value=("Une application de bibliothèque.", "whisper-large-v3-turbo")):
            r = self.client.post(reverse("transcrire", args=[self.p.pk]), {"audio": audio})
        self.assertEqual(r.json(), {"texte": "Une application de bibliothèque.", "modele": "whisper-large-v3-turbo"})

    def test_transcription_controles(self):
        url = reverse("transcrire", args=[self.p.pk])
        self.assertEqual(self.client.post(url).status_code, 400)
        texte = SimpleUploadedFile("a.txt", b"bonjour", content_type="text/plain")
        self.assertEqual(self.client.post(url, {"audio": texte}).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        autre = get_user_model().objects.create_user("bob", "bob@gmail.com", "MotDePasse!123")
        p2 = Projet.objects.create(nom="Secret", proprietaire=autre)
        audio = SimpleUploadedFile("d.webm", b"xx", content_type="audio/webm")
        self.assertEqual(self.client.post(reverse("transcrire", args=[p2.pk]), {"audio": audio}).status_code, 404)

    def test_transcription_erreur_groq(self):
        audio = SimpleUploadedFile("d.webm", b"xx", content_type="audio/webm")
        with patch("Chat_App.views.transcrire_audio", side_effect=ErreurLLM("quota")):
            r = self.client.post(reverse("transcrire", args=[self.p.pk]), {"audio": audio})
        self.assertEqual(r.status_code, 502)


@override_settings(GROQ_API_KEY="cle-test", GROQ_STT_MODELS=["whisper-large-v3-turbo", "whisper-large-v3"], STT_LANGUE="fr")
class WhisperTests(TestCase):
    def test_repli_sur_le_second_modele_et_parametres(self):
        ok = MagicMock(status_code=200)
        ok.json.return_value = {"text": " Une plateforme de covoiturage. "}
        panne = requests.ConnectionError("réseau")
        fichier = SimpleUploadedFile("d.webm", b"xx", content_type="audio/webm")
        with patch("Chat_App.transcription.requests.post", side_effect=[panne, ok]) as post:
            texte, modele = transcrire_audio(fichier, "d.webm", "audio/webm", "Projet « Covoit ».")
        self.assertEqual((texte, modele), ("Une plateforme de covoiturage.", "whisper-large-v3"))
        donnees = post.call_args.kwargs["data"]
        self.assertEqual((donnees["language"], donnees["prompt"], donnees["temperature"]), ("fr", "Projet « Covoit ».", "0"))

    def test_phrases_fantomes_supprimees(self):
        self.assertEqual(nettoyer_transcription("Sous-titres réalisés par la communauté d'Amara.org"), "")
        self.assertEqual(nettoyer_transcription("  Un  livre   emprunté. "), "Un livre emprunté.")

    @override_settings(GROQ_API_KEY="")
    def test_sans_cle(self):
        with self.assertRaises(ErreurLLM):
            transcrire_audio(SimpleUploadedFile("d.webm", b"x"), "d.webm", "audio/webm")
