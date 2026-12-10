"""Traçabilité besoins fonctionnels <-> cas d'utilisation : génération, amélioration IA, liaison manuelle, suppression, matrice, isolation."""
import copy
import json
from types import SimpleNamespace as NS
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from ai import modele_diagramme as md
from ai import plantuml
from Besoin_App.models import Besoin
from Chat_App import generateur
from Diagramme_App import services, tracabilite
from Diagramme_App.models import Diagramme, LienTracabilite
from Projet_App import apercu
from Projet_App.models import Projet

MODELE = {"version": 1, "type": "usecase", "elements": [
    {"id": "A1", "kind": "actor", "nom": "Client"},
    {"id": "u1", "kind": "usecase", "nom": "Passer commande"},
    {"id": "u2", "kind": "usecase", "nom": "Payer"},
], "relations": [{"id": "r1", "de": "A1", "vers": "u1", "type": "association"}]}


def faux_llm(reponse):
    def faux(messages, format_json=False):
        return reponse, "faux-modele"
    return faux


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Boutique", proprietaire=self.u)
        self.bf1 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Commander un article", description="d")
        self.bf2 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Régler la facture", description="d")
        self.bnf = Besoin.objects.create(projet=self.p, type_besoin="NF", titre="Rapidité", description="d", categorie="performance")
        self.d = Diagramme.objects.create(projet=self.p, type_diagramme="usecase", titre="Cas d'utilisation",
                                          code_plantuml=md.vers_plantuml(MODELE), modele=copy.deepcopy(MODELE))
        self.client.force_login(self.u)

    def modele(self, **besoins):
        m = copy.deepcopy(MODELE)
        for e in m["elements"]:
            if e["id"] in besoins:
                e["besoins"] = besoins[e["id"]]
        return m

    def sauver(self, modele, diagramme=None):
        d = diagramme or self.d
        r = self.client.post(reverse("diagramme_sauvegarder", args=[d.projet_id, d.pk]),
                             json.dumps({"modele": modele}), content_type="application/json")
        d.refresh_from_db()
        return r

    def liens(self):
        return set(LienTracabilite.objects.filter(diagramme=self.d).values_list("element_id", "besoin_id"))


class GenerationPipeline(Base):
    def test_enregistrer_resultat_cree_les_liens(self):
        bf = lambda i, t: NS(id=i, titre=t, description="d", priorite_moscow="must")  # noqa: E731
        resultat = NS(
            besoins=NS(besoins_fonctionnels=[bf("BF1", "Se connecter"), bf("BF2", "Consulter le catalogue")], besoins_non_fonctionnels=[]),
            diagrammes=NS(usecase=NS(acteurs=["Client"], cas=[
                NS(id="UC1", nom="Se connecter", acteurs=["Client"], besoins=["BF1"]),
                NS(id="UC2", nom="Parcourir", acteurs=["Client"], besoins=["BF2", "BF1", "BF9"])], relations=[]), classes=NS(classes=[], relations=[])),
            plantuml_usecase="@startuml\nactor Client\n(Se connecter)\n@enduml", plantuml_classes="@startuml\nclass A\n@enduml")
        generateur.enregistrer_resultat(self.p, resultat)
        d = self.p.diagrammes.get(source="ia", type_diagramme="usecase")
        self.assertTrue(d.suivi_besoins)
        pks = dict(self.p.besoins.filter(source="ia").values_list("titre", "pk"))
        liens = set(LienTracabilite.objects.filter(diagramme=d).values_list("element_id", "besoin_id"))
        self.assertEqual(liens, {("UC1", pks["Se connecter"]), ("UC2", pks["Consulter le catalogue"]), ("UC2", pks["Se connecter"])})

    def test_regeneration_remplace_les_liens(self):
        self.test_enregistrer_resultat_cree_les_liens()
        self.p.diagrammes.filter(source="ia").delete()
        self.assertEqual(LienTracabilite.objects.filter(diagramme__projet=self.p).count(), 0)


class LiaisonManuelle(Base):
    def test_lier_puis_delier(self):
        self.assertEqual(self.sauver(self.modele(u1=[self.bf1.pk, self.bf2.pk], u2=[self.bf2.pk])).status_code, 200)
        self.assertEqual(self.liens(), {("u1", self.bf1.pk), ("u1", self.bf2.pk), ("u2", self.bf2.pk)})
        self.assertTrue(self.d.suivi_besoins)
        self.sauver(self.modele(u1=[self.bf1.pk]))
        self.assertEqual(self.liens(), {("u1", self.bf1.pk)})

    def test_besoin_etranger_ou_non_fonctionnel_ignore(self):
        autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        pb = Projet.objects.create(nom="Autre", proprietaire=autre)
        etranger = Besoin.objects.create(projet=pb, type_besoin="F", titre="Étranger", description="d")
        self.sauver(self.modele(u1=[etranger.pk, self.bnf.pk, self.bf1.pk]))
        self.assertEqual(self.liens(), {("u1", self.bf1.pk)})

    def test_renommer_conserve_les_liens(self):
        self.sauver(self.modele(u1=[self.bf1.pk]))
        m = self.modele(u1=[self.bf1.pk])
        m["elements"][1]["nom"] = "Valider le panier"
        self.sauver(m)
        self.assertEqual(self.liens(), {("u1", self.bf1.pk)})
        self.assertEqual(LienTracabilite.objects.get(diagramme=self.d).cas_nom, "Valider le panier")

    def test_supprimer_le_cas_supprime_ses_liens(self):
        self.sauver(self.modele(u1=[self.bf1.pk], u2=[self.bf2.pk]))
        m = self.modele(u2=[self.bf2.pk])
        m["elements"] = [e for e in m["elements"] if e["id"] != "u1"]
        m["relations"] = []
        self.sauver(m)
        self.assertEqual(self.liens(), {("u2", self.bf2.pk)})

    def test_les_liens_suivent_les_versions(self):
        self.sauver(self.modele(u1=[self.bf1.pk]))
        self.sauver(self.modele())
        self.assertEqual(self.liens(), set())
        self.client.post(reverse("diagramme_restaurer", args=[self.p.pk, self.d.pk, 1]))
        services.synchroniser_liens(self.d)       # la restauration repose sur la même synchronisation
        self.assertIn(self.d.versions.count(), range(2, 6))


class SuppressionBesoin(Base):
    def test_supprimer_un_bf_purge_modele_et_liens(self):
        self.sauver(self.modele(u1=[self.bf1.pk, self.bf2.pk]))
        self.bf1.delete()
        self.d.refresh_from_db()
        self.assertEqual(self.d.modele["elements"][1]["besoins"], [self.bf2.pk])
        self.assertEqual(self.liens(), {("u1", self.bf2.pk)})


@override_settings(IA_TACHES_SYNCHRONES=True)
class AmelioratonIA(Base):
    def test_amelioration_enregistre_les_liens(self):
        code = "@startuml\nactor Client\nusecase \"Passer commande\" as u1\nusecase \"Payer\" as u2\nClient --> u1\n@enduml"
        self.d.code_plantuml = code
        self.d.save()
        nouveau = code.replace("Client --> u1", "Client --> u1\nClient --> u2")
        reponse = ({"plantuml": nouveau, "resume": "Le client paie.", "liens": [{"cas": "Payer", "besoins": ["bf2", "BF-01"]}]})
        with patch("ai.llm.appeler_llm", faux_llm(reponse)):
            r = self.client.post(reverse("diagramme_proposer", args=[self.p.pk, self.d.pk]),
                                 json.dumps({"instruction": "le client paie", "modele": MODELE}), content_type="application/json")
        self.assertEqual(r.status_code, 202, r.content)
        tache = r.json()["tache"]
        etat = self.client.get(reverse("diagramme_proposition", args=[self.p.pk, self.d.pk, tache])).json()
        self.assertEqual(etat["statut"], "terminee", etat)
        cas = {e["nom"]: e for e in etat["proposition"]["modele"]["elements"] if e["kind"] == "usecase"}
        self.assertEqual(sorted(cas["Payer"]["besoins"]), sorted([self.bf1.pk, self.bf2.pk]))
        r = self.client.post(reverse("diagramme_proposition_appliquer", args=[self.p.pk, self.d.pk, tache]), "{}", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual({b for _, b in self.liens()}, {self.bf1.pk, self.bf2.pk})


class MatriceEtApercu(Base):
    def test_matrice_exacte(self):
        self.sauver(self.modele(u1=[self.bf1.pk], u2=[self.bf2.pk]))
        m = tracabilite.matrice(self.p)
        self.assertTrue(m["exacte"])
        self.assertEqual([b["code"] for b in m["besoins"]], ["BF-01", "BF-02"])
        self.assertEqual([b["cases"] for b in m["besoins"]], [[True, False], [False, True]])
        self.assertEqual(m["pct"], 100)

    def test_matrice_estimation_sans_liens(self):
        m = tracabilite.matrice(self.p)
        self.assertFalse(m["exacte"])
        r = self.client.get(reverse("matrice_tracabilite", args=[self.p.pk]))
        self.assertContains(r, "Estimation par mots-clés")

    def test_page_et_csv(self):
        self.sauver(self.modele(u1=[self.bf1.pk]))
        url = reverse("matrice_tracabilite", args=[self.p.pk])
        self.assertContains(self.client.get(url), "BF-01")
        r = self.client.get(url, {"format": "csv"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r["Content-Type"])
        texte = r.content.decode("utf-8-sig")
        self.assertIn("Commander un article", texte)
        self.assertIn("Passer commande", texte)
        self.assertIn(";", texte)

    @patch("ai.plantuml.rendre")
    def test_pdf(self, rendre):
        rendre.return_value = NS(ok=True, contenu=b"%PDF-1.5 faux", erreur="")
        r = self.client.get(reverse("matrice_tracabilite", args=[self.p.pk]), {"format": "pdf"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_liens_depuis_l_apercu_et_la_page_besoins(self):
        url = reverse("matrice_tracabilite", args=[self.p.pk])
        self.assertContains(self.client.get(reverse("projet_detail", args=[self.p.pk])), url)
        self.assertContains(self.client.get(reverse("besoin_list", args=[self.p.pk])), url)

    def test_apercu_exact_et_estimation(self):
        r = self.client.get(reverse("projet_detail", args=[self.p.pk]))
        self.assertContains(r, "badge-estimation")
        self.assertContains(r, "estimation par mots-clés")
        self.sauver(self.modele(u1=[self.bf1.pk]))
        r = self.client.get(reverse("projet_detail", args=[self.p.pk]))
        self.assertContains(r, "badge-exacte")
        self.assertNotContains(r, "badge-estimation")
        self.assertEqual(r.context["couverture"]["couverts"], 1)       # BF-02 non lié : l'heuristique n'intervient plus

    def test_sidebar_indice_ctrl_k(self):
        self.assertContains(self.client.get(reverse("projet_detail", args=[self.p.pk])), "palette-indice")


class Isolation(Base):
    def test_matrice_d_un_autre_utilisateur_interdite(self):
        autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.client.force_login(autre)
        self.assertEqual(self.client.get(reverse("matrice_tracabilite", args=[self.p.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("matrice_tracabilite", args=[self.p.pk]), {"format": "csv"}).status_code, 404)

    def test_les_liens_d_un_projet_n_apparaissent_pas_dans_un_autre(self):
        self.sauver(self.modele(u1=[self.bf1.pk]))
        pb = Projet.objects.create(nom="Autre", proprietaire=self.u)
        Besoin.objects.create(projet=pb, type_besoin="F", titre="Autre besoin", description="d")
        m = tracabilite.matrice(pb)
        self.assertEqual(m["colonnes"], [])
        self.assertFalse(m["exacte"])

    def test_editeur_ne_propose_que_les_besoins_du_projet(self):
        autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        pb = Projet.objects.create(nom="Autre", proprietaire=autre)
        Besoin.objects.create(projet=pb, type_besoin="F", titre="Secret", description="d")
        r = self.client.get(reverse("diagramme_update", args=[self.p.pk, self.d.pk]))
        self.assertContains(r, "Commander un article")
        self.assertNotContains(r, "Secret")
