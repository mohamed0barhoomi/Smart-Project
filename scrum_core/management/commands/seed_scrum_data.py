from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model

User = get_user_model()  # utilisateur personnalisé du projet (UtilisateursApp.User)
from django.utils import timezone
from datetime import timedelta

from scrum_core.models import (
    Project, Sprint, UserStory, Task, ProjectMember,
    ScrumRole, ProjectStatus, SprintStatus, StoryStatus, TaskStatus
)


class Command(BaseCommand):
    help = "Peuple la base de données avec Smart Project et l'équipe d'ingénierie Scrum."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Initialisation de Smart Project et de l'équipe Scrum..."))

        users_data = [
            ("admin", "admin@smartproject.io", "admin123", "Admin", "System"),
            ("ahmed", "ahmed.benghanem@smartproject.io", "scrum123", "Ahmed", "Benghanem"),
            ("s.mansouri", "sarah.mansouri@smartproject.io", "scrum123", "Sarah", "Mansouri"),
            ("k.belkacem", "karim.belkacem@smartproject.io", "scrum123", "Karim", "Belkacem"),
            ("y.trabelsi", "youssef.trabelsi@smartproject.io", "scrum123", "Youssef", "Trabelsi"),
            ("n.khelifi", "nadia.khelifi@smartproject.io", "scrum123", "Nadia", "Khelifi"),
            ("m.gharbi", "mehdi.gharbi@smartproject.io", "scrum123", "Mehdi", "Gharbi"),
        ]

        users_dict = {}
        for username, email, pwd, first_name, last_name in users_data:
            user, created = User.objects.get_or_create(username=username, defaults={'email': email})
            if created or not user.has_usable_password():
                user.set_password(pwd)
            user.first_name = first_name
            user.last_name = last_name
            user.email = email
            if username == "admin":
                user.is_superuser = True
                user.is_staff = True
            user.save()
            users_dict[username] = user

        project, _ = Project.objects.update_or_create(
            key="SP",
            defaults={
                "name": "Smart Project",
                "client_name": "Direction Générale — Plateforme Agile & UML",
                "description": "Plateforme d'entreprise pour la modélisation UML automatisée et le pilotage de projets Agile Scrum.",
                "status": ProjectStatus.ACTIVE,
                "start_date": timezone.now().date() - timedelta(days=14),
                "end_date": timezone.now().date() + timedelta(days=76),
            }
        )

        members_roles = [
            ("ahmed", ScrumRole.SCRUM_MASTER, "Scrum Management, Architecture Système, Tech Lead, Django", 40.0),
            ("s.mansouri", ScrumRole.PRODUCT_OWNER, "Backlog Strategy, Priorisation Métier, FinTech, INVEST", 35.0),
            ("k.belkacem", ScrumRole.DEVELOPER, "Architecture UML, Parsing XMI, FastAPI, Modélisation BDD", 35.0),
            ("y.trabelsi", ScrumRole.DEVELOPER, "Django REST, Frontend UI/UX, Drag & Drop, PostgreSQL", 35.0),
            ("n.khelifi", ScrumRole.DEVELOPER, "Tests Automatisés E2E, Pytest, CI/CD, Qualité Logicielle", 30.0),
            ("m.gharbi", ScrumRole.DEVELOPER, "Analyse des Risques, Vélocité, Docker, DevOps & SRE", 25.0),
        ]

        ProjectMember.objects.filter(project=project).delete()
        for uname, role, skills, capacity in members_roles:
            ProjectMember.objects.create(
                project=project,
                user=users_dict[uname],
                role=role,
                skills=skills,
                capacity_hours_per_sprint=capacity
            )

        self.stdout.write(self.style.SUCCESS("Smart Project initialisé avec succès."))
