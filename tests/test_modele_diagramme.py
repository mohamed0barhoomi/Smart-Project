"""Modèle visuel des diagrammes : JSON <-> PlantUML (aller-retour), conversion des anciens diagrammes, versions,
API de l'éditeur visuel, « Améliorer avec l'IA » qui met à jour le modèle, création, migration réversible."""
import json
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
User = get_user_model()   # [integration] modèle utilisateur de l'équipe (UtilisateursApp.User)
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from ai import modele_diagramme as md
from Diagramme_App import services
from Diagramme_App.models import Diagramme
from Projet_App.models import Projet

RESULTATS = Path(__file__).resolve().parent.parent / "scripts" / "resultats"

CLASSES = {"version": 1, "type": "classe", "elements": [
    {"id": "e1", "kind": "class", "nom": "Client", "attributs": [{"v": "-", "nom": "id", "type": "int"}, {"v": "-", "nom": "email", "type": "String"}],
     "methodes": [{"v": "+", "nom": "commander", "params": "panier : Panier", "retour": "Commande"}], "x": 40, "y": 40, "w": 180, "h": 120},
    {"id": "e2", "kind": "class", "nom": "VIP", "x": 40, "y": 240},
    {"id": "e3", "kind": "interface", "nom": "Payable", "methodes": [{"v": "+", "nom": "payer", "params": "", "retour": "void"}]},
    {"id": "e4", "kind": "enum", "nom": "Statut", "valeurs": ["NOUVEAU", "PAYE"]},
    {"id": "e5", "kind": "abstract", "nom": "Document"},
    {"id": "e6", "kind": "class", "nom": "Ligne de commande"},          # nom non identifiant : alias généré
],
    "relations": [
        {"id": "r1", "de": "e1", "vers": "e6", "type": "composition", "label": "contient", "mult_de": "1", "mult_vers": "1..*"},
        {"id": "r2", "de": "e2", "vers": "e1", "type": "heritage"},
        {"id": "r3", "de": "e1", "vers": "e3", "type": "realisation"},
        {"id": "r4", "de": "e1", "vers": "e4", "type": "dependance"},
        {"id": "r5", "de": "e1", "vers": "e5", "type": "agregation", "mult_vers": "0..*"},
    ]}

USECASE = {"version": 1, "type": "usecase", "elements": [
    {"id": "a1", "kind": "actor", "nom": "Client"},
    {"id": "a2", "kind": "actor", "nom": "Admin"},
    {"id": "b1", "kind": "boundary", "nom": "Boutique", "x": 200, "y": 20, "w": 400, "h": 300},
    {"id": "u1", "kind": "usecase", "nom": "Passer commande", "parent": "b1", "x": 40, "y": 60},
    {"id": "u2", "kind": "usecase", "nom": "Payer", "parent": "b1", "x": 40, "y": 160},
    {"id": "u3", "kind": "usecase", "nom": "Gérer le catalogue"},
    {"id": "n1", "kind": "note", "texte": "Règle de gestion"},
],
    "relations": [
        {"id": "r1", "de": "a1", "vers": "u1", "type": "association"},
        {"id": "r2", "de": "u1", "vers": "u2", "type": "include"},
        {"id": "r3", "de": "u3", "vers": "u1", "type": "extend"},
        {"id": "r4", "de": "a2", "vers": "a1", "type": "heritage"},
    ]}


def sans_positions(modele):
    """Pour comparer deux modèles quand les positions ne sont pas conservées."""
    m = json.loads(json.dumps(modele))
    for e in m["elements"]:
        for cle in ("x", "y", "w", "h"):
            e.pop(cle, None)
    return m


def forme(modele):
    """Contenu sémantique d'un modèle : indépendant des identifiants (e1, e2…), de l'ordre et des positions."""
    noms = {e["id"]: e.get("nom") or e.get("texte", "") for e in modele["elements"]}
    elements = sorted((e["kind"], e.get("nom") or e.get("texte", ""), json.dumps(e.get("attributs", [])), json.dumps(e.get("methodes", [])),
                       json.dumps(e.get("valeurs", [])), noms.get(e.get("parent"), "")) for e in modele["elements"])
    rels = sorted((noms[r["de"]], noms[r["vers"]], r["type"], r.get("label", ""), r.get("mult_de", ""), r.get("mult_vers", ""), bool(r.get("oriente")))
                  for r in modele["relations"])
    return elements, rels


class ValidationTests(TestCase):
    def test_modele_valide_et_normalise(self):
        m = md.valider(CLASSES).model_dump(exclude_none=True)
        self.assertEqual(len(m["elements"]), 6)
        self.assertEqual(m["elements"][0]["x"], 40)

    def test_type_attendu_prime(self):
        with self.assertRaises(md.ModeleInvalide):
            md.valider(USECASE, "classe")                   # des acteurs n'existent pas dans un diagramme de classes

    def test_identifiant_en_double_refuse(self):
        m = json.loads(json.dumps(CLASSES)); m["elements"][1]["id"] = "e1"
        with self.assertRaisesRegex(md.ModeleInvalide, "double"):
            md.valider(m)

    def test_relation_vers_element_disparu_ignoree_et_parent_inconnu_retire(self):
        m = json.loads(json.dumps(USECASE))
        m["relations"].append({"id": "r9", "de": "u1", "vers": "fantome", "type": "association"})
        m["elements"][3]["parent"] = "n'importe quoi"
        valide = md.valider(m)
        self.assertEqual(len(valide.relations), 4)
        self.assertIsNone(valide.elements[3].parent)

    def test_guillemets_et_sauts_de_ligne_neutralises(self):
        m = md.valider({"version": 1, "type": "classe", "elements": [{"id": "e1", "kind": "class", "nom": 'Cli"ent\nX'}], "relations": []})
        self.assertNotIn('"', m.elements[0].nom)
        self.assertNotIn("\n", m.elements[0].nom)

    def test_non_dict_refuse(self):
        with self.assertRaises(md.ModeleInvalide):
            md.valider("pas un modèle")


class AllerRetourTests(TestCase):
    def test_classes_json_plantuml_json(self):
        code = md.vers_plantuml(CLASSES)
        self.assertIn('class "Ligne de commande" as e6 {', code)
        self.assertIn('Client "1" *-- "1..*" e6 : contient', code)
        self.assertIn("VIP --|> Client", code)
        self.assertIn("Client ..|> Payable", code)
        self.assertIn("enum Statut {", code)
        retour = md.depuis_plantuml(code, "classe")
        self.assertEqual(forme(retour), forme(CLASSES))

    def test_usecase_json_plantuml_json_avec_frontiere(self):
        code = md.vers_plantuml(USECASE)
        self.assertIn('rectangle "Boutique" {', code)
        self.assertIn("<<include>>", code)
        self.assertIn("<<extend>>", code)
        retour = md.depuis_plantuml(code, "usecase")
        self.assertEqual(forme(retour), forme(USECASE))
        parents = {e["nom"]: next((p["nom"] for p in retour["elements"] if p["id"] == e.get("parent")), None) for e in retour["elements"] if e["kind"] == "usecase"}
        self.assertEqual(parents["Passer commande"], "Boutique")
        self.assertIsNone(parents["Gérer le catalogue"])

    def test_aller_retour_stable(self):
        """JSON -> PlantUML -> JSON -> PlantUML redonne exactement le même code (pas de dérive à chaque ouverture)."""
        for modele, type_d in ((CLASSES, "classe"), (USECASE, "usecase")):
            code1 = md.vers_plantuml(modele)
            code2 = md.vers_plantuml(md.depuis_plantuml(code1, type_d))
            self.assertEqual(code1, code2)

    def test_association_orientee_et_multiplicites_sur_heritage_ignorees(self):
        m = {"version": 1, "type": "classe", "elements": [{"id": "e1", "kind": "class", "nom": "A"}, {"id": "e2", "kind": "class", "nom": "B"}],
             "relations": [{"id": "r1", "de": "e1", "vers": "e2", "type": "association", "oriente": True, "mult_de": "1"},
                           {"id": "r2", "de": "e2", "vers": "e1", "type": "heritage", "mult_de": "1", "mult_vers": "2"}]}
        code = md.vers_plantuml(m)
        self.assertIn('A "1" --> B', code)
        self.assertIn("B --|> A", code)

    def test_positions_ne_changent_pas_le_plantuml(self):
        sans = sans_positions(CLASSES)
        self.assertEqual(md.vers_plantuml(CLASSES), md.vers_plantuml(sans))

    def test_positions_conservees_apres_conversion_du_code(self):
        nouveau = md.depuis_plantuml(md.vers_plantuml(CLASSES).replace("class VIP", "class VIPGold").replace("VIP --", "VIPGold --"), "classe")
        fusion = md.fusionner_positions(nouveau, md.valider(CLASSES).model_dump(exclude_none=True))
        client = next(e for e in fusion["elements"] if e["nom"] == "Client")
        self.assertEqual((client["x"], client["y"], client["w"], client["h"]), (40, 40, 180, 120))
        gold = next(e for e in fusion["elements"] if e["nom"] == "VIPGold")
        self.assertNotIn("x", gold)                               # nouvel élément : placé par la mise en page automatique

    def test_resultats_reels_de_l_ia_se_convertissent_sans_perte(self):
        """Les diagrammes générés par l'IA (scripts/resultats) deviennent un modèle visuel, puis reviennent à l'identique."""
        trouves = 0
        for dossier in sorted(RESULTATS.iterdir()):
            for fichier, type_d in (("classes.puml", "classe"), ("usecase.puml", "usecase")):
                f = dossier / fichier
                if not f.exists():
                    continue
                trouves += 1
                modele = md.depuis_plantuml(f.read_text(encoding="utf-8"), type_d)
                self.assertTrue(modele["elements"], f"{dossier.name}/{fichier}")
                code = md.vers_plantuml(modele)
                self.assertEqual(forme(md.depuis_plantuml(code, type_d)), forme(modele), f"{dossier.name}/{fichier}")
        self.assertGreaterEqual(trouves, 2)


class ConversionAncienDiagrammeTests(TestCase):
    def test_conversion_reussie(self):
        modele, erreur = md.convertir_code("@startuml\nclass A {\n  - id : int\n}\nclass B\nA \"1\" -- \"0..*\" B : possède\n@enduml", "classe")
        self.assertEqual(erreur, "")
        self.assertEqual({e["nom"] for e in modele["elements"]}, {"A", "B"})
        self.assertEqual(modele["relations"][0]["mult_vers"], "0..*")

    def test_ligne_non_prise_en_charge_signalee_avec_son_numero(self):
        modele, erreur = md.convertir_code("@startuml\nclass A\nnamespace x {\n}\n@enduml", "classe")
        self.assertIsNone(modele)
        self.assertIn("ligne 3", erreur)

    def test_code_vide_ou_invalide_ne_plante_pas(self):
        for code in ("", "pas du plantuml", "@startuml\n@enduml"):
            modele, erreur = md.convertir_code(code, "classe")
            self.assertTrue(modele is not None or erreur)

    def test_le_code_original_n_est_jamais_modifie_par_la_conversion(self):
        code = "@startuml\nclass A\nnamespace x {\n}\n@enduml"
        md.convertir_code(code, "classe")
        self.assertEqual(code, "@startuml\nclass A\nnamespace x {\n}\n@enduml")


class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Projet", proprietaire=self.u)
        self.code = md.vers_plantuml(CLASSES)
        self.d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Mon diagramme", code_plantuml=self.code, modele=md.valider(CLASSES).model_dump(exclude_none=True))
        self.client.force_login(self.u)

    def url(self, nom, *args):
        return reverse(nom, args=[self.p.pk, *args])

    def post(self, nom, data, *args):
        return self.client.post(self.url(nom, *args), json.dumps(data), content_type="application/json")


class EditeurVisuelPageTests(Base):
    def config(self, r):
        return r.context["config_editeur"]

    def test_ouverture_avec_modele_enregistre(self):
        r = self.client.get(self.url("diagramme_update", self.d.pk))
        cfg = self.config(r)
        self.assertEqual(cfg["mode_initial"], "visuel")
        self.assertEqual(len(cfg["modele"]["elements"]), 6)
        self.assertEqual(cfg["conversion_erreur"], "")
        html = r.content.decode()
        self.assertIn('id="dv-canvas"', html)
        self.assertIn("vendor/maxgraph/maxgraph.bundle.js", html)
        self.assertIn("Code PlantUML", html)                          # onglet secondaire

    def test_ancien_diagramme_converti_a_l_ouverture_sans_modifier_la_base(self):
        ancien = Diagramme.objects.create(projet=self.p, type_diagramme="usecase", titre="Ancien", code_plantuml=md.vers_plantuml(USECASE))
        cfg = self.config(self.client.get(self.url("diagramme_update", ancien.pk)))
        self.assertEqual(cfg["mode_initial"], "visuel")
        self.assertEqual(len(cfg["modele"]["elements"]), 7)
        ancien.refresh_from_db()
        self.assertIsNone(ancien.modele)                              # conversion paresseuse : rien n'est écrit tant que l'utilisateur n'enregistre pas

    def test_diagramme_non_convertible_s_ouvre_en_mode_code_avec_message(self):
        code = "@startuml\nclass A\nnamespace x {\n}\n@enduml"
        d = Diagramme.objects.create(projet=self.p, type_diagramme="classe", titre="Exotique", code_plantuml=code)
        r = self.client.get(self.url("diagramme_update", d.pk))
        cfg = self.config(r)
        self.assertEqual((cfg["mode_initial"], cfg["modele"]), ("code", None))
        self.assertIn("ligne 3", cfg["conversion_erreur"])
        d.refresh_from_db()
        self.assertEqual(d.code_plantuml, code)                       # aucune perte

    def test_creation_demarre_avec_un_modele_vide_du_bon_type(self):
        cfg = self.config(self.client.get(self.url("diagramme_create"), {"type": "classe"}))
        self.assertEqual(cfg["modele"], {"version": 1, "type": "classe", "elements": [], "relations": []})
        cfg = self.config(self.client.get(self.url("diagramme_create")))
        self.assertEqual(cfg["modele"]["type"], "usecase")


class ApiModeleTests(Base):
    def test_modele_vers_code(self):
        r = self.post("diagramme_modele_code", {"modele": USECASE, "type": "usecase"})
        self.assertEqual(r.json()["code"], md.vers_plantuml(USECASE))

    def test_modele_invalide_refuse_proprement(self):
        r = self.post("diagramme_modele_code", {"modele": {"type": "classe", "elements": [{"id": "x y", "kind": "class"}]}, "type": "classe"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_code_vers_modele_conserve_les_positions(self):
        r = self.post("diagramme_code_modele", {"code": self.code, "type": "classe", "ancien": self.d.modele})
        client = next(e for e in r.json()["modele"]["elements"] if e["nom"] == "Client")
        self.assertEqual((client["x"], client["y"]), (40, 40))

    def test_code_non_convertible_renvoie_un_message_sans_erreur_serveur(self):
        r = self.post("diagramme_code_modele", {"code": "@startuml\nnamespace a {\n}\n@enduml", "type": "classe"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["ok"])
        self.assertIn("ligne", r.json()["erreur"])

    def test_code_sans_balises_refuse(self):
        self.assertEqual(self.post("diagramme_code_modele", {"code": "class A", "type": "classe"}).status_code, 400)

    def test_authentification_et_methode(self):
        self.client.logout()
        self.assertEqual(self.post("diagramme_modele_code", {"modele": CLASSES}).status_code, 302)
        self.client.force_login(self.u)
        self.assertEqual(self.client.get(self.url("diagramme_modele_code")).status_code, 405)


class SauvegardeVisuelleEtVersionsTests(Base):
    def modifie(self):
        m = json.loads(json.dumps(CLASSES))
        m["elements"].append({"id": "e7", "kind": "class", "nom": "Paiement", "x": 400, "y": 40})
        m["relations"].append({"id": "r6", "de": "e1", "vers": "e7", "type": "association", "label": "règle", "mult_de": "1", "mult_vers": "0..*"})
        return m

    def test_sauvegarde_du_modele_genere_le_plantuml(self):
        r = self.post("diagramme_sauvegarder", {"modele": self.modifie(), "titre": "Mon diagramme", "origine": "manuel"}, self.d.pk)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertIn("class Paiement {", data["code"])
        self.assertIn('Client "1" -- "0..*" Paiement : règle', data["code"])
        self.d.refresh_from_db()
        self.assertEqual(self.d.code_plantuml, data["code"])
        self.assertEqual(len(self.d.modele["elements"]), 7)

    def test_positions_seules_sont_enregistrees_dans_l_historique(self):
        """Déplacer un élément ne change pas le PlantUML mais est une vraie modification : le modèle est versionné."""
        m = json.loads(json.dumps(CLASSES)); m["elements"][0]["x"] = 500
        self.post("diagramme_sauvegarder", {"modele": m, "titre": "Mon diagramme", "origine": "manuel"}, self.d.pk)
        self.d.refresh_from_db()
        self.assertEqual(self.d.modele["elements"][0]["x"], 500)
        self.assertEqual(self.d.code_plantuml, self.code)
        self.assertEqual(self.d.versions.count(), 2)

    def test_chaque_version_garde_son_modele_et_la_restauration_le_rend(self):
        self.post("diagramme_sauvegarder", {"modele": self.modifie(), "titre": "Mon diagramme", "origine": "manuel"}, self.d.pk)
        v1 = self.d.versions.get(numero=1)                            # version de base (code d'origine)
        self.assertEqual(v1.code_plantuml, self.code)
        v2 = self.d.versions.get(numero=2)
        self.assertEqual(len(v2.modele["elements"]), 7)               # la version enregistrée garde son modèle visuel
        r = self.client.post(self.url("diagramme_restaurer", self.d.pk, 1), "{}", content_type="application/json")
        data = r.json()
        self.assertEqual(len(data["modele"]["elements"]), 6)
        self.assertEqual(data["code"], self.code)
        self.d.refresh_from_db()
        self.assertIsNone(self.d.modele)                              # version de base sans modèle : reconverti à l'ouverture
        self.assertEqual(self.d.versions.count(), 3)                  # l'historique n'est jamais réécrit

    def test_sauvegarde_du_code_seul_met_le_modele_a_null_puis_conversion_paresseuse(self):
        code = self.code.replace("class Document", "class Document2").replace("0..*\" Document", "0..*\" Document2")
        data = self.post("diagramme_sauvegarder", {"code": code, "titre": "Mon diagramme"}, self.d.pk).json()
        self.assertTrue(data["ok"])
        self.d.refresh_from_db()
        self.assertIsNone(self.d.modele)
        self.assertEqual(len(data["modele"]["elements"]), 6)          # l'éditeur reçoit quand même un modèle converti

    def test_modele_invalide_n_ecrase_rien(self):
        r = self.post("diagramme_sauvegarder", {"modele": {"type": "classe", "elements": "n'importe quoi"}, "titre": "Mon diagramme"}, self.d.pk)
        self.assertEqual(r.status_code, 400)
        self.d.refresh_from_db()
        self.assertEqual(self.d.code_plantuml, self.code)

    def test_service_enregistrer_version_avec_modele(self):
        m = md.valider(self.modifie()).model_dump(exclude_none=True)
        v = services.enregistrer_version(self.d, md.vers_plantuml(m), "manuel", modele=m)
        self.assertEqual(v.numero, 2)
        self.assertEqual(v.modele, m)


class AmeliorerIAModeleTests(Base):
    CODE_IA = None

    def faux(self, plantuml):
        def faux_llm(messages, format_json=False):
            return {"plantuml": plantuml, "resume": "Ajout de Paiement"}, "faux-modele"
        return faux_llm

    def test_l_ia_met_a_jour_le_modele_visuel_et_garde_les_positions(self):
        nouveau = self.code.replace("@enduml", "class Paiement\nClient -- Paiement\n@enduml")
        with patch("ai.llm.appeler_llm", self.faux(nouveau)):
            r = self.post("diagramme_ameliorer", {"instruction": "ajoute une classe Paiement", "modele": self.d.modele}, self.d.pk)
        data = r.json()
        self.assertTrue(data["ok"], data)
        noms = [e["nom"] for e in data["modele"]["elements"]]
        self.assertIn("Paiement", noms)
        client = next(e for e in data["modele"]["elements"] if e["nom"] == "Client")
        self.assertEqual((client["x"], client["y"]), (40, 40))        # positions déjà connues conservées
        self.d.refresh_from_db()
        self.assertEqual(self.d.versions.first().origine, "ia")
        self.assertIsNotNone(self.d.modele)
        self.assertEqual(self.d.versions.first().commentaire, "ajoute une classe Paiement")

    def test_modifications_visuelles_en_cours_sont_sauvegardees_avant_l_ia(self):
        m = json.loads(json.dumps(CLASSES)); m["elements"][0]["x"] = 321
        nouveau = md.vers_plantuml(m).replace("@enduml", "class Z\n@enduml")
        with patch("ai.llm.appeler_llm", self.faux(nouveau)):
            self.post("diagramme_ameliorer", {"instruction": "ajoute une classe Z", "modele": m}, self.d.pk)
        avant = self.d.versions.get(numero=2)
        self.assertEqual(avant.modele["elements"][0]["x"], 321)       # l'état visuel d'avant l'appel est conservé dans l'historique
        self.assertEqual(self.d.versions.count(), 3)

    def test_resultat_ia_non_convertible_reste_utilisable_en_code(self):
        nouveau = self.code.replace("@enduml", "namespace x {\n}\n@enduml")
        with patch("ai.llm.appeler_llm", self.faux(nouveau)):
            data = self.post("diagramme_ameliorer", {"instruction": "ajoute un paquet x", "modele": self.d.modele}, self.d.pk).json()
        self.assertTrue(data["ok"])
        self.assertIsNone(data["modele"])
        self.assertIn("ligne", data["conversion_erreur"])
        self.assertIn("namespace x", data["code"])


class CreationAvecModeleTests(Base):
    def test_formulaire_de_creation_avec_modele_json(self):
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "usecase", "titre": "Cas visuel", "code_plantuml": "", "modele_json": json.dumps(USECASE)})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        d = Diagramme.objects.get(titre="Cas visuel")
        self.assertEqual(d.code_plantuml, md.vers_plantuml(USECASE))
        self.assertEqual(len(d.modele["elements"]), 7)

    def test_creation_en_mode_code_sans_modele(self):
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Cas code", "code_plantuml": "@startuml\nclass A\n@enduml", "modele_json": ""})
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(Diagramme.objects.get(titre="Cas code").modele)

    def test_creation_sans_code_ni_modele_refusee(self):
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Vide", "code_plantuml": "", "modele_json": ""})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Diagramme.objects.filter(titre="Vide").exists())

    def test_modele_json_invalide_affiche_une_erreur(self):
        r = self.client.post(self.url("diagramme_create"), {"type_diagramme": "classe", "titre": "Casse", "code_plantuml": "", "modele_json": "{pas du json"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Modèle du diagramme invalide")

    def test_formulaire_classique_enregistre_via_historique_avec_modele(self):
        m = json.loads(json.dumps(CLASSES)); m["elements"][1]["nom"] = "VIPGold"
        r = self.client.post(self.url("diagramme_update", self.d.pk), {"type_diagramme": "classe", "titre": "Mon diagramme", "code_plantuml": "", "modele_json": json.dumps(m)})
        self.assertEqual(r.status_code, 302)
        self.d.refresh_from_db()
        self.assertIn("VIPGold", self.d.code_plantuml)
        self.assertEqual(self.d.versions.count(), 2)


class AffichageEtExportTests(Base):
    def test_export_puml_reflete_le_code_genere_par_le_modele(self):
        r = self.client.get(self.url("diagramme_export", self.d.pk, "puml"))
        self.assertEqual(r.content.decode(), self.code)

    def test_pages_de_liste_et_detail(self):
        self.assertContains(self.client.get(self.url("diagramme_list")), "Mon diagramme")
        self.assertContains(self.client.get(self.url("diagramme_detail", self.d.pk)), "Ouvrir dans l'éditeur")


def _noeud(executor, app, prefixe):
    return next((a, n) for (a, n) in executor.loader.graph.nodes if a == app and n.startswith(prefixe))


def _colonnes(table):
    return {c.name for c in connection.introspection.get_table_description(connection.cursor(), table)}


class MigrationReversibleTests(TransactionTestCase):
    """Les migrations 0004 (champ « modele ») et 0005 (traçabilité) s'appliquent et se retirent sans toucher au reste des données."""

    def test_aller_retour_migration(self):
        app = "Diagramme_App"
        executor = MigrationExecutor(connection)
        dernier = executor.loader.graph.leaf_nodes(app)[0]
        executor.migrate([_noeud(executor, app, "0003_")])
        self.assertNotIn("modele", _colonnes("Diagramme_App_diagramme"))
        executor = MigrationExecutor(connection)
        executor.migrate([dernier])
        self.assertIn("modele", _colonnes("Diagramme_App_diagramme"))

    def test_migration_tracabilite_reversible(self):
        app = "Diagramme_App"
        executor = MigrationExecutor(connection)
        dernier = executor.loader.graph.leaf_nodes(app)[0]
        executor.migrate([_noeud(executor, app, "0004_")])
        self.assertNotIn("suivi_besoins", _colonnes("Diagramme_App_diagramme"))
        self.assertNotIn("Diagramme_App_lientracabilite", connection.introspection.table_names())
        executor = MigrationExecutor(connection)
        executor.migrate([dernier])
        self.assertIn("suivi_besoins", _colonnes("Diagramme_App_diagramme"))
        self.assertIn("Diagramme_App_lientracabilite", connection.introspection.table_names())
