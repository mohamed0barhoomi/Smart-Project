"""« Améliorer avec l'IA » : proposition (tâche de fond) -> aperçu des changements -> application ou annulation.
Le LLM est simulé ; rien n'est enregistré avant « Appliquer »."""
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ai import modele_diagramme as md
from Chat_App import groq_client
from Chat_App.groq_client import ErreurLLM
from Diagramme_App import amelioration_taches
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet

from .test_editeur import CODE, CODE2, INVALIDE, JAR


def faux_llm(*reponses):
    liste, appels = list(reponses), []

    def faux(messages, format_json=False):
        appels.append(messages)
        r = liste.pop(0) if len(liste) > 1 else liste[0]
        if isinstance(r, Exception):
            raise r
        return r, "faux-modele"
    faux.appels = appels
    return faux


@override_settings(IA_TACHES_SYNCHRONES=True)
class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Projet", proprietaire=self.u)
        self.modele = md.depuis_plantuml(CODE, "classe")
        for i, e in enumerate(self.modele["elements"]):
            e.update(x=40 + 300 * i, y=60)
        self.d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Mon diagramme",
                                          code_plantuml=md.vers_plantuml(self.modele), modele=self.modele)
        self.client.force_login(self.u)

    def url(self, nom, *args):
        return reverse(nom, args=[self.p.pk, self.d.pk, *args])

    def post(self, nom, data=None, *args):
        return self.client.post(self.url(nom, *args), json.dumps(data or {}), content_type="application/json")

    def proposer(self, faux, instruction="ajoute une classe C liée à B", **extra):
        with patch("ai.llm.appeler_llm", faux):
            return self.post("diagramme_proposer", {"instruction": instruction, "modele": self.modele, **extra})

    def etat(self, tache):
        return self.client.get(self.url("diagramme_proposition", tache)).json()


class PropositionTests(Base):
    @JAR
    def test_succes_apercu_sans_rien_enregistrer(self):
        r = self.proposer(faux_llm({"plantuml": CODE2, "resume": "Ajout de C"}))
        self.assertEqual(r.status_code, 202)
        etat = self.etat(r.json()["tache"])
        self.assertEqual((etat["statut"], etat["pourcentage"]), ("terminee", 100))
        p = etat["proposition"]
        self.assertEqual(p["resume"], "Ajout de C")
        self.assertEqual([e["nom"] for e in p["diff"]["elements"]["ajoutes"]], ["C"])
        self.assertEqual([(x["de"], x["vers"]) for x in p["diff"]["relations"]["ajoutees"]], [("B", "C")])
        self.assertEqual(p["diff"]["elements"]["supprimes"], [])
        a = next(e for e in p["modele"]["elements"] if e["nom"] == "A")
        self.assertEqual((a["x"], a["y"]), (40, 60))                           # positions existantes conservées
        self.assertNotIn("x", next(e for e in p["modele"]["elements"] if e["nom"] == "C"))   # nouveau : placé par l'éditeur
        # AUCUNE écriture tant que l'utilisateur n'a pas validé
        self.d.refresh_from_db()
        self.assertEqual(self.d.versions.count(), 1)
        self.assertEqual(self.d.modele, self.modele)

    @JAR
    def test_appliquer_cree_une_version_ia_et_permet_d_annuler(self):
        tache = self.proposer(faux_llm({"plantuml": CODE2, "resume": "Ajout de C"}), instruction="ajoute une classe C").json()["tache"]
        self.etat(tache)
        modifie = json.loads(json.dumps(self.modele)); modifie["elements"][0]["x"] = 500       # déplacé dans l'éditeur, non enregistré
        data = self.post("diagramme_proposition_appliquer", {"avant": modifie}, tache).json()
        self.assertTrue(data["ok"])
        self.assertEqual(sorted(e["nom"] for e in data["modele"]["elements"]), ["A", "B", "C"])
        self.assertIn("class C", data["code"])
        self.d.refresh_from_db()
        derniere = self.d.versions.first()
        self.assertEqual((derniere.origine, derniere.commentaire), ("ia", "ajoute une classe C"))
        avant = self.d.versions.get(numero=data["version_precedente"])
        self.assertEqual(avant.modele["elements"][0]["x"], 500)               # l'état visible avant l'IA est conservé
        # annuler = restaurer la version précédente (nouvelle version, historique jamais réécrit)
        r = self.client.post(self.url("diagramme_restaurer", data["version_precedente"]), "{}", content_type="application/json").json()
        self.assertEqual(sorted(e["nom"] for e in r["modele"]["elements"]), ["A", "B"])

    @JAR
    def test_double_application_refusee(self):
        tache = self.proposer(faux_llm({"plantuml": CODE2, "resume": "r"})).json()["tache"]
        self.assertEqual(self.post("diagramme_proposition_appliquer", {}, tache).status_code, 200)
        r = self.post("diagramme_proposition_appliquer", {}, tache)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.d.versions.count(), 2)

    @JAR
    def test_annulation_ne_modifie_rien(self):
        tache = self.proposer(faux_llm({"plantuml": CODE2, "resume": "r"})).json()["tache"]
        self.assertTrue(self.post("diagramme_proposition_annuler", {}, tache).json()["ok"])
        self.assertEqual(self.etat(tache)["statut"], "annulee")
        r = self.post("diagramme_proposition_appliquer", {}, tache)
        self.assertEqual(r.status_code, 404)
        self.d.refresh_from_db()
        self.assertEqual((self.d.versions.count(), self.d.modele), (1, self.modele))

    def test_erreur_api_message_clair_et_rien_enregistre(self):
        tache = self.proposer(faux_llm(ErreurLLM("quota épuisé"))).json()["tache"]
        etat = self.etat(tache)
        self.assertEqual(etat["statut"], "erreur")
        self.assertIn("L'IA n'a pas pu répondre : quota épuisé", etat["erreur"])
        self.assertIsNone(etat["proposition"])
        self.assertFalse(self.d.versions.filter(origine__in=("ia", "auto")).exists())     # pas même de version « auto » avant validation
        self.d.refresh_from_db()
        self.assertEqual(self.d.modele, self.modele)

    @JAR
    def test_reponse_invalide_apres_trois_tentatives(self):
        faux = faux_llm({"plantuml": INVALIDE})
        etat = self.etat(self.proposer(faux).json()["tache"])
        self.assertEqual(etat["statut"], "erreur")
        self.assertIn("3 tentatives", etat["erreur"])
        self.assertEqual(len(faux.appels), 3)

    @JAR
    def test_reponse_hors_schema_est_une_erreur_claire_pas_un_echec_silencieux(self):
        etat = self.etat(self.proposer(faux_llm({"texte": "pas le bon format"})).json()["tache"])
        self.assertEqual(etat["statut"], "erreur")
        self.assertTrue(etat["erreur"])
        self.assertNotIn("validation error", etat["erreur"])                  # message lisible, pas une trace technique

    @JAR
    def test_aucune_modification(self):
        etat = self.etat(self.proposer(faux_llm({"plantuml": self.d.code_plantuml, "resume": "r"})).json()["tache"])
        self.assertEqual(etat["statut"], "erreur")
        self.assertIn("aucune modification", etat["erreur"])

    @JAR
    def test_resultat_non_convertible_propose_en_mode_code(self):
        nouveau = self.d.code_plantuml.replace("@enduml", "namespace x {\n}\n@enduml")
        p = self.etat(self.proposer(faux_llm({"plantuml": nouveau, "resume": "paquet"})).json()["tache"])["proposition"]
        self.assertIsNone(p["modele"])
        self.assertIsNone(p["diff"])
        self.assertIn("ligne", p["conversion_erreur"])
        tache = self.proposer(faux_llm({"plantuml": nouveau, "resume": "paquet"})).json()["tache"]
        data = self.post("diagramme_proposition_appliquer", {}, tache).json()
        self.assertIsNone(data["modele"])
        self.assertIn("namespace x", data["code"])

    def test_validation_des_entrees(self):
        self.assertEqual(self.post("diagramme_proposer", {"instruction": "ab", "modele": self.modele}).status_code, 400)
        self.assertEqual(self.post("diagramme_proposer", {"instruction": "ajoute une classe", "code": "n'importe quoi"}).status_code, 400)
        self.assertEqual(self.post("diagramme_proposer", {"instruction": "ajoute une classe", "modele": {"type": "classe", "elements": "x"}}).status_code, 400)

    def test_acces_reserve_au_proprietaire_et_au_bon_diagramme(self):
        tache = amelioration_taches.creer(self.u.pk, self.d.pk, "x")
        autre = User.objects.create_user("bob", "b@x.fr", "pw12345678")
        self.client.force_login(autre)
        self.assertEqual(self.client.get(self.url("diagramme_proposition", tache)).status_code, 404)
        self.client.force_login(self.u)
        autre_d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Autre", code_plantuml=CODE)
        r = self.client.get(reverse("diagramme_proposition", args=[self.p.pk, autre_d.pk, tache]))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(reverse("diagramme_proposition", args=[self.p.pk, self.d.pk, "inconnue"])).status_code, 404)

    def test_connexion_requise(self):
        self.client.logout()
        self.assertEqual(self.post("diagramme_proposer", {"instruction": "ajoute une classe"}).status_code, 302)

    @JAR
    def test_mode_code_compare_quand_le_code_est_convertible(self):
        r = self.post("diagramme_proposer", {"instruction": "ajoute une classe C", "code": CODE})
        with patch("ai.llm.appeler_llm", faux_llm({"plantuml": CODE2, "resume": "r"})):
            r = self.post("diagramme_proposer", {"instruction": "ajoute une classe C", "code": CODE})
        diff = self.etat(r.json()["tache"])["proposition"]["diff"]
        self.assertEqual([e["nom"] for e in diff["elements"]["ajoutes"]], ["C"])

    def test_tache_en_arriere_plan_suit_la_progression_et_le_quota(self):
        """Sans mode synchrone : thread réel ; le compte à rebours du quota Groq arrive dans le message de la tâche."""
        import threading
        sortie = threading.Event()

        def lent(messages, format_json=False):
            with patch.object(groq_client.time, "sleep"):
                groq_client._attendre(2)
            sortie.wait(5)
            return {"plantuml": CODE2, "resume": "r"}, "faux"
        messages = []
        origine = amelioration_taches._ecrire

        def espion(tache, **champs):
            if "message" in champs:
                messages.append(champs["message"])
            origine(tache, **champs)
        with override_settings(IA_TACHES_SYNCHRONES=False), patch("ai.llm.appeler_llm", lent), patch.object(amelioration_taches, "_ecrire", espion):
            r = self.post("diagramme_proposer", {"instruction": "ajoute une classe C", "modele": self.modele})
            tache = r.json()["tache"]
            self.assertEqual(self.etat(tache)["statut"], "en_cours")
            sortie.set()
            for _ in range(100):
                if self.etat(tache)["statut"] != "en_cours":
                    break
                threading.Event().wait(0.1)
        self.assertEqual(self.etat(tache)["statut"], "terminee")
        self.assertIn("Limite de l'API atteinte, nouvel essai dans 2 s…", messages)


class ComparaisonTests(TestCase):
    def test_elements_et_relations_ajoutes_modifies_supprimes(self):
        ancien = md.depuis_plantuml("@startuml\nclass A {\n  - id : int\n}\nclass B\nclass D\nA \"1\" -- \"0..*\" B\nA -- D\n@enduml", "classe")
        nouveau = md.depuis_plantuml("@startuml\nclass A {\n  - id : int\n  + payer() : void\n}\nclass B\nclass C\nA \"1\" -- \"1..*\" B\nB -- C\n@enduml", "classe")
        d = md.comparer(ancien, nouveau)
        self.assertEqual([e["nom"] for e in d["elements"]["ajoutes"]], ["C"])
        self.assertEqual([e["nom"] for e in d["elements"]["supprimes"]], ["D"])
        modif = d["elements"]["modifies"]
        self.assertEqual([e["nom"] for e in modif], ["A"])
        self.assertIn("+ méthode + payer() : void", modif[0]["details"])
        self.assertEqual([(r["de"], r["vers"]) for r in d["relations"]["ajoutees"]], [("B", "C")])
        self.assertEqual([(r["de"], r["vers"]) for r in d["relations"]["supprimees"]], [("A", "D")])
        self.assertEqual(d["relations"]["modifiees"][0]["mult_vers"], "1..*")
        self.assertEqual(d["relations"]["modifiees"][0]["avant"]["mult_vers"], "0..*")
        self.assertEqual(d["total"], 6)

    def test_modeles_identiques_aucune_difference(self):
        m = md.depuis_plantuml(CODE, "classe")
        self.assertEqual(md.comparer(m, json.loads(json.dumps(m)))["total"], 0)


class MultipliciteAuxExtremitesTests(TestCase):
    """Les multiplicités restent attachées à CHAQUE extrémité (mult_de = côté source, mult_vers = côté cible) à travers PlantUML."""

    def test_aller_retour_sur_tous_les_types(self):
        for type_rel, op in (("association", "--"), ("composition", "*--"), ("agregation", "o--"), ("dependance", "..>")):
            m = {"version": 1, "type": "classe", "elements": [{"id": "e1", "kind": "class", "nom": "Commande"}, {"id": "e2", "kind": "class", "nom": "Ligne"}],
                 "relations": [{"id": "r1", "de": "e1", "vers": "e2", "type": type_rel, "label": "contient", "mult_de": "1", "mult_vers": "1..*"}]}
            code = md.vers_plantuml(m)
            self.assertIn(f'Commande "1" {op} "1..*" Ligne : contient', code)          # une multiplicité de chaque côté, le nom au milieu
            r = md.depuis_plantuml(code, "classe")["relations"][0]
            self.assertEqual((r["mult_de"], r["mult_vers"], r["label"], r["type"]), ("1", "1..*", "contient", type_rel))

    def test_multiplicite_d_un_seul_cote(self):
        m = {"version": 1, "type": "classe", "elements": [{"id": "e1", "kind": "class", "nom": "A"}, {"id": "e2", "kind": "class", "nom": "B"}],
             "relations": [{"id": "r1", "de": "e1", "vers": "e2", "type": "association", "mult_vers": "0..1"}]}
        r = md.depuis_plantuml(md.vers_plantuml(m), "classe")["relations"][0]
        self.assertEqual((r["mult_de"], r["mult_vers"]), ("", "0..1"))

    def test_l_editeur_pose_les_multiplicites_aux_extremites_et_plus_au_milieu(self):
        """Le rendu est dans le JavaScript (couche .dv-mult-bout) : on vérifie que le code a bien quitté l'étiquette du milieu."""
        from pathlib import Path
        js = (Path(__file__).resolve().parent.parent / "static" / "js" / "diagramme-visuel.js").read_text(encoding="utf8")
        self.assertIn("dv-mult-bout", js)
        self.assertIn("function majMultiplicites", js)
        etiquette = js[js.index("function etiquetteRelation"):js.index("const LARGEUR_CAR")]
        self.assertNotIn("mult_de", etiquette)
        self.assertNotIn("mult_vers", etiquette)


class PageEtOutilsTests(Base):
    def test_page_editeur_contient_le_tiroir_ia_a_quatre_etapes(self):
        html = self.client.get(reverse("diagramme_update", args=[self.p.pk, self.d.pk])).content.decode()
        for repere in ('id="ia-tiroir"', "Améliorer le diagramme avec l'IA", 'data-etape="saisie"', 'data-etape="attente"', 'data-etape="apercu"',
                       'data-etape="erreur"', 'id="ia-appliquer"', 'id="ia-reessayer"', "Réessayer", "Ex : ajoute une classe Paiement"):
            self.assertIn(repere, html, repere)
        self.assertNotIn("ed-panneau-ia", html)                              # l'ancien panneau flottant n'existe plus
        config = json.loads(html.split('id="editeur-config" type="application/json">')[1].split("</script>")[0])
        self.assertIn("proposer", config["urls"])

    def test_chat_sans_recherche_globale_dans_l_en_tete(self):
        r = self.client.get(reverse("chat", args=[self.p.pk]))
        self.assertNotContains(r, "topbar-recherche")
        self.assertContains(r, "data-sans-palette")
        self.assertContains(r, 'id="btn-theme"')                             # le bouton de thème reste
        self.assertContains(r, "Fil d'Ariane")
        self.assertNotContains(self.client.get(reverse("dashboard")), "data-sans-palette")      # ailleurs, Ctrl+K reste actif

    def test_date_relative_et_date_exacte_au_survol(self):
        from datetime import timedelta
        from django.template import Context, Template
        modele = Template("{% load ui %}{{ d|il_y_a }}")
        d = timezone.now() - timedelta(hours=2, minutes=8)
        html = modele.render(Context({"d": d}))
        self.assertIn(">il y a 2 heures<", html)
        self.assertNotIn("minutes", html)
        self.assertIn('title="', html)
        self.assertIn(f'datetime="{d.isoformat()}"', html)
        self.assertIn("à l&#x27;instant</time>", modele.render(Context({"d": timezone.now()})))
        self.assertIn("il y a 3 jours", modele.render(Context({"d": timezone.now() - timedelta(days=3, hours=5)})))
        Projet.objects.filter(pk=self.p.pk).update(updated_at=d)
        r = self.client.get(reverse("projet_list"))
        self.assertContains(r, "il y a 2 heures")
        self.assertNotContains(r, "2 heures, 8 minutes")
        self.assertNotContains(r, "heures, ")
