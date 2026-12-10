"""Phase 4 : tableau de bord, édition inline des besoins, câblage UI (modale de suppression, thème, accessibilité)."""
import json

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.test import TestCase
from django.urls import reverse

from Besoin_App.models import Besoin
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Biblio", proprietaire=self.u)
        self.f = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Emprunter un livre", priorite="haute")
        self.nf = Besoin.objects.create(projet=self.p, type_besoin="NF", titre="Temps de réponse court",
                                        categorie="performance")
        self.client.force_login(self.u)

    def inline(self, besoin, champ, valeur, client=None):
        url = reverse("besoin_inline", args=[self.p.pk, besoin.pk])
        return (client or self.client).post(url, json.dumps({"champ": champ, "valeur": valeur}),
                                            content_type="application/json")


class DashboardTests(Base):
    def test_login_requis(self):
        self.client.logout()
        r = self.client.get(reverse("dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/compte/connexion/", r["Location"])

    def test_accueil_redirige_vers_tableau_de_bord(self):
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))

    def test_statistiques_et_projets_recents(self):
        Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Classes", code_plantuml="@startuml\n@enduml")
        autre = Projet.objects.create(nom="Secret", proprietaire=self.autre)
        Besoin.objects.create(projet=autre, titre="Besoin de bob", type_besoin="F")
        r = self.client.get(reverse("dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["stats"], {"projets": 1, "diagrammes": 1, "bf": 1, "bnf": 1})
        self.assertContains(r, "Biblio")
        self.assertNotContains(r, "Secret")
        self.assertEqual(r.context["categories"][0]["code"], "performance")

    def test_etat_vide_avec_appel_a_action(self):
        Projet.objects.all().delete()
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "Créer mon premier projet")


class EditionInlineTests(Base):
    def test_modifie_la_priorite(self):
        r = self.inline(self.f, "priorite", "basse")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertIn("priority-basse", r.json()["html"])
        self.f.refresh_from_db()
        self.assertEqual(self.f.priorite, "basse")

    def test_modifie_moscow_et_categorie(self):
        self.assertEqual(self.inline(self.f, "priorite_moscow", "must").status_code, 200)
        self.assertEqual(self.inline(self.nf, "categorie", "securite").status_code, 200)
        self.f.refresh_from_db(); self.nf.refresh_from_db()
        self.assertEqual((self.f.priorite_moscow, self.nf.categorie), ("must", "securite"))

    def test_modifie_le_titre(self):
        r = self.inline(self.f, "titre", "  Emprunter un ouvrage  ")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["valeur"], "Emprunter un ouvrage")
        self.f.refresh_from_db()
        self.assertEqual(self.f.titre, "Emprunter un ouvrage")

    def test_le_titre_est_modifiable_sur_place_dans_la_liste(self):
        r = self.client.get(reverse("besoin_list", args=[self.p.pk]))
        self.assertContains(r, 'data-champ="titre"', count=4)       # 2 besoins x (tableau + cartes)
        self.assertContains(r, 'aria-label="Modifier le titre de BF-01"')

    def test_validation_du_titre(self):
        r = self.inline(self.f, "titre", "ab")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])
        self.assertIn("5 caractères", r.json()["erreur"])
        self.f.refresh_from_db()
        self.assertEqual(self.f.titre, "Emprunter un livre")

    def test_valeur_de_choix_invalide(self):
        self.assertEqual(self.inline(self.f, "priorite", "urgentissime").status_code, 400)

    def test_regles_de_categorie(self):
        self.assertEqual(self.inline(self.nf, "categorie", "").status_code, 400)     # BNF : catégorie obligatoire
        self.assertEqual(self.inline(self.f, "categorie", "securite").status_code, 400)  # BF : pas de catégorie

    def test_champ_non_modifiable_ou_requete_invalide(self):
        self.assertEqual(self.inline(self.f, "projet", "1").status_code, 400)
        url = reverse("besoin_inline", args=[self.p.pk, self.f.pk])
        self.assertEqual(self.client.post(url, "pas du json", content_type="application/json").status_code, 400)

    def test_get_interdit_et_login_requis(self):
        url = reverse("besoin_inline", args=[self.p.pk, self.f.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.inline(self.f, "priorite", "basse").status_code, 302)

    def test_isolation_entre_utilisateurs(self):
        self.client.force_login(self.autre)
        self.assertEqual(self.inline(self.f, "priorite", "basse").status_code, 404)
        self.f.refresh_from_db()
        self.assertEqual(self.f.priorite, "haute")


class PagesUiTests(Base):
    def test_liste_des_besoins_vue_tableau_cartes_et_badges(self):
        self.nf.priorite_moscow = "should"; self.nf.save()
        r = self.client.get(reverse("besoin_list", args=[self.p.pk]))
        self.assertContains(r, 'data-vue="tableau"')
        self.assertContains(r, 'data-vue="cartes"')
        self.assertContains(r, "badge-cat-performance")
        self.assertContains(r, "badge-moscow-should")
        self.assertContains(r, "priority-haute")
        self.assertContains(r, reverse("besoin_inline", args=[self.p.pk, self.f.pk]))

    def test_suppression_via_modale_avec_repli_sans_javascript(self):
        r = self.client.get(reverse("besoin_list", args=[self.p.pk]))
        url = reverse("besoin_delete", args=[self.p.pk, self.f.pk])
        self.assertContains(r, f'href="{url}"')                 # repli : page de confirmation classique
        self.assertContains(r, f'data-supprimer="{url}"')       # avec JS : modale puis POST
        self.assertContains(r, "modale-confirmation")
        # la page de confirmation sans JS fonctionne toujours
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url)
        self.assertFalse(Besoin.objects.filter(pk=self.f.pk).exists())

    def test_projets_diagrammes_et_chat_ont_une_confirmation(self):
        d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Classes", code_plantuml="@startuml\n@enduml")
        self.assertContains(self.client.get(reverse("projet_list")), "data-supprimer")
        self.assertContains(self.client.get(reverse("projet_detail", args=[self.p.pk])), "data-supprimer")
        self.assertContains(self.client.get(reverse("diagramme_list", args=[self.p.pk])), reverse("diagramme_delete", args=[self.p.pk, d.pk]))
        self.assertContains(self.client.get(reverse("diagramme_detail", args=[self.p.pk, d.pk])), "data-supprimer")

    def test_structure_commune_accessibilite_et_theme(self):
        r = self.client.get(reverse("projet_list"))
        for attendu in ('class="skip-link"', 'id="contenu"', 'id="btn-theme"', 'id="btn-replier"', 'aria-label="Fil d\'Ariane"',
                        'id="toasts"', "sp-theme", 'role="search"', 'aria-current="page"'):
            self.assertContains(r, attendu)

    def test_plus_de_barre_de_recherche_globale_dans_l_en_tete(self):
        """La barre « Rechercher dans tous les projets… » n'existe plus ; la page /recherche/ et la palette Ctrl+K restent."""
        for url in (reverse("dashboard"), reverse("projet_list"), reverse("projet_detail", args=[self.p.pk]), reverse("besoin_list", args=[self.p.pk]),
                    reverse("diagramme_list", args=[self.p.pk]), reverse("recherche")):
            r = self.client.get(url)
            self.assertNotContains(r, "topbar-recherche", msg_prefix=url)
            self.assertNotContains(r, "Rechercher dans tous les projets", msg_prefix=url)
            self.assertNotContains(r, "sidebar-search", msg_prefix=url)
            self.assertContains(r, 'id="palette-donnees"', msg_prefix=url)             # la palette de commandes reste disponible
        self.assertEqual(self.client.get(reverse("recherche"), {"q": "a"}).status_code, 200)

    def test_theme_dans_le_menu_lateral_et_en_tete_reduit_au_mobile(self):
        html = self.client.get(reverse("projet_list")).content.decode()
        pied = html[html.index('class="sidebar-footer"'):html.index("</aside>")]
        self.assertIn('id="btn-theme"', pied)                                    # à côté de l'utilisateur
        self.assertEqual(html.count('id="btn-theme"'), 1)
        self.assertIn("topbar-mobile", html)                                      # en-tête minimal (bouton menu) pour le mobile

    def test_messages_flash_conserves_dans_le_html(self):
        r = self.client.post(reverse("projet_create"), {"nom": "Nouveau projet", "description": ""}, follow=True)
        self.assertContains(r, 'id="flash-messages"')
        self.assertContains(r, "Projet créé")

    def test_toutes_les_pages_repondent(self):
        d = Diagramme.objects.create(projet=self.p, type_diagramme="usecase", titre="Cas", code_plantuml="@startuml\n@enduml")
        urls = [reverse("dashboard"), reverse("projet_list"), reverse("projet_create"), reverse("projet_detail", args=[self.p.pk]),
                reverse("projet_update", args=[self.p.pk]), reverse("projet_delete", args=[self.p.pk]), reverse("recherche") + "?q=a",
                reverse("chat", args=[self.p.pk]), reverse("besoin_list", args=[self.p.pk]), reverse("besoin_create", args=[self.p.pk]),
                reverse("besoin_detail", args=[self.p.pk, self.f.pk]), reverse("besoin_update", args=[self.p.pk, self.f.pk]),
                reverse("diagramme_list", args=[self.p.pk]), reverse("diagramme_detail", args=[self.p.pk, d.pk]),
                reverse("diagramme_create", args=[self.p.pk]), reverse("diagramme_update", args=[self.p.pk, d.pk]),
                reverse("diagramme_delete", args=[self.p.pk, d.pk])]
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 200, u)

    def test_pages_connexion_et_inscription(self):
        self.client.logout()
        for n in ("login", "inscription"):
            r = self.client.get(reverse(n))
            self.assertContains(r, "btn-theme")

    def test_page_404_personnalisee(self):
        with self.settings(DEBUG=False, ALLOWED_HOSTS=["testserver"]):
            r = self.client.get("/page/qui/nexiste/pas/")
            self.assertEqual(r.status_code, 404)
            self.assertContains(r, "Page introuvable", status_code=404)
