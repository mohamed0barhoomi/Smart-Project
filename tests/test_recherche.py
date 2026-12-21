from datetime import timedelta

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Besoin_App.models import Besoin
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet


class RechercheBase(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.client.force_login(self.u)
        self.biblio = Projet.objects.create(nom="Bibliothèque", description="gestion des prêts", proprietaire=self.u)
        self.hotel = Projet.objects.create(nom="Hotel", proprietaire=self.u)
        self.secret = Projet.objects.create(nom="Secret biblio", proprietaire=self.autre)
        mk = Besoin.objects.create
        self.b1 = mk(projet=self.biblio, type_besoin="F", titre="Emprunter un livre", description="le membre emprunte", priorite="haute")
        self.b2 = mk(projet=self.biblio, type_besoin="NF", titre="Temps de réponse", description="moins de 2 s", categorie="performance")
        self.b3 = mk(projet=self.biblio, type_besoin="NF", titre="Chiffrement des mots de passe", categorie="securite")
        self.b4 = mk(projet=self.hotel, type_besoin="F", titre="Réserver une chambre", description="emprunter un créneau")
        mk(projet=self.secret, type_besoin="F", titre="Emprunter secret")

    def titres(self, r):
        return {b.titre for b in r.context["besoins"]}


class BesoinListeTests(RechercheBase):
    def url(self, **params):
        return reverse("besoin_list", args=[self.biblio.pk]) + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")

    def test_plein_texte_titre_et_description(self):
        self.assertEqual(self.titres(self.client.get(self.url(q="emprunt"))), {"Emprunter un livre"})
        self.assertEqual(self.titres(self.client.get(self.url(q="2 s"))), {"Temps de réponse"})
        # plusieurs mots : ET logique
        self.assertEqual(self.titres(self.client.get(self.url(q="membre livre"))), {"Emprunter un livre"})

    def test_filtres_combines(self):
        self.assertEqual(self.titres(self.client.get(self.url(type="NF", categorie="securite"))), {"Chiffrement des mots de passe"})
        self.assertEqual(self.titres(self.client.get(self.url(priorite="haute"))), {"Emprunter un livre"})
        self.assertEqual(self.titres(self.client.get(self.url(type="NF", q="temps"))), {"Temps de réponse"})

    def test_valeurs_invalides_ignorees(self):
        r = self.client.get(self.url(type="ZZ", periode="xx", du="pasunedate", tri="drop table"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.titres(r)), 3)

    def test_plus_de_filtre_par_date_sur_les_besoins(self):
        """Le filtre de dates a été retiré de la liste des besoins : les anciens paramètres sont ignorés sans erreur."""
        Besoin.objects.filter(pk=self.b1.pk).update(created_at=timezone.now() - timedelta(days=30))
        for params in ({"periode": "7j"}, {"periode": "aujourdhui"}, {"du": "2030-01-01"}, {"du": "2030-02-01", "au": "2030-01-01"}, {"au": "pas une date"}):
            r = self.client.get(self.url(**params))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(self.titres(r)), 3, params)
            self.assertNotContains(r, "précède")
        r = self.client.get(self.url())
        self.assertNotContains(r, 'name="periode"')
        self.assertNotContains(r, 'name="du"')
        self.assertNotContains(r, 'name="au"')
        self.assertFalse(self.client.get(self.url(periode="7j")).context["filtre_actif"])
        self.assertEqual(self.client.get(self.url(periode="7j")).context["chips"], [])

    def test_categorie_ignoree_sur_l_onglet_fonctionnels(self):
        r = self.client.get(self.url(type="F", categorie="securite"))
        self.assertEqual(len(self.titres(r)), len(self.titres(self.client.get(self.url(type="F")))))
        self.assertEqual([c["nom"] for c in r.context["chips"]], [])
        self.assertContains(r, 'data-sauf-type="F"')                       # le champ est masqué sur cet onglet
        r = self.client.get(self.url(type="NF", categorie="securite"))
        self.assertEqual([c["nom"] for c in r.context["chips"]], ["categorie"])

    def test_tri(self):
        r = self.client.get(self.url(tri="nom"))
        self.assertEqual([b.titre for b in r.context["besoins"]], sorted(b.titre for b in r.context["besoins"]))
        r = self.client.get(self.url(tri="-nom"))
        self.assertEqual([b.titre for b in r.context["besoins"]], sorted((b.titre for b in r.context["besoins"]), reverse=True))

    def test_pagination_et_url(self):
        for i in range(25):
            Besoin.objects.create(projet=self.biblio, titre=f"Besoin numéro {i:02d}")
        r = self.client.get(self.url(q="numéro"))
        self.assertEqual(len(r.context["besoins"]), 20)
        r = self.client.get(self.url(q="numéro", page=2))
        self.assertEqual(len(r.context["besoins"]), 5)
        self.assertContains(r, "q=num")                      # filtres conservés dans les liens
        self.assertEqual(self.client.get(self.url(page=999)).status_code, 200)   # page hors limites tolérée

    def test_aucun_resultat(self):
        r = self.client.get(self.url(q="zzzzzz"))
        self.assertContains(r, "Aucun résultat")

    def test_ancien_comportement_type(self):
        r = self.client.get(self.url(type="NF"))
        self.assertEqual((r.context["nb_total"], r.context["nb_f"], r.context["nb_nf"]), (3, 1, 2))


class ProjetListeTests(RechercheBase):
    def noms(self, **params):
        r = self.client.get(reverse("projet_list"), params)
        return {p.nom for p in r.context["projets"]}

    def test_nom_et_description(self):
        self.assertEqual(self.noms(q="biblio"), {"Bibliothèque"})
        self.assertEqual(self.noms(q="prêts"), {"Bibliothèque"})

    def test_filtres_besoins_retires_de_la_liste_des_projets(self):
        """« Contenu des besoins », « Type » et « Catégorie » n'existent plus ici : anciens paramètres ignorés sans erreur."""
        tous = self.noms()
        for params in ({"contenu": "emprunt"}, {"categorie": "securite"}, {"type": "NF"}, {"type": "F", "contenu": "chambre"}):
            r = self.client.get(reverse("projet_list"), params)
            self.assertEqual(r.status_code, 200)
            self.assertEqual({p.nom for p in r.context["projets"]}, tous, params)
        r = self.client.get(reverse("projet_list"))
        for nom in ("contenu", "type", "categorie"):
            self.assertNotContains(r, f'name="{nom}"')
        self.assertContains(r, 'name="periode"')
        self.assertContains(r, 'name="du"')
        self.assertContains(r, 'name="au"')

    def test_dates_et_tri(self):
        Projet.objects.filter(pk=self.hotel.pk).update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(self.noms(periode="7j"), {"Bibliothèque"})
        r = self.client.get(reverse("projet_list"), {"tri": "nom"})
        self.assertEqual([p.nom for p in r.context["projets"]], ["Bibliothèque", "Hotel"])

    def test_aucun_resultat_message(self):
        self.assertContains(self.client.get(reverse("projet_list"), {"q": "zzz"}), "Aucun résultat")

    def test_compteurs_annotes(self):
        p = self.client.get(reverse("projet_list"), {"q": "biblio"}).context["projets"][0]
        self.assertEqual(p.nb_besoins, 3)

    def test_nombre_requetes_constant(self):
        for i in range(10):
            Projet.objects.create(nom=f"Projet {i}", proprietaire=self.u)
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("projet_list"))
        self.assertLess(len(ctx), 10)


class RechercheGlobaleTests(RechercheBase):
    def test_isolation_utilisateur(self):
        r = self.client.get(reverse("recherche"), {"q": "emprunter"})
        self.assertEqual(self.titres(r), {"Emprunter un livre", "Réserver une chambre"})
        self.assertNotIn("Secret biblio", {p.nom for p in r.context["projets"]})

    def test_filtre_projet_et_projets_diagrammes(self):
        Diagramme.objects.create(projet=self.hotel, type_diagramme="classe", titre="Classes hotel", code_plantuml="@startuml\n@enduml")
        r = self.client.get(reverse("recherche"), {"q": "hotel"})
        self.assertEqual([d.titre for d in r.context["diagrammes"]], ["Classes hotel"])
        r = self.client.get(reverse("recherche"), {"projet": "hotel"})
        self.assertEqual(self.titres(r), {"Réserver une chambre"})

    def test_login_requis_et_vide(self):
        self.assertContains(self.client.get(reverse("recherche")), "Lancez une recherche")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("recherche")).status_code, 302)


class MigrationDonneesTests(TestCase):
    def test_anciennes_categories_toujours_valides(self):
        for cat in ("ergonomie", "disponibilite", "fiabilite", "utilisabilite"):
            self.assertIn(cat, dict(Besoin.CATEGORIE_CHOICES))
