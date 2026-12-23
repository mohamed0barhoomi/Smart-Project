"""Recette du module Gestion Scrum (API /api/…) : sécurité, user stories, epics, sprints, tâches, Planning Poker.

Chaque test décrit une règle métier ou un cas limite ; ils servent de non-régression au module scrum_core.
"""
import datetime as dt
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from scrum_core.models import (Epic, PlanningPokerSession, Project, ProjectMember, Sprint, SprintStatus, StoryStatus,
                               Task, TaskStatus, UserStory)

User = get_user_model()
J = "application/json"


class BaseScrum(TestCase):
    def setUp(self):
        self.po = User.objects.create_user("po", "po@test.tn", "x")
        self.dev = User.objects.create_user("dev", "dev@test.tn", "x")
        self.autre = User.objects.create_user("autre", "autre@test.tn", "x")
        self.client.force_login(self.po)
        r = self.client.post("/api/projects/", {"key": "bu", "name": "Bibliothèque"}, content_type=J)
        self.assertEqual(r.status_code, 201, r.content)
        self.projet = Project.objects.get(pk=r.json()["id"])
        ProjectMember.objects.create(user=self.dev, project=self.projet, role="DEV")

    def story(self, **kw):
        donnees = {"project": self.projet.id, "title": "Réserver un livre", "persona": "étudiant",
                   "action": "réserver un exemplaire disponible", "benefit": "être sûr de le trouver au guichet",
                   "story_points": 5, "priority": 75}
        donnees.update(kw)
        return self.client.post("/api/stories/", donnees, content_type=J)

    def sprint(self, numero=1, **kw):
        donnees = {"project": self.projet.id, "name": f"Sprint {numero}", "sprint_number": numero,
                   "start_date": "2026-12-01", "end_date": "2026-12-14"}
        donnees.update(kw)
        return self.client.post("/api/sprints/", donnees, content_type=J)


class SecuriteTests(BaseScrum):
    def test_api_refusee_sans_connexion(self):
        self.client.logout()
        for url in ["/api/projects/", "/api/stories/", "/api/users/", "/api/tasks/", "/api/epics/"]:
            self.assertIn(self.client.get(url).status_code, (401, 403), url)
        r = self.client.post("/api/projects/reset_data/")
        self.assertIn(r.status_code, (401, 403))
        self.assertTrue(Project.objects.exists())

    def test_createur_devient_product_owner(self):
        m = ProjectMember.objects.get(project=self.projet, user=self.po)
        self.assertEqual(m.role, "PO")

    def test_un_autre_utilisateur_ne_voit_pas_le_projet(self):
        self.story()
        self.client.force_login(self.autre)
        self.assertEqual(self.client.get("/api/projects/").json(), [])
        self.assertEqual(self.client.get("/api/stories/").json(), [])
        self.assertEqual(self.client.get(f"/api/projects/{self.projet.id}/").status_code, 404)
        r = self.client.post("/api/stories/", {"project": self.projet.id, "title": "x", "action": "a", "benefit": "b"},
                             content_type=J)
        self.assertEqual(r.status_code, 400)

    def test_reset_ne_supprime_que_ses_propres_projets(self):
        self.client.force_login(self.autre)
        self.client.post("/api/projects/", {"key": "AU", "name": "Autre"}, content_type=J)
        self.client.post("/api/projects/reset_data/")
        self.assertTrue(Project.objects.filter(pk=self.projet.pk).exists())
        self.assertFalse(Project.objects.filter(key="AU").exists())

    def test_nommer_un_sprint_socle_technique_ne_vide_plus_la_base(self):
        self.sprint(name="Socle Technique")
        self.client.get("/api/projects/")
        self.assertTrue(Project.objects.filter(pk=self.projet.pk).exists())

    def test_seul_le_po_supprime_le_projet(self):
        self.client.force_login(self.dev)
        self.assertEqual(self.client.delete(f"/api/projects/{self.projet.id}/").status_code, 403)
        self.client.force_login(self.po)
        self.assertEqual(self.client.delete(f"/api/projects/{self.projet.id}/").status_code, 204)

    def test_liste_des_utilisateurs_sans_email_des_inconnus(self):
        donnees = self.client.get("/api/users/").json()
        self.assertTrue(all("email" not in u for u in donnees))


class ProjetTests(BaseScrum):
    def test_cle_normalisee_et_unique(self):
        self.assertEqual(self.projet.key, "BU")
        r = self.client.post("/api/projects/", {"key": "BU", "name": "Doublon"}, content_type=J)
        self.assertEqual(r.status_code, 400)
        self.assertIn("déjà utilisée", r.json()["key"][0])
        r = self.client.post("/api/projects/", {"key": "B U!", "name": "Invalide"}, content_type=J)
        self.assertEqual(r.status_code, 400)


class UserStoryTests(BaseScrum):
    def test_creation_valide_et_code_sequentiel(self):
        r = self.story()
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual(d["code"], "BU-1")
        self.assertEqual(d["status"], "BACKLOG")
        self.assertEqual(d["narrative"], "En tant qu'étudiant, je veux réserver un exemplaire disponible "
                                         "afin d'être sûr de le trouver au guichet.")

    def test_code_unique_apres_suppression(self):
        ids = [self.story(title=f"S{i}").json()["id"] for i in range(3)]
        self.client.delete(f"/api/stories/{ids[0]}/")
        r = self.story(title="S4")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["code"], "BU-4")

    def test_persona_nettoye(self):
        d = self.story(persona="En tant qu'étudiant").json()
        self.assertEqual(d["persona"], "étudiant")
        d = self.story(persona="  en tant que   bibliothécaire ").json()
        self.assertEqual(d["persona"], "bibliothécaire")
        self.assertTrue(d["narrative"].startswith("En tant que bibliothécaire, je veux"))

    def test_je_veux_et_afin_de_nettoyes(self):
        d = self.story(action="Je veux réserver un livre", benefit="afin de gagner du temps").json()
        self.assertEqual(d["action"], "réserver un livre")
        self.assertEqual(d["benefit"], "gagner du temps")

    def test_champs_obligatoires(self):
        for champ in ("title", "persona", "action", "benefit"):
            r = self.story(**{champ: "   "})
            self.assertEqual(r.status_code, 400, champ)
            self.assertIn(champ, r.json())

    def test_points_fibonacci_uniquement(self):
        self.assertEqual(self.story(story_points=4).status_code, 400)
        self.assertEqual(self.story(story_points=13).status_code, 201)
        self.assertEqual(self.story(story_points=0).status_code, 201)  # 0 = pas encore estimée

    def test_priorite_bornee(self):
        self.assertEqual(self.story(priority=0).status_code, 400)
        self.assertEqual(self.story(priority=101).status_code, 400)
        d = self.story(priority=100).json()
        self.assertEqual(d["priority_label"], "Critique")

    def test_sprint_d_un_autre_projet_refuse(self):
        self.client.post("/api/projects/", {"key": "XX", "name": "Autre"}, content_type=J)
        autre = Project.objects.get(key="XX")
        sp = Sprint.objects.create(project=autre, name="S", sprint_number=1,
                                   start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 1, 10))
        r = self.story(sprint=sp.id)
        self.assertEqual(r.status_code, 400)

    def test_sprint_cloture_refuse(self):
        sp = self.sprint().json()
        Sprint.objects.filter(pk=sp["id"]).update(status=SprintStatus.COMPLETED)
        self.assertEqual(self.story(sprint=sp["id"]).status_code, 400)

    def test_statut_coherent_avec_le_sprint(self):
        d = self.story(status="IN_PROGRESS").json()        # sans sprint -> reste au backlog
        self.assertEqual(d["status"], "BACKLOG")
        sp = self.sprint().json()
        d = self.story(sprint=sp["id"]).json()              # planifiée -> À faire
        self.assertEqual(d["status"], "TODO")

    def test_criteres_et_definition_of_ready(self):
        d = self.story(acceptance_criteria="").json()
        self.assertFalse(d["is_ready"])
        self.assertIn("critères d'acceptation", " ".join(d["ready_missing"]))
        d = self.story(acceptance_criteria="Étant donné un livre disponible\nQuand je le réserve\n"
                                            "Alors il est bloqué 48 h à mon nom").json()
        self.assertTrue(d["is_ready"], d["ready_missing"])
        self.assertEqual(d["criteria_count"], 1)
        d = self.story(story_points=0, acceptance_criteria="- le livre est réservé").json()
        self.assertFalse(d["is_ready"])

    def test_story_trop_grosse_signalee(self):
        d = self.story(story_points=21, acceptance_criteria="- ok").json()
        self.assertFalse(d["is_ready"])
        self.assertTrue(any("découper" in m for m in d["ready_missing"]))

    def test_reordonner_le_backlog(self):
        ids = [self.story(title=f"S{i}").json()["id"] for i in range(3)]
        r = self.client.post("/api/stories/reorder/", {"project": self.projet.id, "ids": ids[::-1]}, content_type=J)
        self.assertEqual(r.status_code, 200, r.content)
        ordre = list(UserStory.objects.filter(project=self.projet).order_by("order").values_list("id", flat=True))
        self.assertEqual(ordre, ids[::-1])

    def test_assigner_et_retirer_du_sprint(self):
        st = self.story().json()
        sp = self.sprint().json()
        d = self.client.post(f"/api/stories/{st['id']}/assign_sprint/", {"sprint_id": sp["id"]}, content_type=J).json()
        self.assertEqual((d["sprint"], d["status"]), (sp["id"], "TODO"))
        d = self.client.post(f"/api/stories/{st['id']}/assign_sprint/", {"sprint_id": None}, content_type=J).json()
        self.assertEqual((d["sprint"], d["status"]), (None, "BACKLOG"))

    def test_dupliquer(self):
        st = self.story(acceptance_criteria="- a").json()
        r = self.client.post(f"/api/stories/{st['id']}/duplicate/")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["title"], "Réserver un livre (copie)")
        self.assertEqual(r.json()["status"], "BACKLOG")


class EpicTests(BaseScrum):
    def test_crud_et_progression(self):
        r = self.client.post("/api/epics/", {"project": self.projet.id, "title": "Réservations"}, content_type=J)
        self.assertEqual(r.status_code, 201, r.content)
        epic = r.json()
        self.assertEqual(epic["code"], "BU-E1")
        self.story(epic=epic["id"], story_points=5)
        st = self.story(epic=epic["id"], story_points=3).json()
        UserStory.objects.filter(pk=st["id"]).update(status=StoryStatus.DONE)
        e = self.client.get(f"/api/epics/{epic['id']}/").json()
        self.assertEqual((e["stories_count"], e["total_points"], e["done_points"]), (2, 8, 3))

    def test_epic_d_un_autre_projet_refusee(self):
        self.client.post("/api/projects/", {"key": "XX", "name": "Autre"}, content_type=J)
        autre = Project.objects.get(key="XX")
        epic = Epic.objects.create(project=autre, title="E")
        self.assertEqual(self.story(epic=epic.id).status_code, 400)

    def test_supprimer_une_epic_garde_les_stories(self):
        epic = self.client.post("/api/epics/", {"project": self.projet.id, "title": "E"}, content_type=J).json()
        st = self.story(epic=epic["id"]).json()
        self.client.delete(f"/api/epics/{epic['id']}/")
        self.assertIsNone(UserStory.objects.get(pk=st["id"]).epic_id)


class SprintTests(BaseScrum):
    def test_dates_et_sprint_actif_unique(self):
        self.assertEqual(self.sprint(end_date="2026-11-30").status_code, 400)
        s1 = self.sprint(1).json()
        s2 = self.sprint(2, start_date="2026-12-15", end_date="2026-12-28").json()
        self.assertEqual(self.client.post(f"/api/sprints/{s1['id']}/start/").status_code, 200)
        self.assertEqual(self.client.post(f"/api/sprints/{s2['id']}/start/").status_code, 400)

    def test_numero_de_sprint_unique_message_clair(self):
        self.sprint(1)
        r = self.sprint(1)
        self.assertEqual(r.status_code, 400)

    def test_velocite_ne_compte_que_les_stories_terminees(self):
        sp = self.sprint().json()
        a = self.story(sprint=sp["id"], story_points=5).json()
        self.story(sprint=sp["id"], story_points=8)
        UserStory.objects.filter(pk=a["id"]).update(status=StoryStatus.DONE)
        self.client.post(f"/api/sprints/{sp['id']}/start/")
        r = self.client.post(f"/api/sprints/{sp['id']}/close/").json()
        self.assertEqual(r["velocity_achieved"], 5)
        self.assertEqual(UserStory.objects.filter(sprint__isnull=True, status="BACKLOG").count(), 1)

    def test_sprint_vide_vaut_zero_point(self):
        sp = self.sprint().json()
        self.assertEqual(sp["total_points"], 0)


class TacheTests(BaseScrum):
    def setUp(self):
        super().setUp()
        sp = self.sprint().json()
        self.st = self.story(sprint=sp["id"]).json()

    def tache(self, **kw):
        donnees = {"story": self.st["id"], "title": "API de réservation", "estimated_hours": 4}
        donnees.update(kw)
        return self.client.post("/api/tasks/", donnees, content_type=J)

    def test_code_de_tache_et_synchro_de_la_story(self):
        t = self.tache().json()
        self.assertEqual(t["code"], "BU-1-T1")
        self.client.post(f"/api/tasks/{t['id']}/move/", {"status": "DONE"}, content_type=J)
        self.assertEqual(UserStory.objects.get(pk=self.st["id"]).status, "DONE")
        self.client.post(f"/api/tasks/{t['id']}/move/", {"status": "IN_PROGRESS"}, content_type=J)
        self.assertEqual(UserStory.objects.get(pk=self.st["id"]).status, "IN_PROGRESS")

    def test_heures_invalides(self):
        t = self.tache().json()
        for valeur in ("abc", "-2", "0", ""):
            r = self.client.post(f"/api/tasks/{t['id']}/log_hours/", {"hours": valeur}, content_type=J)
            self.assertEqual(r.status_code, 400, valeur)
        self.assertEqual(self.tache(estimated_hours=-1).status_code, 400)

    def test_tache_sur_story_d_un_autre(self):
        self.client.force_login(self.autre)
        self.assertEqual(self.tache().status_code, 400)

    def test_assigner_hors_equipe_refuse(self):
        self.assertEqual(self.tache(assigned_to=self.autre.id).status_code, 400)
        self.assertEqual(self.tache(assigned_to=self.dev.id).status_code, 201)

    def test_blocage_exige_une_raison_par_defaut(self):
        t = self.tache().json()
        d = self.client.post(f"/api/tasks/{t['id']}/move/", {"status": "BLOCKED"}, content_type=J).json()
        self.assertTrue(d["blocked_reason"])


class PlanningPokerTests(BaseScrum):
    def test_participants_sont_les_membres_du_projet(self):
        st = self.story().json()
        s = self.client.get(f"/api/poker/current/?story_id={st['id']}").json()
        noms = sorted(v["voter_name"] for v in s["votes"])
        self.assertEqual(noms, ["dev", "po"])

    def test_vote_invalide_et_application(self):
        st = self.story().json()
        s = self.client.get(f"/api/poker/current/?story_id={st['id']}").json()
        self.assertEqual(self.client.post(f"/api/poker/{s['id']}/vote/", {"vote_value": "4"}, content_type=J).status_code, 400)
        self.client.post(f"/api/poker/{s['id']}/vote/", {"vote_value": "8"}, content_type=J)
        mine = [v for v in self.client.get(f"/api/poker/current/?story_id={st['id']}").json()["votes"] if v["voter_name"] == "po"]
        self.assertEqual(mine[0]["vote_value"], "8")
        self.assertEqual(self.client.post(f"/api/poker/{s['id']}/apply/", {"estimate": "7"}, content_type=J).status_code, 400)
        self.client.post(f"/api/poker/{s['id']}/reveal/")
        r = self.client.post(f"/api/poker/{s['id']}/apply/", {"estimate": 8}, content_type=J)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(UserStory.objects.get(pk=st["id"]).story_points, 8)

    def test_reveler_sans_vote_numerique(self):
        st = self.story().json()
        s = self.client.get(f"/api/poker/current/?story_id={st['id']}").json()
        self.client.post(f"/api/poker/{s['id']}/vote/", {"vote_value": "?"}, content_type=J)
        self.assertEqual(self.client.post(f"/api/poker/{s['id']}/reveal/").status_code, 400)

    def test_poker_d_un_autre_projet_inaccessible(self):
        st = self.story().json()
        self.client.force_login(self.autre)
        self.assertEqual(self.client.get(f"/api/poker/current/?story_id={st['id']}").status_code, 404)


class ImportBesoinsTests(BaseScrum):
    def setUp(self):
        super().setUp()
        from Besoin_App.models import Besoin
        from Projet_App.models import Projet
        self.sp_projet = Projet.objects.create(nom="Biblio", description="Gestion de bibliothèque", proprietaire=self.po)
        Besoin.objects.create(projet=self.sp_projet, type_besoin="F", titre="Réserver un livre",
                              description="L'étudiant réserve un livre disponible.", priorite="haute")
        Besoin.objects.create(projet=self.sp_projet, type_besoin="NF", titre="Temps de réponse < 2 s", priorite="moyenne")

    def test_sources_listent_mes_projets(self):
        d = self.client.get("/api/stories/import_sources/").json()
        self.assertEqual([p["nom"] for p in d], ["Biblio"])
        self.assertEqual(d[0]["besoins_fonctionnels"], 1)

    def test_apercu_puis_import(self):
        reponse = {"epics": [{"titre": "Réservations", "stories": [{
            "titre": "Réserver un livre", "persona": "En tant qu'étudiant", "action": "je veux réserver un livre disponible",
            "benefit": "afin de l'emprunter sans me déplacer pour rien",
            "criteres": ["Étant donné un livre disponible, quand je le réserve, alors il est bloqué 48 h à mon nom"],
            "points": 4, "priorite": "haute"}]}]}
        with mock.patch("scrum_core.generation.appeler_llm", return_value=(reponse, "test-model")):
            r = self.client.post("/api/stories/import_preview/", {"project": self.projet.id, "source": self.sp_projet.id},
                                 content_type=J)
        self.assertEqual(r.status_code, 200, r.content)
        apercu = r.json()
        st = apercu["epics"][0]["stories"][0]
        self.assertEqual((st["persona"], st["action"], st["story_points"], st["priority"]),
                         ("étudiant", "réserver un livre disponible", 5, 75))
        r = self.client.post("/api/stories/import_apply/", {"project": self.projet.id, "epics": apercu["epics"]},
                             content_type=J)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Epic.objects.filter(project=self.projet).count(), 1)
        story = UserStory.objects.get(project=self.projet)
        self.assertTrue(story.acceptance_criteria.startswith("Étant donné"))
        self.assertEqual(story.status, "BACKLOG")

    def test_import_d_un_projet_qui_n_est_pas_a_moi(self):
        self.client.force_login(self.dev)
        r = self.client.post("/api/stories/import_preview/", {"project": self.projet.id, "source": self.sp_projet.id},
                             content_type=J)
        self.assertEqual(r.status_code, 404)

    def test_erreur_ia_message_clair(self):
        from Chat_App.groq_client import ErreurLLM
        with mock.patch("scrum_core.generation.appeler_llm", side_effect=ErreurLLM("quota atteint")):
            r = self.client.post("/api/stories/import_preview/", {"project": self.projet.id, "source": self.sp_projet.id},
                                 content_type=J)
        self.assertEqual(r.status_code, 502)
        self.assertIn("quota", r.json()["error"])


class TaskCodeTests(BaseScrum):
    def test_code_tache_unique_apres_suppression(self):
        sp = self.sprint().json()
        st = self.story(sprint=sp["id"]).json()
        t = [self.client.post("/api/tasks/", {"story": st["id"], "title": f"T{i}"}, content_type=J).json() for i in range(2)]
        self.client.delete(f"/api/tasks/{t[0]['id']}/")
        t3 = self.client.post("/api/tasks/", {"story": st["id"], "title": "T3"}, content_type=J).json()
        self.assertEqual(t3["code"], "BU-1-T3")
        self.assertEqual(Task.objects.filter(story_id=st["id"]).count(), 2)


class CompterCriteresTests(TestCase):
    def test_scenarios_et_regles(self):
        from scrum_core.models import compter_criteres
        self.assertEqual(compter_criteres(""), 0)
        self.assertEqual(compter_criteres("Le livre est réservé"), 1)
        self.assertEqual(compter_criteres("Étant donné a\nQuand b\nAlors c\n- règle 1\n- règle 2"), 3)
        self.assertEqual(compter_criteres("Étant donné a, quand b, alors c\nÉtant donné d, quand e, alors f"), 2)
        self.assertEqual(compter_criteres("- Étant donné a\n- Quand b\n- Alors c"), 1)


class PokerConcurrenceTests(BaseScrum):
    def test_une_seule_session_active_par_story(self):
        st = self.story().json()
        story = UserStory.objects.get(pk=st["id"])
        a = PlanningPokerSession.objects.create(story=story)
        PlanningPokerSession.objects.create(story=story)          # doublon créé par une requête concurrente
        s = self.client.get(f"/api/poker/current/?story_id={st['id']}").json()
        self.assertEqual(s["id"], a.id)
        self.assertEqual(PlanningPokerSession.objects.filter(story=story).count(), 1)

    def test_la_reponse_du_vote_contient_le_vote(self):
        st = self.story().json()
        s = self.client.get(f"/api/poker/current/?story_id={st['id']}").json()
        d = self.client.post(f"/api/poker/{s['id']}/vote/", {"vote_value": "5"}, content_type=J).json()
        self.assertEqual([v["vote_value"] for v in d["votes"] if v["voter_name"] == "po"], ["5"])
