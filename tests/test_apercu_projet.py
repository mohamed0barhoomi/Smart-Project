"""Page « Aperçu » d'un projet : tableau de bord (chiffres, répartitions, couverture, derniers besoins, diagrammes, infos)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ai import modele_diagramme as md
from Besoin_App.models import Besoin
from Chat_App.models import Generation, Message
from Diagramme_App.models import Diagramme
from Projet_App import apercu
from Projet_App.models import Projet

USECASE = """@startuml
actor Client
rectangle "Hôtel" {
  usecase "Réserver une chambre" as UC1
  usecase "Annuler une réservation" as UC2
}
Client --> UC1
Client --> UC2
@enduml"""


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Hôtel", description="Gestion hôtelière", proprietaire=self.u)
        self.client.force_login(self.u)

    def url(self, projet=None):
        return reverse("projet_detail", args=[(projet or self.p).pk])

    def besoin(self, titre, type_besoin="F", **kw):
        return Besoin.objects.create(projet=kw.pop("projet", self.p), type_besoin=type_besoin, titre=titre, **kw)


class ProjetVideTests(Base):
    def test_etat_vide_avec_appel_a_l_action(self):
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Commencer dans le chat")
        self.assertContains(r, "Ce projet est vide")
        self.assertTrue(r.context["vide"])
        self.assertEqual((r.context["nb_bf"], r.context["nb_bnf"], r.context["nb_diagrammes"], r.context["nb_messages"]), (0, 0, 0, 0))
        for absent in ("Couverture des besoins", "Besoins par priorité MoSCoW", "Derniers besoins modifiés"):
            self.assertNotContains(r, absent)
        self.assertContains(r, "Générer avec l")                                   # action principale

    def test_projet_avec_messages_seulement_reste_en_etat_vide_et_compte_les_messages(self):
        Message.objects.create(projet=self.p, role="user", contenu="Bonjour")
        r = self.client.get(self.url())
        self.assertEqual(r.context["nb_messages"], 1)
        self.assertContains(r, "Commencer dans le chat")


class ProjetRempliTests(Base):
    def setUp(self):
        super().setUp()
        self.b1 = self.besoin("Réserver une chambre en ligne", priorite_moscow="must")
        self.b2 = self.besoin("Annuler une réservation", priorite_moscow="must")
        self.b3 = self.besoin("Imprimer les étiquettes de bagages", priorite_moscow="could")
        self.n1 = self.besoin("Temps de réponse inférieur à 2 s", "NF", categorie="performance", priorite_moscow="should")
        self.n2 = self.besoin("Mots de passe chiffrés", "NF", categorie="securite")
        self.n3 = self.besoin("Chiffrement des échanges", "NF", categorie="securite")
        Diagramme.objects.create(projet=self.p, type_diagramme="usecase", titre="Cas d'utilisation", code_plantuml=USECASE, source="ia")
        Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Classes", code_plantuml="@startuml\nclass A\n@enduml")
        Message.objects.create(projet=self.p, role="user", contenu="Un hôtel")
        Generation.objects.create(projet=self.p, statut="terminee", modele="openai/gpt-oss-20b")

    def test_chiffres_cles_cliquables(self):
        r = self.client.get(self.url())
        self.assertEqual((r.context["nb_bf"], r.context["nb_bnf"], r.context["nb_diagrammes"], r.context["nb_messages"]), (3, 3, 2, 1))
        for lien in (reverse("besoin_list", args=[self.p.pk]) + "?type=F", reverse("besoin_list", args=[self.p.pk]) + "?type=NF",
                     reverse("diagramme_list", args=[self.p.pk]), reverse("chat", args=[self.p.pk])):
            self.assertContains(r, f'href="{lien}" class="card stat"')

    def test_repartitions_moscow_et_categories_iso(self):
        r = self.client.get(self.url())
        moscow = {m["code"]: m["n"] for m in r.context["moscow"]}
        self.assertEqual(moscow, {"must": 2, "should": 1, "could": 1, "aucun": 2})
        self.assertEqual([m["code"] for m in r.context["moscow"]], ["must", "should", "could", "aucun"])          # ordre MoSCoW
        cats = {c["code"]: (c["n"], c["pct"]) for c in r.context["categories"]}
        self.assertEqual(cats, {"securite": (2, 100), "performance": (1, 50)})
        self.assertContains(r, "ISO 25010")
        self.assertContains(r, "badge-cat-securite")

    def test_couverture_par_les_cas_d_utilisation(self):
        r = self.client.get(self.url())
        c = r.context["couverture"]
        self.assertEqual((c["total"], c["couverts"], c["pct"], c["nb_cas"]), (3, 2, 67, 2))
        self.assertEqual([b["code"] for b in c["non_couverts"]], ["BF-03"])
        self.assertContains(r, "2/3")
        self.assertContains(r, "Imprimer les étiquettes de bagages")
        self.assertContains(r, "Estimation")

    def test_couverture_par_reference_explicite_au_code(self):
        self.besoin("Éditer un récapitulatif")
        Diagramme.objects.filter(projet=self.p, type_diagramme="usecase").update(
            code_plantuml=USECASE.replace('"Annuler une réservation"', '"Voir BF-04"'), modele=None)
        c = self.client.get(self.url()).context["couverture"]
        self.assertNotIn("BF-04", {b["code"] for b in c["non_couverts"]})

    def test_couverture_utilise_le_modele_visuel(self):
        modele = md.depuis_plantuml(USECASE, "usecase")
        Diagramme.objects.filter(projet=self.p, type_diagramme="usecase").update(code_plantuml="@startuml\n@enduml", modele=modele)
        self.assertEqual(self.client.get(self.url()).context["couverture"]["couverts"], 2)

    def test_sans_diagramme_de_cas_d_utilisation_message_explicite(self):
        Diagramme.objects.filter(type_diagramme="usecase").delete()
        r = self.client.get(self.url())
        self.assertIsNone(r.context["couverture"])
        self.assertContains(r, "Aucun diagramme de cas d")

    def test_beaucoup_de_non_couverts_sont_limites(self):
        for i in range(12):
            self.besoin(f"Fonction inconnue numéro {i}")
        c = self.client.get(self.url()).context["couverture"]
        self.assertEqual(len(c["non_couverts"]), apercu.MAX_NON_COUVERTS)
        self.assertEqual(c["autres"], 13 - apercu.MAX_NON_COUVERTS)

    def test_cinq_derniers_besoins_modifies_avec_leur_code(self):
        for i, b in enumerate((self.b1, self.b2, self.b3, self.n1, self.n2, self.n3)):
            Besoin.objects.filter(pk=b.pk).update(updated_at=timezone.now() - timedelta(days=10 - i))
        derniers = self.client.get(self.url()).context["derniers_besoins"]
        self.assertEqual([b.pk for b in derniers], [self.n3.pk, self.n2.pk, self.n1.pk, self.b3.pk, self.b2.pk])
        self.assertEqual([b.code_calcule for b in derniers], ["BNF-03", "BNF-02", "BNF-01", "BF-03", "BF-02"])
        self.assertEqual([b.code_calcule for b in derniers], [b.code for b in derniers])                         # identique au code officiel

    def test_vignettes_cliquables_vers_l_editeur(self):
        r = self.client.get(self.url())
        d = Diagramme.objects.filter(projet=self.p).first()
        self.assertContains(r, f'href="{reverse("diagramme_update", args=[self.p.pk, d.pk])}" class="diagram-thumb"')
        self.assertContains(r, "data-src=")

    def test_informations_et_derniere_generation(self):
        r = self.client.get(self.url())
        self.assertContains(r, "Créé le")
        self.assertContains(r, "Dernière génération IA")
        self.assertContains(r, "openai/gpt-oss-20b")
        Generation.objects.all().delete()
        self.assertContains(self.client.get(self.url()), "Jamais")

    def test_actions_rapides_dans_le_menu(self):
        html = self.client.get(self.url()).content.decode()
        menu = html[html.index('class="menu-liste"'):]
        for texte in ("Ajouter un besoin", "Nouveau diagramme de cas d", "Nouveau diagramme de classes", "Modifier le projet", "Supprimer le projet"):
            self.assertIn(texte, menu)
        self.assertIn(reverse("chat", args=[self.p.pk]), html[:html.index('class="menu-liste"')])        # « Générer avec l'IA » est l'action principale

    def test_html_equilibre_regression_div_en_trop(self):
        """Régression : un </div> en trop après l'en-tête sortait tout le contenu de la zone principale."""
        html = self.client.get(self.url()).content.decode()
        main = html[html.index('<main class="main"'):html.index("</main>")]
        self.assertEqual(main.count("<div"), main.count("</div>"))

    def test_nombre_de_requetes_constant(self):
        """Pas de requête par élément : 3 besoins ou 63 besoins, même nombre de requêtes pour calculer l'aperçu."""
        with CaptureQueriesContext(connection) as petit:
            apercu.calculer(self.p)
        for i in range(60):
            self.besoin(f"Besoin supplémentaire {i}", "NF" if i % 2 else "F", categorie="performance" if i % 2 else "", priorite_moscow="must")
        with CaptureQueriesContext(connection) as grand:
            apercu.calculer(self.p)
        self.assertEqual(len(petit), len(grand))
        self.assertLessEqual(len(grand), 10)

    def test_clair_sombre_et_mobile_sans_style_en_ligne_de_couleur(self):
        html = self.client.get(self.url()).content.decode()
        self.assertNotRegex(html, r'style="[^"]*(color|background)\s*:\s*#')                                      # couleurs via variables CSS uniquement


class IsolationTests(Base):
    def test_donnees_d_un_autre_utilisateur_jamais_visibles(self):
        bob = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        autre = Projet.objects.create(nom="Secret", proprietaire=bob)
        Besoin.objects.create(projet=autre, titre="Besoin confidentiel", priorite_moscow="must")
        Diagramme.objects.create(projet=autre, type_diagramme="usecase", titre="Diagramme confidentiel", code_plantuml=USECASE)
        self.besoin("Mon besoin")
        r = self.client.get(self.url())
        self.assertNotContains(r, "confidentiel")
        self.assertEqual(r.context["nb_bf"], 1)
        self.assertEqual(r.context["nb_diagrammes"], 0)
        self.assertEqual(self.client.get(self.url(autre)).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url()).status_code, 302)

    def test_les_calculs_sont_limites_au_projet(self):
        autre = Projet.objects.create(nom="Autre", proprietaire=self.u)
        self.besoin("Réserver une chambre")
        self.besoin("Réserver une chambre", projet=autre)
        self.besoin("NF autre projet", "NF", categorie="securite", projet=autre)
        Diagramme.objects.create(projet=autre, type_diagramme="usecase", titre="UC", code_plantuml=USECASE)
        r = self.client.get(self.url())
        self.assertEqual(r.context["nb_bf"], 1)
        self.assertEqual(r.context["categories"], [])
        self.assertIsNone(r.context["couverture"])                    # le diagramme de l'autre projet ne compte pas
        self.assertTrue(r.context["pas_de_cas"])
