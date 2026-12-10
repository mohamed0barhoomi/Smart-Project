"""Tests de caractérisation : verrouillent le comportement existant (FEATURES_EXISTANTES.md)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.test import TestCase
from django.urls import reverse

from Besoin_App.models import Besoin
from Chat_App.models import Message
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet

CODE = "@startuml\nclass A\n@enduml"

JSON_IA = {
    "besoins_fonctionnels": [{"titre": "Emprunter un livre", "description": "d", "priorite": "haute"}],
    "besoins_non_fonctionnels": [{"titre": "Temps de réponse", "description": "d", "priorite": "zzz", "categorie": "performance"}],
    "cas_utilisation": {"acteurs": ["Membre"], "cas": [{"nom": "Emprunter", "acteurs": ["Membre"]}], "relations": []},
    "classes": {"classes": [{"nom": "Livre", "attributs": ["titre : String"], "methodes": ["emprunter()"]}], "relations": []},
}


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Biblio", proprietaire=self.u)
        self.client.force_login(self.u)


class CompteTests(TestCase):
    def test_inscription_connecte_et_redirige(self):
        r = self.client.post(reverse("inscription"), {
            "username": "carl", "email": "c@x.fr", "password1": "Tr0ub4dor&3xx", "password2": "Tr0ub4dor&3xx"})
        self.assertRedirects(r, reverse("dashboard"))   # phase 4 : l'accueil est le tableau de bord
        self.assertTrue(User.objects.filter(username="carl").exists())

    def test_email_unique(self):
        User.objects.create_user("a", "c@x.fr", "pw12345678")
        r = self.client.post(reverse("inscription"), {
            "username": "carl", "email": "c@x.fr", "password1": "Tr0ub4dor&3xx", "password2": "Tr0ub4dor&3xx"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="carl").exists())

    def test_connexion_deconnexion(self):
        User.objects.create_user("dan", "d@x.fr", "pw12345678")
        r = self.client.post(reverse("login"), {"username": "dan", "password": "pw12345678"})
        self.assertRedirects(r, reverse("dashboard"))
        r = self.client.post(reverse("logout"))
        self.assertRedirects(r, reverse("login"))

    def test_accueil_redirige_et_login_requis(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        r = self.client.get(reverse("projet_list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/compte/connexion/", r["Location"])


class ProjetTests(Base):
    def test_liste_isolee_et_recherche(self):
        Projet.objects.create(nom="Hotel", proprietaire=self.u)
        Projet.objects.create(nom="Secret", proprietaire=self.autre)
        r = self.client.get(reverse("projet_list"))
        self.assertEqual({p.nom for p in r.context["projets"]}, {"Biblio", "Hotel"})
        r = self.client.get(reverse("projet_list"), {"q": "hot"})
        self.assertEqual([p.nom for p in r.context["projets"]], ["Hotel"])

    def test_creation_redirige_vers_chat(self):
        r = self.client.post(reverse("projet_create"), {"nom": "Nouveau", "description": ""})
        p = Projet.objects.get(nom="Nouveau")
        self.assertRedirects(r, reverse("chat", args=[p.pk]))

    def test_nom_unique_et_longueur(self):
        r = self.client.post(reverse("projet_create"), {"nom": "biblio"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("projet_create"), {"nom": "ab"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Projet.objects.filter(proprietaire=self.u).count(), 1)

    def test_apercu_compteurs(self):
        Besoin.objects.create(projet=self.p, type_besoin="F", titre="Titre BF")
        Besoin.objects.create(projet=self.p, type_besoin="NF", titre="Titre NF", categorie="securite")
        r = self.client.get(reverse("projet_detail", args=[self.p.pk]))
        self.assertEqual((r.context["nb_bf"], r.context["nb_bnf"]), (1, 1))

    def test_modification_suppression(self):
        self.client.post(reverse("projet_update", args=[self.p.pk]), {"nom": "Renomme"})
        self.p.refresh_from_db()
        self.assertEqual(self.p.nom, "Renomme")
        self.assertEqual(self.client.get(reverse("projet_delete", args=[self.p.pk])).status_code, 200)
        self.client.post(reverse("projet_delete", args=[self.p.pk]))
        self.assertFalse(Projet.objects.filter(pk=self.p.pk).exists())

    def test_projet_autrui_404(self):
        p = Projet.objects.create(nom="Secret", proprietaire=self.autre)
        for name in ("projet_detail", "projet_update", "projet_delete", "chat", "besoin_list", "diagramme_list"):
            self.assertEqual(self.client.get(reverse(name, args=[p.pk])).status_code, 404, name)


class BesoinTests(Base):
    def url(self, name, *a):
        return reverse(name, args=[self.p.pk, *a])

    def test_codes_et_filtre(self):
        a = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Premier BF")
        b = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Second BF")
        c = Besoin.objects.create(projet=self.p, type_besoin="NF", titre="Premier NF", categorie="securite")
        self.assertEqual((a.code, b.code, c.code), ("BF-01", "BF-02", "BNF-01"))
        r = self.client.get(self.url("besoin_list"), {"type": "NF"})
        self.assertEqual(list(r.context["besoins"]), [c])
        self.assertEqual((r.context["nb_total"], r.context["nb_f"], r.context["nb_nf"]), (3, 2, 1))

    def test_creation_validation(self):
        r = self.client.post(self.url("besoin_create"), {"type_besoin": "NF", "titre": "Titre ok", "priorite": "haute", "categorie": ""})
        self.assertEqual(r.status_code, 200)       # catégorie requise pour NF
        r = self.client.post(self.url("besoin_create"), {"type_besoin": "F", "titre": "abc", "priorite": "haute"})
        self.assertEqual(r.status_code, 200)       # titre trop court
        r = self.client.post(self.url("besoin_create"), {"type_besoin": "F", "titre": "Titre ok", "priorite": "haute", "categorie": "securite"})
        self.assertRedirects(r, self.url("besoin_list"))
        b = Besoin.objects.get()
        self.assertEqual((b.categorie, b.source), ("", "manuel"))

    def test_preremplissage_type(self):
        r = self.client.get(self.url("besoin_create"), {"type": "NF"})
        self.assertEqual(r.context["form"].initial["type_besoin"], "NF")

    def test_detail_modif_suppr(self):
        b = Besoin.objects.create(projet=self.p, titre="Titre ok")
        self.assertEqual(self.client.get(self.url("besoin_detail", b.pk)).status_code, 200)
        self.client.post(self.url("besoin_update", b.pk), {"type_besoin": "F", "titre": "Modifié ok", "priorite": "basse"})
        b.refresh_from_db()
        self.assertEqual(b.titre, "Modifié ok")
        self.client.post(self.url("besoin_delete", b.pk))
        self.assertFalse(Besoin.objects.exists())


class DiagrammeTests(Base):
    def url(self, name, *a):
        return reverse(name, args=[self.p.pk, *a])

    def test_creation_modeles_et_validation(self):
        r = self.client.get(self.url("diagramme_create"), {"type": "classe"})
        self.assertIn("class Utilisateur", r.context["form"].initial["code_plantuml"])
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Mon diag", "code_plantuml": "class A"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Mon diag", "code_plantuml": CODE})
        d = Diagramme.objects.get()
        self.assertRedirects(r, self.url("diagramme_detail", d.pk))
        self.assertEqual(d.source, "manuel")

    def test_detail_image_url_modif_suppr(self):
        d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Diag", code_plantuml=CODE)
        self.assertTrue(d.image_url.endswith(CODE.encode().hex()))
        r = self.client.get(self.url("diagramme_detail", d.pk))
        self.assertContains(r, "plantuml.com")
        self.client.post(self.url("diagramme_update", d.pk), {"type_diagramme": "classe", "titre": "Nouveau", "code_plantuml": CODE})
        d.refresh_from_db()
        self.assertEqual(d.titre, "Nouveau")
        self.client.post(self.url("diagramme_delete", d.pk))
        self.assertFalse(Diagramme.objects.exists())


class ChatTests(Base):
    @patch("Chat_App.views.repondre_au_chat", return_value=("Bonjour", "modele-x"))
    def test_message_et_reponse(self, _):
        r = self.client.post(reverse("chat", args=[self.p.pk]), {"contenu": "Une biblio"})
        self.assertRedirects(r, reverse("chat", args=[self.p.pk]))
        self.assertEqual(list(Message.objects.values_list("role", "modele")), [("user", ""), ("assistant", "modele-x")])

    def test_message_vide_et_cle_absente(self):
        self.client.post(reverse("chat", args=[self.p.pk]), {"contenu": "  "})
        self.assertFalse(Message.objects.exists())
        with self.settings(GROQ_API_KEY=""):
            r = self.client.post(reverse("chat", args=[self.p.pk]), {"contenu": "hello"}, follow=True)
        self.assertContains(r, "GROQ_API_KEY")

    def test_generer_sans_message(self):
        r = self.client.post(reverse("generer", args=[self.p.pk]), follow=True)
        self.assertContains(r, "Décrivez d")

    def test_generer_remplace_ia_garde_manuel(self):
        Message.objects.create(projet=self.p, role="user", contenu="Une biblio")
        Besoin.objects.create(projet=self.p, titre="Ancien IA", source="ia")
        Besoin.objects.create(projet=self.p, titre="Mon besoin", source="manuel")
        with patch("Chat_App.generateur.appeler_llm", return_value=(JSON_IA, "m")):
            r = self.client.post(reverse("generer", args=[self.p.pk]))
        self.assertRedirects(r, reverse("projet_detail", args=[self.p.pk]))
        self.assertEqual(set(self.p.besoins.values_list("titre", flat=True)), {"Mon besoin", "Emprunter un livre", "Temps de réponse"})
        self.assertEqual(self.p.besoins.get(titre="Temps de réponse").priorite, "moyenne")  # priorité invalide -> défaut
        self.assertEqual(self.p.diagrammes.filter(source="ia").count(), 2)
        for d in self.p.diagrammes.all():
            self.assertTrue(d.code_plantuml.startswith("@startuml") and d.code_plantuml.endswith("@enduml"))

    def test_vider(self):
        Message.objects.create(projet=self.p, role="user", contenu="x")
        self.client.post(reverse("vider_chat", args=[self.p.pk]))
        self.assertFalse(Message.objects.exists())

    def test_fallback_groq(self):
        from Chat_App import groq_client
        import requests
        ok = type("R", (), {"status_code": 200, "raise_for_status": lambda s: None, "json": lambda s: {"choices": [{"message": {"content": "ok"}}]}})()
        with self.settings(GROQ_API_KEY="k", GROQ_MODELS=["m1", "m2"]), \
                patch.object(groq_client.requests, "post", side_effect=[requests.RequestException("x"), ok]):
            self.assertEqual(groq_client.appeler_llm([{"role": "user", "content": "x"}]), ("ok", "m2"))
