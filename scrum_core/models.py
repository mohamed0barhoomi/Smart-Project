from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError


class ScrumRole(models.TextChoices):
    PRODUCT_OWNER = 'PO', 'Product Owner'
    SCRUM_MASTER = 'SM', 'Scrum Master'
    DEVELOPER = 'DEV', 'Membre de l\'équipe (Dev)'


class ProjectStatus(models.TextChoices):
    PLANNING = 'PLANNING', 'En planification'
    ACTIVE = 'ACTIVE', 'Actif'
    ON_HOLD = 'ON_HOLD', 'En pause'
    COMPLETED = 'COMPLETED', 'Terminé'
    ARCHIVED = 'ARCHIVED', 'Archivé'


class SprintStatus(models.TextChoices):
    PLANNED = 'PLANNED', 'Planifié'
    ACTIVE = 'ACTIVE', 'En cours'
    COMPLETED = 'COMPLETED', 'Clôturé'
    CANCELLED = 'CANCELLED', 'Annulé'


class StoryStatus(models.TextChoices):
    BACKLOG = 'BACKLOG', 'Backlog Produit'
    TODO = 'TODO', 'À faire'
    IN_PROGRESS = 'IN_PROGRESS', 'En cours'
    TESTING = 'TESTING', 'En test / Review'
    DONE = 'DONE', 'Terminé'


class TaskStatus(models.TextChoices):
    TODO = 'TODO', 'À faire'
    IN_PROGRESS = 'IN_PROGRESS', 'En cours'
    BLOCKED = 'BLOCKED', 'Bloqué'
    DONE = 'DONE', 'Terminé'


class ProjectMember(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='scrum_memberships')
    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=10, choices=ScrumRole.choices, default=ScrumRole.DEVELOPER)
    skills = models.CharField(max_length=255, blank=True, help_text="Ex: Frontend, React, Django, NLP")
    capacity_hours_per_sprint = models.FloatField(default=35.0)

    class Meta:
        unique_together = ('user', 'project')
        verbose_name = "Membre du projet"
        verbose_name_plural = "Membres du projet"

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()}) - {self.project.name}"


class Project(models.Model):
    key = models.CharField(max_length=10, unique=True, help_text="Préfixe unique des tickets (ex: SP, JIRA)")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    client_name = models.CharField(max_length=150, blank=True, default="Client SMART_PROJECT")
    status = models.CharField(max_length=20, choices=ProjectStatus.choices, default=ProjectStatus.ACTIVE)
    start_date = models.DateField(default=timezone.now)
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Projet"
        verbose_name_plural = "Projets"

    def __str__(self):
        return f"[{self.key}] {self.name}"

    def save(self, *args, **kwargs):
        self.key = self.key.upper().strip()
        super().save(*args, **kwargs)

    @property
    def total_sprints(self):
        return self.sprints.count()

    @property
    def active_sprint(self):
        return self.sprints.filter(status=SprintStatus.ACTIVE).first()

    @property
    def total_stories(self):
        return self.stories.count()

    @property
    def completed_stories(self):
        return self.stories.filter(status=StoryStatus.DONE).count()

    @property
    def completion_percentage(self):
        total = self.total_stories
        if total == 0:
            return 0
        return round((self.completed_stories / total) * 100, 1)


class Sprint(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='sprints')
    name = models.CharField(max_length=100)
    sprint_number = models.PositiveIntegerField()
    goal = models.TextField(blank=True, help_text="Objectif du sprint (Sprint Goal)")
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=20, choices=SprintStatus.choices, default=SprintStatus.PLANNED)
    velocity_planned = models.IntegerField(default=0)
    velocity_achieved = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['project', 'sprint_number']
        unique_together = ('project', 'sprint_number')
        verbose_name = "Sprint"
        verbose_name_plural = "Sprints"

    def __str__(self):
        return f"{self.project.key} - {self.name} ({self.get_status_display()})"

    def clean(self):
        if self.end_date and self.start_date and self.end_date <= self.start_date:
            raise ValidationError("La date de fin du sprint doit être postérieure à la date de début.")

    @property
    def total_points(self):
        story_pts = sum(s.story_points for s in self.stories.all())
        return story_pts or self.velocity_planned or 35

    @property
    def completed_points(self):
        tot = self.total_points
        stories = list(self.stories.all())
        story_earned = 0
        for s in stories:
            if s.status == StoryStatus.DONE:
                story_earned += s.story_points
            else:
                t_all = s.tasks.count()
                if t_all > 0:
                    t_done = s.tasks.filter(status=TaskStatus.DONE).count()
                    story_earned += round(s.story_points * (t_done / t_all))

        last_snap = self.daily_snapshots.order_by('day_number').last()
        if last_snap and last_snap.day_number > 0:
            snap_burned = max(0, min(tot, tot - last_snap.remaining_points))
            return max(story_earned, snap_burned)
        return min(tot, story_earned)

    @property
    def progress_percentage(self):
        tot = self.total_points
        if tot == 0:
            return 0
        return round((self.completed_points / tot) * 100, 1)

    @property
    def current_day(self):
        total_days = max(1, (self.end_date - self.start_date).days) if (self.start_date and self.end_date) else 14
        if self.status == SprintStatus.COMPLETED:
            return total_days
        today = timezone.now().date()
        cal_elapsed = max(0, min(total_days, (today - self.start_date).days)) if self.start_date else 0
        last_snap = self.daily_snapshots.order_by('day_number').last()
        snap_day = last_snap.day_number if last_snap else 0
        return min(total_days, max(cal_elapsed, snap_day))

    @property
    def days_remaining(self):
        total_days = max(1, (self.end_date - self.start_date).days) if (self.start_date and self.end_date) else 14
        if self.status == SprintStatus.COMPLETED:
            return 0
        return max(0, total_days - self.current_day)

    def start(self):
        """Démarrer ce sprint en s'assurant qu'aucun autre sprint n'est actif pour ce projet."""
        active_existing = self.project.sprints.filter(status=SprintStatus.ACTIVE).exclude(id=self.id).first()
        if active_existing:
            raise ValidationError(f"Le sprint '{active_existing.name}' est déjà actif. Veuillez le clôturer d'abord.")
        self.status = SprintStatus.ACTIVE
        self.velocity_planned = self.total_points
        self.save()

    def close(self):
        """Clôturer le sprint et calculer la vélocité réalisée."""
        self.status = SprintStatus.COMPLETED
        self.velocity_achieved = self.completed_points
        self.save()
        # Option Scrum moderne : reporter les stories non finies vers le backlog
        unfinished = self.stories.exclude(status=StoryStatus.DONE)
        for story in unfinished:
            story.sprint = None
            story.status = StoryStatus.BACKLOG
            story.save()


class UserStory(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='stories')
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name='stories')
    code = models.CharField(max_length=20, blank=True, unique=True)
    title = models.CharField(max_length=200)
    persona = models.CharField(max_length=80, default="En tant qu'utilisateur")
    action = models.TextField(help_text="Je veux...")
    benefit = models.TextField(help_text="Afin de...")
    acceptance_criteria = models.TextField(blank=True, help_text="Critères d'acceptation / Scénarios de test")
    priority = models.PositiveIntegerField(default=50, help_text="Score de priorité (ex: 10 à 150)")
    story_points = models.PositiveIntegerField(default=3, help_text="Points d'effort Fibonacci (1, 2, 3, 5, 8, 13, 21)")
    status = models.CharField(max_length=20, choices=StoryStatus.choices, default=StoryStatus.BACKLOG)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', '-priority', '-created_at']
        verbose_name = "User Story"
        verbose_name_plural = "User Stories"

    def __str__(self):
        return f"{self.code}: {self.title}"

    def save(self, *args, **kwargs):
        if not self.code:
            # Génération automatique du code ticket format Jira (ex: SP-1, SP-2)
            last_id = UserStory.objects.filter(project=self.project).count() + 1
            self.code = f"{self.project.key}-{last_id}"
        super().save(*args, **kwargs)

    @property
    def total_tasks(self):
        return self.tasks.count()

    @property
    def completed_tasks(self):
        return self.tasks.filter(status=TaskStatus.DONE).count()


class Task(models.Model):
    story = models.ForeignKey(UserStory, on_delete=models.CASCADE, related_name='tasks')
    code = models.CharField(max_length=30, blank=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_tasks')
    status = models.CharField(max_length=20, choices=TaskStatus.choices, default=TaskStatus.TODO)
    blocked_reason = models.TextField(blank=True, help_text="Raison du blocage si le statut est Bloqué")
    estimated_hours = models.FloatField(default=4.0)
    logged_hours = models.FloatField(default=0.0)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'created_at']
        verbose_name = "Tâche"
        verbose_name_plural = "Tâches"

    def __str__(self):
        return f"{self.code} - {self.title} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.code:
            t_count = Task.objects.filter(story=self.story).count() + 1
            self.code = f"{self.story.code}-T{t_count}"
        super().save(*args, **kwargs)


class SprintDailySnapshot(models.Model):
    """
    Instantané quotidien de l'avancement du Sprint pour tracer le Burndown Chart réel (Idéal vs Réel).
    """
    sprint = models.ForeignKey(Sprint, on_delete=models.CASCADE, related_name='daily_snapshots')
    day_number = models.PositiveIntegerField(help_text="Jour du sprint (ex: 0 à 14)")
    date = models.DateField()
    remaining_points = models.IntegerField(default=0, help_text="Points restants réels")
    ideal_points = models.FloatField(default=0.0, help_text="Points idéaux théoriques selon la pente linéaire")
    burned_points = models.IntegerField(default=0, help_text="Points brûlés cumulés")
    blocked_tasks_count = models.IntegerField(default=0, help_text="Nombre de tâches bloquées ce jour")
    logged_hours_today = models.FloatField(default=0.0)

    class Meta:
        ordering = ['sprint', 'day_number']
        unique_together = ('sprint', 'day_number')
        verbose_name = "Snapshot quotidien du Sprint"
        verbose_name_plural = "Snapshots quotidiens du Sprint"

    def __str__(self):
        return f"{self.sprint.name} - Jour {self.day_number} ({self.remaining_points} pts restants)"


class PokerSessionStatus(models.TextChoices):
    VOTING = 'VOTING', 'Vote en cours'
    REVEALED = 'REVEALED', 'Cartes révélées'
    APPLIED = 'APPLIED', 'Points appliqués à la User Story'


class PlanningPokerSession(models.Model):
    """
    Session collaborative de Planning Poker pour estimer l'effort des User Stories (Fibonacci).
    Permet à Ahmed Benghanem et à ses 5 coéquipiers Bots IA de voter simultanément.
    """
    story = models.ForeignKey(UserStory, on_delete=models.CASCADE, related_name='poker_sessions')
    status = models.CharField(max_length=20, choices=PokerSessionStatus.choices, default=PokerSessionStatus.VOTING)
    round_number = models.PositiveIntegerField(default=1)
    suggested_estimate = models.PositiveIntegerField(null=True, blank=True)
    consensus_percentage = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Session Planning Poker"
        verbose_name_plural = "Sessions Planning Poker"

    def __str__(self):
        return f"Poker [{self.story.code}] - Round {self.round_number} ({self.get_status_display()})"


class PlanningPokerVote(models.Model):
    """
    Vote individuel d'un membre de l'équipe (humain ou Bot IA) sur une User Story.
    """
    session = models.ForeignKey(PlanningPokerSession, on_delete=models.CASCADE, related_name='votes')
    voter_name = models.CharField(max_length=100)
    role = models.CharField(max_length=60)
    initials = models.CharField(max_length=5, default="DEV")
    is_bot = models.BooleanField(default=False)
    vote_value = models.CharField(max_length=5, help_text="Valeur Fibonacci: 1, 2, 3, 5, 8, 13, 21 ou ?")
    rationale = models.TextField(blank=True, help_text="Argumentation technique du vote")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = "Vote Planning Poker"
        verbose_name_plural = "Votes Planning Poker"

    def __str__(self):
        return f"{self.voter_name} -> {self.vote_value} ({self.session.story.code})"


