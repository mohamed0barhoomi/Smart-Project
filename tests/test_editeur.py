"""Tests de l'éditeur de diagrammes : versions, restauration, exports, rendu avec secours, action IA (LLM simulé)."""
import json
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ai import amelioration, plantuml
from ai.pipeline import PipelineError
from Chat_App.groq_client import ErreurLLM
from Diagramme_App import services
from Diagramme_App.models import Diagramme, DiagrammeVersion
from Projet_App.models import Projet

CODE = "@startuml\nclass A\nclass B\nA -- B\n@enduml"
CODE2 = "@startuml\nclass A\nclass B\nclass C\nA -- B\nB -- C\n@enduml"
INVALIDE = "@startuml\nclass A\nclass B\nA --> --> B\n@enduml"
JAR = skipUnless(plantuml.jar_disponible(), "plantuml.jar ou Java absent")


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Projet", proprietaire=self.u)
        self.d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Mon diagramme", code_plantuml=CODE)
        self.client.force_login(self.u)

    def url(self, name, *args):
        return reverse(name, args=[self.p.pk, *args])

    def post_json(self, name, data, *args):
        return self.client.post(self.url(name, *args), json.dumps(data), content_type="application/json")


class VersionsTests(Base):
    def test_version_initiale_automatique(self):
        v = self.d.versions.get()
        self.assertEqual((v.numero, v.origine, v.code_plantuml), (1, "initiale", CODE))

    def test_enregistrement_manuel_cree_une_version_et_met_a_jour_le_diagramme(self):
        v = services.enregistrer_version(self.d, CODE2, "manuel")
        self.d.refresh_from_db()
        self.assertEqual((v.numero, self.d.code_plantuml), (2, CODE2))
        self.assertEqual(self.d.versions.count(), 2)

    def test_rien_ne_change_pas_de_version(self):
        self.assertIsNone(services.enregistrer_version(self.d, CODE, "manuel"))
        self.assertEqual(self.d.versions.count(), 1)

    def test_sauvegardes_auto_fusionnees_puis_nouvelle_version_apres_delai(self):
        services.enregistrer_version(self.d, CODE2, "auto")
        services.enregistrer_version(self.d, CODE2.replace("@enduml", "' note\n@enduml"), "auto")
        self.assertEqual(self.d.versions.count(), 2)                     # fusion : v2 mise à jour
        self.assertIn("note", self.d.versions.first().code_plantuml)
        DiagrammeVersion.objects.filter(numero=2).update(created_at=timezone.now() - timedelta(minutes=30))
        services.enregistrer_version(self.d, CODE, "auto")
        self.assertEqual(self.d.versions.count(), 3)

    def test_restauration_cree_une_nouvelle_version_sans_reecrire_l_historique(self):
        services.enregistrer_version(self.d, CODE2, "manuel")
        r = self.client.post(self.url("diagramme_restaurer", self.d.pk, 1))
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["code"], CODE)
        self.d.refresh_from_db()
        self.assertEqual(self.d.code_plantuml, CODE)
        self.assertEqual([v.numero for v in self.d.versions.all()], [3, 2, 1])
        self.assertEqual(self.d.versions.get(numero=3).origine, "restauration")
        self.assertEqual(self.d.versions.get(numero=2).code_plantuml, CODE2)       # l'ancienne reste intacte

    def test_restauration_version_inconnue(self):
        self.assertEqual(self.client.post(self.url("diagramme_restaurer", self.d.pk, 99)).status_code, 404)

    def test_liste_des_versions(self):
        services.enregistrer_version(self.d, CODE2, "ia", commentaire="ajoute C")
        data = self.client.get(self.url("diagramme_versions", self.d.pk)).json()
        self.assertEqual([v["numero"] for v in data["versions"]], [2, 1])
        self.assertTrue(data["versions"][0]["courante"] and not data["versions"][1]["courante"])
        self.assertEqual(data["versions"][0]["commentaire"], "ajoute C")

    def test_ancien_diagramme_sans_historique(self):
        """Un diagramme créé avant la fonctionnalité (aucune version) s'ouvre dans l'éditeur et reçoit sa version 1."""
        self.d.versions.all().delete()
        r = self.client.get(self.url("diagramme_update", self.d.pk))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "class A")                                 # le code est chargé dans l'éditeur
        self.assertEqual(self.d.versions.count(), 1)
        self.assertContains(r, 'id="editeur-config"')

    def test_formulaire_classique_passe_par_l_historique(self):
        r = self.client.post(self.url("diagramme_update", self.d.pk),
                             {"type_diagramme": "classe", "titre": "Renommé", "code_plantuml": CODE2})
        self.assertRedirects(r, self.url("diagramme_detail", self.d.pk))
        self.d.refresh_from_db()
        self.assertEqual((self.d.titre, self.d.code_plantuml), ("Renommé", CODE2))
        self.assertEqual(self.d.versions.count(), 2)

    def test_creation_page_editeur(self):
        r = self.client.get(self.url("diagramme_create"), {"type": "usecase"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'data-mode="creation"')
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Nouveau", "code_plantuml": CODE})
        d = Diagramme.objects.get(titre="Nouveau")
        self.assertEqual(d.versions.count(), 1)


class SauvegardeTests(Base):
    def test_sauvegarde_manuelle_et_auto(self):
        r = self.post_json("diagramme_sauvegarder", {"code": CODE2, "titre": "Titre", "origine": "manuel"}, self.d.pk)
        data = r.json()
        self.assertEqual((data["ok"], data["version"], data["nb_versions"]), (True, 2, 2))
        r = self.post_json("diagramme_sauvegarder", {"code": CODE2.replace("@enduml", "' x\n@enduml"), "origine": "auto"}, self.d.pk)
        self.assertEqual(r.json()["version"], 3)
        self.d.refresh_from_db()
        self.assertEqual(self.d.titre, "Titre")

    def test_validation(self):
        r = self.post_json("diagramme_sauvegarder", {"code": "class A"}, self.d.pk)
        self.assertEqual((r.status_code, r.json()["ok"]), (400, False))
        r = self.post_json("diagramme_sauvegarder", {"code": CODE, "titre": "ab"}, self.d.pk)
        self.assertEqual(r.status_code, 400)

    def test_un_code_avec_erreur_de_syntaxe_peut_etre_sauvegarde_comme_brouillon(self):
        r = self.post_json("diagramme_sauvegarder", {"code": INVALIDE, "origine": "auto"}, self.d.pk)
        self.assertTrue(r.json()["ok"])

    def test_isolation_entre_utilisateurs(self):
        self.client.force_login(User.objects.create_user("bob", "b@x.fr", "pw12345678"))
        for name in ("diagramme_sauvegarder", "diagramme_ameliorer"):
            self.assertEqual(self.post_json(name, {"code": CODE}, self.d.pk).status_code, 404)
        for name, args in (("diagramme_versions", (self.d.pk,)), ("diagramme_export", (self.d.pk, "puml"))):
            self.assertEqual(self.client.get(self.url(name, *args)).status_code, 404)
        self.assertEqual(self.post_json("diagramme_apercu", {"code": CODE}).status_code, 404)

    def test_login_requis(self):
        self.client.logout()
        self.assertEqual(self.post_json("diagramme_sauvegarder", {"code": CODE}, self.d.pk).status_code, 302)

    def test_get_interdit_sur_les_actions(self):
        self.assertEqual(self.client.get(self.url("diagramme_sauvegarder", self.d.pk)).status_code, 405)


class RenduTests(Base):
    @JAR
    def test_apercu_valide_et_invalide(self):
        r = self.post_json("diagramme_apercu", {"code": CODE}).json()
        self.assertTrue(r["ok"])
        self.assertTrue(r["image"].startswith("data:image/svg+xml;base64,"))
        self.assertIn(r["moteur"], ("smetana", "graphviz"))
        r = self.post_json("diagramme_apercu", {"code": INVALIDE}).json()
        self.assertFalse(r["ok"])
        self.assertEqual(r["ligne"], 4)                                  # numéro de ligne exact de la faute

    @JAR
    def test_numero_de_ligne_de_verifier(self):
        v = plantuml.verifier(INVALIDE)
        self.assertEqual((v.valide, v.ligne), (False, 4))

    def test_code_sans_balises(self):
        r = plantuml.rendre("class A")
        self.assertFalse(r.ok)

    def test_secours_plantuml_com_quand_le_jar_est_absent(self):
        class Rep:
            status_code = 200
            content = b"<svg>serveur</svg>"
            def raise_for_status(self): pass
        with self.settings(PLANTUML_JAR="/inexistant.jar"), patch("requests.get", return_value=Rep()) as get:
            plantuml._cache.clear()
            r = plantuml.rendre(CODE, "svg")
        self.assertTrue(r.ok)
        self.assertEqual((r.moteur, r.contenu), ("plantuml.com", b"<svg>serveur</svg>"))
        self.assertIn("~h" + CODE.encode().hex(), get.call_args[0][0])

    def test_secours_quand_le_jar_plante(self):
        class Rep:
            status_code = 200
            content = b"PNG"
            def raise_for_status(self): pass
        with patch("ai.plantuml.jar_disponible", return_value=True), \
                patch("ai.plantuml.subprocess.run", side_effect=OSError("java introuvable")), \
                patch("requests.get", return_value=Rep()):
            plantuml._cache.clear()
            r = plantuml.rendre(CODE + " ", "png")
        self.assertEqual((r.ok, r.moteur), (True, "plantuml.com"))

    def test_pdf_indisponible_sans_jar_et_reseau_coupe(self):
        with self.settings(PLANTUML_JAR="/inexistant.jar"):
            plantuml._cache.clear()
            self.assertFalse(plantuml.rendre(CODE, "pdf").ok)
            with patch("requests.get", side_effect=OSError("réseau coupé")):
                r = plantuml.rendre(CODE, "svg")
        self.assertFalse(r.ok)
        self.assertIn("impossible", r.erreur)

    def test_choix_du_moteur_local(self):
        with self.settings(PLANTUML_LAYOUT="smetana"):
            self.assertEqual(plantuml.moteur_local(), "smetana")
        with self.settings(PLANTUML_LAYOUT="auto"), patch("ai.plantuml.graphviz_disponible", return_value=True):
            self.assertEqual(plantuml.moteur_local(), "graphviz")
        with self.settings(PLANTUML_LAYOUT="auto"), patch("ai.plantuml.graphviz_disponible", return_value=False):
            self.assertEqual(plantuml.moteur_local(), "smetana")

    def test_chemin_dot_reglage_et_dossier_windows(self):
        with self.settings(GRAPHVIZ_DOT="C:/nulle/part/dot.exe"), patch("ai.plantuml.shutil.which", return_value=None),                 patch("ai.plantuml.Path.glob", return_value=[]):
            self.assertIsNone(plantuml.chemin_dot())
            self.assertFalse(plantuml.graphviz_disponible())
        with self.settings(GRAPHVIZ_DOT="C:/g/dot.exe"), patch("ai.plantuml.shutil.which", return_value="C:/g/dot.exe"):
            self.assertEqual(plantuml.chemin_dot(), "C:/g/dot.exe")

    def test_ordre_de_secours_graphviz_puis_smetana_puis_serveur(self):
        essais = []

        def faux_local(code, fmt, moteur):
            essais.append(moteur)
            if moteur == "graphviz":
                raise OSError("dot en panne")
            return plantuml.Rendu(True, b"<svg/>", moteur=moteur)

        plantuml._cache.clear()
        with self.settings(PLANTUML_LAYOUT="graphviz"), patch("ai.plantuml.jar_disponible", return_value=True),                 patch("ai.plantuml._rendre_local", faux_local):
            r = plantuml.rendre(CODE, "svg")
        self.assertEqual(essais, ["graphviz", "smetana"])
        self.assertEqual(r.moteur, "smetana")
        plantuml._cache.clear()

        def tout_echoue(code, fmt, moteur):
            raise OSError("java absent")
        with self.settings(PLANTUML_LAYOUT="graphviz"), patch("ai.plantuml.jar_disponible", return_value=True),                 patch("ai.plantuml._rendre_local", tout_echoue),                 patch("ai.plantuml._rendre_serveur", return_value=plantuml.Rendu(True, b"<svg/>", moteur="plantuml.com")):
            self.assertEqual(plantuml.rendre(CODE, "svg").moteur, "plantuml.com")
        plantuml._cache.clear()

    @skipUnless(plantuml.jar_disponible() and plantuml.graphviz_disponible(), "plantuml.jar ou Graphviz absent")
    def test_graphviz_reellement_utilise_pour_svg_png_pdf(self):
        plantuml._cache.clear()
        with self.settings(PLANTUML_LAYOUT="auto"):
            for fmt in ("svg", "png", "pdf"):
                r = plantuml.rendre(CODE, fmt)
                self.assertTrue(r.ok, r.erreur)
                self.assertEqual(r.moteur, "graphviz")


class ExportTests(Base):
    def test_export_puml(self):
        r = self.client.get(self.url("diagramme_export", self.d.pk, "puml"))
        self.assertEqual(r.content.decode(), CODE)
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="mon-diagramme.puml"')

    @JAR
    def test_exports_binaires(self):
        for fmt, signature, mime in (("png", b"\x89PNG", "image/png"), ("svg", b"<svg", "image/svg+xml"), ("pdf", b"%PDF", "application/pdf")):
            r = self.client.get(self.url("diagramme_export", self.d.pk, fmt))
            self.assertEqual(r.status_code, 200, fmt)
            self.assertEqual(r["Content-Type"], mime)
            self.assertTrue(r.content.startswith(signature) or signature in r.content[:100], fmt)
            self.assertIn(f"mon-diagramme.{fmt}", r["Content-Disposition"])

    @JAR
    def test_inline_pour_affichage_dans_une_page(self):
        r = self.client.get(self.url("diagramme_export", self.d.pk, "svg") + "?inline=1")
        self.assertTrue(r["Content-Disposition"].startswith("inline"))

    @JAR
    def test_export_code_invalide_refuse(self):
        Diagramme.objects.filter(pk=self.d.pk).update(code_plantuml=INVALIDE)
        r = self.client.get(self.url("diagramme_export", self.d.pk, "png"))
        self.assertEqual(r.status_code, 422)
        self.assertIn("Syntax", r.content.decode())

    def test_format_inconnu(self):
        self.assertEqual(self.client.get(self.url("diagramme_export", self.d.pk, "gif")).status_code, 404)

    @JAR
    def test_pages_detail_et_liste_utilisent_le_rendu_local(self):
        r = self.client.get(self.url("diagramme_detail", self.d.pk))
        self.assertContains(r, self.url("diagramme_export", self.d.pk, "svg") + "?inline=1")
        self.assertContains(r, "plantuml.com")                           # lien de secours conservé
        self.assertContains(self.client.get(self.url("diagramme_list")), "inline=1")


class AmeliorationIATests(Base):
    @staticmethod
    def faux_llm(*reponses):
        liste = list(reponses)
        appels = []

        def faux(messages, format_json=False):
            appels.append(messages)
            return (liste.pop(0) if len(liste) > 1 else liste[0]), "faux-modele"
        faux.appels = appels
        return faux

    def ameliorer(self, faux, instruction="ajoute une classe C liée à B", code=None):
        with patch("ai.llm.appeler_llm", faux):
            return self.post_json("diagramme_ameliorer", {"instruction": instruction, "code": code or CODE}, self.d.pk)

    @JAR
    def test_cree_une_nouvelle_version_sans_ecraser(self):
        r = self.ameliorer(self.faux_llm({"plantuml": CODE2, "resume": "Ajout de C"}))
        data = r.json()
        self.assertTrue(data["ok"], data)
        self.assertEqual((data["version"], data["resume"]), (2, "Ajout de C"))
        self.d.refresh_from_db()
        self.assertEqual(self.d.code_plantuml, CODE2)
        v = self.d.versions.get(numero=2)
        self.assertEqual((v.origine, v.commentaire), ("ia", "ajoute une classe C liée à B"))
        self.assertEqual(self.d.versions.get(numero=1).code_plantuml, CODE)      # l'original reste dans l'historique

    @JAR
    def test_les_modifications_non_enregistrees_sont_sauvegardees_avant(self):
        brouillon = CODE.replace("@enduml", "' brouillon\n@enduml")
        r = self.ameliorer(self.faux_llm({"plantuml": CODE2}), code=brouillon)
        self.assertTrue(r.json()["ok"])
        codes = [v.code_plantuml for v in self.d.versions.order_by("numero")]
        self.assertEqual(codes[1], brouillon)                                    # v2 = brouillon, v3 = résultat IA
        self.assertEqual(codes[2], CODE2)

    @JAR
    def test_auto_correction_puis_succes(self):
        faux = self.faux_llm({"plantuml": INVALIDE}, {"plantuml": CODE2})
        data = self.ameliorer(faux).json()
        self.assertTrue(data["ok"])
        self.assertEqual(len(faux.appels), 2)
        self.assertIn("ligne 4", faux.appels[1][-1]["content"])                  # l'erreur précise est renvoyée au LLM

    @JAR
    def test_trois_echecs_ne_modifient_rien(self):
        faux = self.faux_llm({"plantuml": INVALIDE})
        r = self.ameliorer(faux)
        self.assertEqual(r.status_code, 422)
        self.assertIn("3 tentatives", r.json()["erreur"])
        self.assertEqual(len(faux.appels), 3)
        self.d.refresh_from_db()
        self.assertEqual(self.d.code_plantuml, CODE)
        self.assertEqual(self.d.versions.count(), 1)

    @JAR
    def test_aucune_modification_refusee(self):
        r = self.ameliorer(self.faux_llm({"plantuml": CODE}))
        self.assertEqual(r.status_code, 422)
        self.assertIn("aucune modification", r.json()["erreur"])

    def test_erreur_api(self):
        def panne(messages, format_json=False):
            raise ErreurLLM("hors ligne")
        with patch("ai.llm.appeler_llm", panne):
            r = self.post_json("diagramme_ameliorer", {"instruction": "ajoute une classe C", "code": CODE}, self.d.pk)
        self.assertEqual(r.status_code, 503)
        self.assertIn("hors ligne", r.json()["erreur"])

    def test_validation_des_entrees(self):
        self.assertEqual(self.post_json("diagramme_ameliorer", {"instruction": "ab"}, self.d.pk).status_code, 400)
        self.assertEqual(self.post_json("diagramme_ameliorer", {"instruction": "ajoute une classe", "code": "n'importe quoi"}, self.d.pk).status_code, 400)

    def test_reponse_ia_hors_schema_est_retentee(self):
        faux = self.faux_llm({"texte": "pas le bon format"}, {"plantuml": CODE2})
        with patch("ai.amelioration.plantuml.verifier", return_value=plantuml.Verification(True)):
            data = self.ameliorer(faux).json()
        self.assertTrue(data["ok"])
        self.assertEqual(len(faux.appels), 2)

    def test_fences_markdown_retirees(self):
        faux = self.faux_llm({"plantuml": "```plantuml\n" + CODE2 + "\n```"})
        with patch("ai.amelioration.plantuml.verifier", return_value=plantuml.Verification(True)):
            res = None
            with patch("ai.llm.appeler_llm", faux):
                res = amelioration.ameliorer(CODE, "ajoute C")
        self.assertEqual(res.plantuml, CODE2)

    def test_pipeline_error_si_invalide_apres_3_essais_unitaire(self):
        faux = self.faux_llm({"plantuml": CODE2})
        with patch("ai.llm.appeler_llm", faux), patch("ai.amelioration.plantuml.verifier",
                                                       return_value=plantuml.Verification(False, "boom", 2)):
            with self.assertRaises(PipelineError):
                amelioration.ameliorer(CODE, "ajoute C")
        self.assertEqual(len(faux.appels), 3)
