"""Projet Scrum de démonstration, avec un backlog écrit selon les bonnes pratiques.

    python manage.py seed_scrum_data --owner mohamed          # crée le projet « BU » pour cet utilisateur
    python manage.py seed_scrum_data --owner mohamed --reset  # le recrée s'il existe déjà

Epics, user stories « En tant que / je veux / afin de » avec critères Étant donné / Quand / Alors,
estimations Fibonacci, 3 sprints (clôturé, en cours, planifié) et tâches.
Les coéquipiers de démonstration sont créés SANS mot de passe utilisable (ils ne peuvent pas se connecter).
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from scrum_core.models import (Epic, Project, ProjectMember, ScrumRole, Sprint, SprintStatus, StoryStatus, Task,
                               TaskStatus, UserStory)

User = get_user_model()

EQUIPE = [
    ("s.mansouri", "Sarah", "Mansouri", ScrumRole.SCRUM_MASTER, "Facilitation, Agile", 30),
    ("k.belkacem", "Karim", "Belkacem", ScrumRole.DEVELOPER, "Django, API REST", 35),
    ("y.trabelsi", "Youssef", "Trabelsi", ScrumRole.DEVELOPER, "Front-end, accessibilité", 35),
    ("n.khelifi", "Nadia", "Khelifi", ScrumRole.DEVELOPER, "Tests, QA", 35),
]

EPICS = [
    ("Catalogue et recherche", "Trouver rapidement un ouvrage et savoir s'il est disponible."),
    ("Réservations", "Réserver un exemplaire et être prévenu au bon moment."),
    ("Emprunts et retours", "Suivre ses emprunts, les prolonger et les rendre sans file d'attente."),
]

# (epic, titre, rôle, je veux, afin de, critères, points, priorité, sprint, statut)
STORIES = [
    (0, "Rechercher un ouvrage", "étudiant", "rechercher un ouvrage par titre, auteur ou mot-clé",
     "trouver rapidement les livres utiles à mes cours",
     "Étant donné le catalogue, quand je tape au moins 3 lettres d'un titre ou d'un auteur, alors les résultats s'affichent en moins de 2 secondes\n"
     "Étant donné une recherche sans résultat, quand la liste est vide, alors des orthographes proches me sont suggérées",
     5, 100, 1, StoryStatus.DONE),
    (0, "Consulter la disponibilité d'un ouvrage", "étudiant", "voir combien d'exemplaires sont disponibles et dans quelle salle",
     "savoir si je peux l'emprunter avant de me déplacer",
     "Étant donné la fiche d'un ouvrage, quand je l'ouvre, alors je vois le nombre d'exemplaires disponibles et leur emplacement\n"
     "Étant donné qu'aucun exemplaire n'est disponible, quand j'ouvre la fiche, alors la date de retour prévue la plus proche est affichée",
     3, 75, 1, StoryStatus.DONE),
    (0, "Filtrer les résultats", "étudiant", "filtrer les résultats par discipline, année et disponibilité",
     "réduire une longue liste aux ouvrages pertinents",
     "- Les filtres se combinent et le nombre de résultats se met à jour immédiatement\n"
     "- Les filtres restent appliqués quand je reviens à la liste depuis une fiche",
     3, 50, 1, StoryStatus.DONE),
    (1, "Réserver un exemplaire", "étudiant", "réserver un exemplaire disponible",
     "être sûr de le trouver au guichet quand je viens le chercher",
     "Étant donné un exemplaire disponible, quand je le réserve, alors il est bloqué 48 h à mon nom et je reçois une confirmation\n"
     "Étant donné que j'ai déjà 3 réservations actives, quand j'en demande une 4e, alors la réservation est refusée avec un message explicatif\n"
     "Étant donné une réservation non retirée après 48 h, quand le délai expire, alors l'exemplaire redevient disponible",
     8, 100, 2, StoryStatus.IN_PROGRESS),
    (1, "Annuler une réservation", "étudiant", "annuler une réservation que je ne compte plus retirer",
     "libérer l'exemplaire pour un autre étudiant",
     "Étant donné une réservation active, quand je l'annule, alors l'exemplaire redevient disponible immédiatement\n"
     "Étant donné une réservation déjà retirée, quand j'essaie de l'annuler, alors l'action n'est pas proposée",
     2, 75, 2, StoryStatus.DONE),
    (1, "Être averti du retour d'un ouvrage", "étudiant", "être averti par e-mail quand un ouvrage indisponible est rendu",
     "le réserver avant les autres",
     "Étant donné que je suis inscrit à l'alerte d'un ouvrage, quand un exemplaire est rendu, alors je reçois un e-mail dans les 10 minutes\n"
     "- Je peux me désinscrire de l'alerte en un clic depuis l'e-mail",
     5, 50, 2, StoryStatus.TODO),
    (1, "Voir mes réservations", "étudiant", "voir la liste de mes réservations et leur date d'expiration",
     "ne pas laisser passer le délai de retrait",
     "Étant donné mes réservations actives, quand j'ouvre « Mon compte », alors elles sont triées de la plus proche à la plus lointaine expiration",
     2, 50, 2, StoryStatus.TESTING),
    (2, "Prolonger un emprunt", "étudiant", "prolonger un emprunt de 7 jours depuis mon compte",
     "garder un livre dont j'ai encore besoin sans me déplacer",
     "Étant donné un emprunt non réservé par un autre lecteur, quand je le prolonge, alors la date de retour recule de 7 jours\n"
     "Étant donné un emprunt déjà prolongé une fois, quand je demande une prolongation, alors elle est refusée avec la raison",
     3, 75, 3, StoryStatus.TODO),
    (2, "Enregistrer un retour", "bibliothécaire", "enregistrer le retour d'un exemplaire en scannant son code-barres",
     "remettre l'ouvrage en circulation en quelques secondes",
     "Étant donné un exemplaire emprunté, quand je scanne son code-barres, alors l'emprunt est clôturé et l'exemplaire redevient disponible\n"
     "Étant donné un code-barres inconnu, quand je le scanne, alors un message d'erreur s'affiche et rien n'est modifié",
     5, 100, 3, StoryStatus.TODO),
    (2, "Calculer les pénalités de retard", "bibliothécaire", "voir automatiquement la pénalité due lors d'un retour en retard",
     "appliquer le règlement sans calcul manuel",
     "Étant donné un retour avec 4 jours de retard, quand je l'enregistre, alors une pénalité de 2 DT (0,5 DT par jour) est affichée\n"
     "- La pénalité est plafonnée à 20 DT par ouvrage",
     5, 50, None, StoryStatus.BACKLOG),
    (2, "Exporter l'historique de mes emprunts", "étudiant", "exporter l'historique de mes emprunts en PDF",
     "justifier mes lectures dans un dossier de stage", "", 0, 25, None, StoryStatus.BACKLOG),
    (None, "Statistiques d'utilisation", "responsable de la bibliothèque",
     "consulter les ouvrages les plus empruntés par discipline",
     "orienter les achats de l'année suivante", "- Les données couvrent l'année universitaire en cours", 8, 25, None,
     StoryStatus.BACKLOG),
]

TACHES = ["Modèle de données et API", "Interface et validation des saisies", "Tests d'acceptation automatisés"]


class Command(BaseCommand):
    help = "Crée un projet Scrum de démonstration (backlog professionnel) pour un utilisateur."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True, help="Nom d'utilisateur qui sera Product Owner du projet")
        parser.add_argument("--key", default="BU", help="Clé du projet (défaut : BU)")
        parser.add_argument("--reset", action="store_true", help="Supprime puis recrée le projet s'il existe")

    @transaction.atomic
    def handle(self, *args, **opts):
        try:
            owner = User.objects.get(username=opts["owner"])
        except User.DoesNotExist:
            raise CommandError(f"Utilisateur « {opts['owner']} » introuvable.")
        key = opts["key"].upper()
        existant = Project.objects.filter(key=key).first()
        if existant:
            if not opts["reset"]:
                raise CommandError(f"Le projet {key} existe déjà (ajoutez --reset pour le recréer).")
            existant.delete()

        aujourd_hui = timezone.localdate()
        projet = Project.objects.create(key=key, name="Bibliothèque universitaire", client_name="Université de Sousse",
                                        description="Portail de la bibliothèque : catalogue, réservations, emprunts et retours.",
                                        start_date=aujourd_hui - timedelta(days=28))
        ProjectMember.objects.create(user=owner, project=projet, role=ScrumRole.PRODUCT_OWNER, skills="Vision produit",
                                     capacity_hours_per_sprint=20)
        membres = [owner]
        for username, prenom, nom, role, comp, cap in EQUIPE:
            u, cree = User.objects.get_or_create(username=username, defaults={"first_name": prenom, "last_name": nom})
            if cree:
                u.set_unusable_password()
                u.save()
            ProjectMember.objects.create(user=u, project=projet, role=role, skills=comp, capacity_hours_per_sprint=cap)
            membres.append(u)

        debut = aujourd_hui - timedelta(days=28)
        sprints = {}
        for n, (nom, objectif, statut) in enumerate([
            ("Sprint 1 · Catalogue", "Un étudiant trouve un ouvrage et sait s'il est disponible.", SprintStatus.COMPLETED),
            ("Sprint 2 · Réservations", "Un étudiant réserve un exemplaire et suit ses réservations.", SprintStatus.ACTIVE),
            ("Sprint 3 · Emprunts", "La bibliothèque gère prolongations et retours sans papier.", SprintStatus.PLANNED),
        ], start=1):
            sprints[n] = Sprint.objects.create(project=projet, name=nom, sprint_number=n, goal=objectif, status=statut,
                                               start_date=debut + timedelta(days=14 * (n - 1)),
                                               end_date=debut + timedelta(days=14 * n - 1))

        epics = [Epic.objects.create(project=projet, title=t, description=d, order=i) for i, (t, d) in enumerate(EPICS)]
        for rang, (e, titre, role, action, benefice, criteres, pts, prio, sp, statut) in enumerate(STORIES, start=1):
            story = UserStory.objects.create(
                project=projet, epic=epics[e] if e is not None else None, sprint=sprints.get(sp), title=titre,
                persona=role, action=action, benefit=benefice, acceptance_criteria=criteres, story_points=pts,
                priority=prio, status=statut, order=rang)
            if sp:
                for i, t in enumerate(TACHES):
                    if statut == StoryStatus.DONE:
                        etat = TaskStatus.DONE
                    elif statut == StoryStatus.TESTING:
                        etat = TaskStatus.DONE if i < 2 else TaskStatus.IN_PROGRESS
                    elif statut == StoryStatus.IN_PROGRESS:
                        etat = [TaskStatus.DONE, TaskStatus.IN_PROGRESS, TaskStatus.TODO][i]
                    else:
                        etat = TaskStatus.TODO
                    est = [6, 5, 4][i]
                    Task.objects.create(story=story, title=t, assigned_to=membres[1 + (rang + i) % 3], status=etat,
                                        estimated_hours=est, logged_hours=est if etat == TaskStatus.DONE else 0)

        s1 = sprints[1]
        s1.velocity_planned = sum(s.story_points for s in s1.stories.all())
        s1.velocity_achieved = sum(s.story_points for s in s1.stories.all() if s.status == StoryStatus.DONE)
        s1.save()
        s2 = sprints[2]
        s2.velocity_planned = sum(s.story_points for s in s2.stories.all())
        s2.save()
        self.stdout.write(self.style.SUCCESS(
            f"Projet {key} créé : {len(EPICS)} epics, {len(STORIES)} user stories, 3 sprints. Product Owner : {owner.username}."))
