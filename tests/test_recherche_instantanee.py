"""Recherche instantanée (fragments HTML), pastilles, surbrillance, tiroir, suppression annulable, palette Ctrl+K."""
import json

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse

from Besoin_App.models import Besoin
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet

FRAG = {"HTTP_X_FRAGMENT": "1"}


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.client.force_login(self.u)
        noms = ["Bibliothèque", "Boutique", "Banque mobile", "Gestion de stock", "Gestion RH", "Cantine"]
        self.projets = [Projet.objects.create(nom=n, description=f"Description {n}", proprietaire=self.u) for n in noms]
        self.p = self.projets[0]
        Projet.objects.create(nom="Bibliothèque secrète", proprietaire=self.autre)
        self.b1 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Rechercher un livre", description="Par titre", priorite="haute")
        self.b2 = Besoin.objects.create(projet=self.p, type_besoin="NF", categorie="securite", titre="Chiffrer les mots de passe", priorite="basse")
        self.b3 = Besoin.objects.create(projet=self.p, type_besoin="NF", categorie="performance", titre="Réponse rapide du catalogue", priorite="moyenne")


class FragmentProjetsTests(Base):
    def test_page_complete_sans_en_tete(self):
        html = self.client.get(reverse("projet_list")).content.decode()
        self.assertIn("<html", html)
        self.assertIn('data-instantane', html)
        self.assertIn('<noscript><button type="submit" class="btn btn-primary">Filtrer</button></noscript>', html)  # repli sans JS

    def test_fragment_sans_layout(self):
        r = self.client.get(reverse("projet_list"), {"q": "gestion"}, **FRAG)
        html = r.content.decode()
        self.assertNotIn("<html", html)
        self.assertNotIn("<form", html.split('class="project-grid"')[0])      # le fragment ne contient pas le formulaire
        self.assertEqual(html.count('class="card project-card"'), 2)
        self.assertIn("X-Fragment", r["Vary"])

    def test_fragment_identique_a_la_zone_resultats_de_la_page(self):
        url = reverse("projet_list")
        complet = self.client.get(url, {"q": "banque"}).content.decode()
        fragment = self.client.get(url, {"q": "banque"}, **FRAG).content.decode().strip()
        self.assertIn(fragment, complet)

    def test_filtres_combines_dans_le_fragment(self):
        r = self.client.get(reverse("projet_list"), {"q": "biblio", "type": "NF", "categorie": "securite"}, **FRAG)
        self.assertContains(r, "Bibliothèque")
        self.assertNotContains(r, "Banque mobile")
        self.assertNotContains(r, "Bibliothèque secrète")                      # jamais les projets d'un autre utilisateur

    def test_surbrillance_des_mots_cherches(self):
        r = self.client.get(reverse("projet_list"), {"q": "gest"}, **FRAG)
        self.assertContains(r, "<mark>Gest</mark>ion")

    def test_surbrillance_echappe_le_html(self):
        Projet.objects.create(nom="<script>alert(1)</script> test", proprietaire=self.u)
        r = self.client.get(reverse("projet_list"), {"q": "script"}, **FRAG)
        html = r.content.decode()
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;<mark>script</mark>&gt;", html)

    def test_pastilles_et_tout_effacer(self):
        r = self.client.get(reverse("projet_list"), {"q": "gestion", "du": "2020-01-01", "periode": "7j"}, **FRAG)
        chips = r.context["chips"]
        self.assertEqual([c["nom"] for c in chips], ["periode", "du"])
        self.assertEqual(chips[0]["valeur"], "7 derniers jours")
        self.assertIn("q=gestion", chips[0]["url"])                              # retirer la période garde le mot-clé
        self.assertNotIn("periode=", chips[0]["url"])
        self.assertContains(r, "Tout effacer")
        self.assertEqual(r.context["url_effacer"], reverse("projet_list"))

    def test_sans_filtre_pas_de_pastilles(self):
        r = self.client.get(reverse("projet_list"), **FRAG)
        self.assertEqual(r.context["chips"], [])
        self.assertNotContains(r, "Tout effacer")

    def test_aucun_resultat(self):
        r = self.client.get(reverse("projet_list"), {"q": "zzzz"}, **FRAG)
        self.assertContains(r, "Aucun résultat")
        self.assertContains(r, "data-effacer")

    def test_pagination_dans_le_fragment(self):
        for i in range(15):
            Projet.objects.create(nom=f"Projet extra {i}", proprietaire=self.u)
        r = self.client.get(reverse("projet_list"), {"page": 2}, **FRAG)
        self.assertContains(r, "Page 2 /")
        self.assertContains(r, "data-frag")

    def test_utilisateur_anonyme_redirige(self):
        self.client.logout()
        r = self.client.get(reverse("projet_list"), **FRAG)
        self.assertEqual(r.status_code, 302)


class FragmentBesoinsTests(Base):
    def url(self):
        return reverse("besoin_list", args=[self.p.pk])

    def test_fragment_contient_onglets_pastilles_et_resultats(self):
        r = self.client.get(self.url(), {"q": "mots", "categorie": "securite"}, **FRAG)
        html = r.content.decode()
        self.assertNotIn("<html", html)
        self.assertIn('class="tabs"', html)
        self.assertContains(r, "Chiffrer les mots de passe")
        self.assertNotContains(r, "Rechercher un livre")
        self.assertEqual([c["nom"] for c in r.context["chips"]], ["categorie"])

    def test_onglet_type_conserve_par_tout_effacer(self):
        r = self.client.get(self.url(), {"type": "NF", "q": "x"}, **FRAG)
        self.assertEqual(r.context["url_effacer"], "?type=NF")

    def test_page_complete_garde_les_onglets_et_le_champ_type_cache(self):
        html = self.client.get(self.url(), {"type": "NF"}).content.decode()
        self.assertIn('<input type="hidden" name="type" value="NF">', html)
        self.assertIn('class="tabs"', html)

    def test_tri_par_colonne(self):
        def titres(tri):
            r = self.client.get(self.url(), {"tri": tri}, **FRAG)
            return [b.titre for b in r.context["besoins"]]
        self.assertEqual(titres("nom")[0], "Chiffrer les mots de passe")
        self.assertEqual(titres("-nom")[0], "Réponse rapide du catalogue")
        self.assertEqual(titres("prio"), ["Rechercher un livre", "Réponse rapide du catalogue", "Chiffrer les mots de passe"])   # haute, moyenne, basse
        self.assertEqual(titres("-prio")[0], "Chiffrer les mots de passe")
        self.assertEqual(titres("cat")[-1], "Chiffrer les mots de passe")           # '', performance, securite

    def test_entetes_de_colonnes_triables(self):
        html = self.client.get(self.url(), {"tri": "nom"}).content.decode()
        self.assertIn('data-frag title="Trier par besoin"', html)
        self.assertIn("tri=-nom", html)                                               # second clic : ordre décroissant

    def test_lignes_cliquables_et_actions_annulables(self):
        html = self.client.get(self.url()).content.decode()
        self.assertIn(f'data-href="{reverse("besoin_detail", args=[self.p.pk, self.b1.pk])}"', html)
        self.assertIn("data-annulable", html)
        self.assertIn("data-supprimer=", html)                                        # repli : la page de confirmation existe toujours


class FragmentRechercheGlobaleTests(Base):
    def test_fragment_et_surbrillance(self):
        r = self.client.get(reverse("recherche"), {"q": "livre"}, **FRAG)
        html = r.content.decode()
        self.assertNotIn("<html", html)
        self.assertIn("<mark>livre</mark>", html)
        self.assertNotContains(r, "secrète")

    def test_sans_critere_invite_a_chercher(self):
        r = self.client.get(reverse("recherche"), **FRAG)
        self.assertContains(r, "Lancez une recherche")

    def test_pastille_projet(self):
        r = self.client.get(reverse("recherche"), {"q": "livre", "projet": "bibli"}, **FRAG)
        self.assertEqual([c["nom"] for c in r.context["chips"]], ["projet"])


class SurlignerTests(TestCase):
    def rendre(self, texte, termes):
        return Template("{% load recherche %}{{ t|surligner:q }}").render(Context({"t": texte, "q": termes}))

    def test_insensible_a_la_casse_et_multi_mots(self):
        self.assertEqual(self.rendre("Gestion de Stock", "gest stock"), "<mark>Gest</mark>ion de <mark>Stock</mark>")

    def test_pas_de_terme(self):
        self.assertEqual(self.rendre("a < b", ""), "a &lt; b")
        self.assertEqual(self.rendre("a", None), "a")

    def test_ne_casse_pas_les_entites(self):
        self.assertEqual(self.rendre("Tom & Jerry", "amp"), "Tom &amp; Jerry")


class TiroirTests(Base):
    def test_formulaire_projet_en_fragment(self):
        r = self.client.get(reverse("projet_create"), **FRAG)
        html = r.content.decode()
        self.assertNotIn("<html", html)
        self.assertIn('class="tiroir-form"', html)
        self.assertIn("Nouveau projet", html)

    def test_creation_via_tiroir_renvoie_la_redirection_en_json(self):
        r = self.client.post(reverse("projet_create"), {"nom": "Nouveau test", "description": ""}, **FRAG)
        self.assertEqual(r["Content-Type"], "application/json")
        projet = Projet.objects.get(nom="Nouveau test")
        self.assertEqual(r.json(), {"ok": True, "redirect": reverse("chat", args=[projet.pk])})

    def test_erreur_de_validation_reaffiche_le_formulaire(self):
        r = self.client.post(reverse("projet_create"), {"nom": "ab"}, **FRAG)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "au moins 3 caractères")
        self.assertContains(r, 'class="tiroir-form"')
        self.assertFalse(Projet.objects.filter(nom="ab").exists())

    def test_modification_besoin_via_tiroir(self):
        url = reverse("besoin_update", args=[self.p.pk, self.b1.pk])
        r = self.client.get(url, **FRAG)
        self.assertContains(r, "Modifier BF-")
        r = self.client.post(url, {"type_besoin": "F", "titre": "Rechercher un ouvrage", "description": "", "priorite": "haute", "categorie": "", "priorite_moscow": ""}, **FRAG)
        self.assertEqual(r.json()["redirect"], reverse("besoin_list", args=[self.p.pk]))
        self.b1.refresh_from_db()
        self.assertEqual(self.b1.titre, "Rechercher un ouvrage")

    def test_sans_en_tete_page_classique_et_redirection(self):
        r = self.client.post(reverse("projet_create"), {"nom": "Classique"})
        self.assertEqual(r.status_code, 302)
        self.assertContains(self.client.get(reverse("projet_create")), "<html")

    def test_modifier_le_projet_d_un_autre_est_refuse(self):
        autre = Projet.objects.get(proprietaire=self.autre)
        self.assertEqual(self.client.get(reverse("projet_update", args=[autre.pk]), **FRAG).status_code, 404)


class SuppressionAnnulableTests(Base):
    AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

    def test_suppression_ajax_besoin_json(self):
        r = self.client.post(reverse("besoin_delete", args=[self.p.pk, self.b1.pk]), **self.AJAX)
        self.assertEqual(r.json(), {"ok": True})
        self.assertFalse(Besoin.objects.filter(pk=self.b1.pk).exists())

    def test_suppression_classique_garde_redirection_et_message(self):
        r = self.client.post(reverse("besoin_delete", args=[self.p.pk, self.b1.pk]), follow=True)
        self.assertContains(r, "Besoin supprimé")
        self.assertFalse(Besoin.objects.filter(pk=self.b1.pk).exists())

    def test_suppression_ajax_diagramme_et_projet(self):
        d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Diag", code_plantuml="@startuml\nclass A\n@enduml")
        self.assertTrue(self.client.post(reverse("diagramme_delete", args=[self.p.pk, d.pk]), **self.AJAX).json()["ok"])
        self.assertTrue(self.client.post(reverse("projet_delete", args=[self.p.pk]), **self.AJAX).json()["ok"])
        self.assertFalse(Projet.objects.filter(pk=self.p.pk).exists())

    def test_suppression_ajax_d_un_autre_utilisateur_refusee(self):
        autre = Projet.objects.get(proprietaire=self.autre)
        self.assertEqual(self.client.post(reverse("projet_delete", args=[autre.pk]), **self.AJAX).status_code, 404)
        self.assertTrue(Projet.objects.filter(pk=autre.pk).exists())

    def test_get_sur_la_suppression_affiche_toujours_la_confirmation(self):
        self.assertContains(self.client.get(reverse("besoin_delete", args=[self.p.pk, self.b1.pk])), "Supprimer définitivement", status_code=200)


class PaletteTests(Base):
    def test_resultats_groupes(self):
        Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Classes bibliothèque", code_plantuml="@startuml\nclass A\n@enduml")
        r = self.client.get(reverse("palette_recherche"), {"q": "biblio"})
        groupes = [x["groupe"] for x in r.json()["resultats"]]
        self.assertIn("Projets", groupes)
        self.assertIn("Diagrammes", groupes)
        self.assertNotIn("secrète", json.dumps(r.json()))

    def test_moins_de_deux_caracteres(self):
        self.assertEqual(self.client.get(reverse("palette_recherche"), {"q": "b"}).json(), {"resultats": []})

    def test_besoins_avec_code_et_projet(self):
        r = self.client.get(reverse("palette_recherche"), {"q": "chiffrer"}).json()["resultats"]
        self.assertEqual(r[0]["groupe"], "Besoins")
        self.assertIn(self.p.nom, r[0]["sous_titre"])

    def test_anonyme_redirige(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("palette_recherche"), {"q": "biblio"}).status_code, 302)

    def test_commandes_de_la_palette_dans_les_pages(self):
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn('id="palette-donnees"', html)
        self.assertIn("Nouveau projet", html)
        self.assertNotIn("Chat du projet", html)                                      # commandes de projet : seulement dans un projet
        html = self.client.get(reverse("besoin_list", args=[self.p.pk])).content.decode()
        self.assertIn("Chat du projet", html)
        self.assertIn("Nouveau diagramme de classes", html)

    def test_scripts_et_police_locaux(self):
        html = self.client.get(reverse("dashboard")).content.decode()
        for fichier in ("js/recherche.js", "js/interface.js", "vendor/inter/inter-latin-wght-normal.woff2"):
            self.assertIn(fichier, html)
        for externe in ("googleapis", "cdn.jsdelivr", "unpkg.com"):
            self.assertNotIn(externe, html)
