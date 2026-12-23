import re

from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError



# ---------------------------------------------------------------------------
# Règles des user stories (format « En tant que … je veux … afin de … »)
# ---------------------------------------------------------------------------
FIBONACCI = [1, 2, 3, 5, 8, 13, 21]          # 0 = pas encore estimée
POINTS_VALIDES = [0] + FIBONACCI
POINTS_A_DECOUPER = 13                        # au-delà : story trop grosse pour un sprint (INVEST « Small »)

# Priorité métier : score 1-100, affiché par niveau (même vocabulaire que les besoins du projet)
PRIORITES = [(100, "Critique"), (75, "Haute"), (50, "Moyenne"), (25, "Basse")]


def libelle_priorite(score):
    for seuil, libelle in PRIORITES:
        if (score or 0) >= seuil:
            return libelle
    return "Basse"


_PREFIXES = {
    "persona": r"^\s*(en\s+tant\s+qu[e'’]\s*|as\s+an?\s+)",
    "action": r"^\s*(je\s+veux\s+(pouvoir\s+)?|j[e']\s*souhaite\s+|i\s+want\s+to\s+)",
    "benefit": r"^\s*(afin\s+(de|d['’])\s*|pour\s+(que\s+)?|so\s+that\s+)",
}


def nettoyer_recit(champ, texte):
    """Retire « En tant que », « je veux », « afin de » saisis par l'utilisateur (ils sont ajoutés à l'affichage)."""
    texte = re.sub(r"\s+", " ", (texte or "")).strip()
    texte = re.sub(_PREFIXES[champ], "", texte, flags=re.IGNORECASE).strip()
    texte = texte.rstrip(" .;,")
    return texte


def _elision(mot_court, suite):
    """« que » + « étudiant » -> « qu'étudiant » ; « de » + « accéder » -> « d'accéder »."""
    if suite[:1].lower() in "aeiouyéèêàâîïôûh" and suite[:1]:
        return mot_court[:-1] + "'" + suite
    return f"{mot_court} {suite}"


def compter_criteres(texte):
    """Nombre de critères : chaque scénario « Étant donné … » + chaque règle « - … » (hors lignes Quand/Alors/Et)."""
    lignes = [l.strip() for l in (texte or "").splitlines() if l.strip()]
    if not lignes:
        return 0
    suite = re.compile(r"^(quand|alors|et|mais|when|then|and|but)\b", re.I)
    scenarios = puces = 0
    for l in lignes:
        corps = re.sub(r"^(-|\*|•|\d+[.)])\s*", "", l)
        if re.match(r"^(étant donné|etant donne|given|scénario|scenario)\b", corps, re.I):
            scenarios += 1
        elif re.match(r"^(-|\*|•|\d+[.)])\s+", l) and not suite.match(corps):
            puces += 1
    return (scenarios + puces) or 1


def code_suivant(codes, prefixe):
    """Prochain numéro libre après le plus grand code existant (« BU-7 » -> 8), même après des suppressions."""
    plus_grand = 0
    motif = re.compile(rf"^{re.escape(prefixe)}(\d+)$")
    for code in codes:
        m = motif.match(code or "")
        if m:
            plus_grand = max(plus_grand, int(m.group(1)))
    return f"{prefixe}{plus_grand + 1}"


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
    start_date = models.DateField(default=timezone.localdate)   # une date (et non un datetime) : sinon l’API plante à la création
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
        """Engagement du sprint : somme des points de ses stories (0 si le sprint est vide)."""
        story_pts = sum(s.story_points for s in self.stories.all())
        if self.status == SprintStatus.COMPLETED and not story_pts:
            return self.velocity_planned
        return story_pts

    @property
    def completed_points(self):
        """Points livrés : uniquement les stories terminées (une story à moitié faite ne compte pas en Scrum)."""
        if self.status == SprintStatus.COMPLETED:
            return self.velocity_achieved
        return sum(s.story_points for s in self.stories.all() if s.status == StoryStatus.DONE)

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
        """Clôturer le sprint : vélocité = points des stories terminées ; le reste retourne au backlog."""
        self.velocity_achieved = sum(s.story_points for s in self.stories.all() if s.status == StoryStatus.DONE)
        if not self.velocity_planned:
            self.velocity_planned = sum(s.story_points for s in self.stories.all())
        self.status = SprintStatus.COMPLETED
        self.save()
        # Option Scrum moderne : reporter les stories non finies vers le backlog
        unfinished = self.stories.exclude(status=StoryStatus.DONE)
        for story in unfinished:
            story.sprint = None
            story.status = StoryStatus.BACKLOG
            story.save()


class Epic(models.Model):
    """Regroupe des user stories autour d'un même objectif métier (ex. « Réservations »)."""
    COULEURS = ["#2f6bd8", "#12805c", "#b7791f", "#7a5af8", "#c4372f", "#0e7490", "#be185d", "#475467"]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='epics')
    code = models.CharField(max_length=20, blank=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=9, blank=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'created_at']
        verbose_name = "Epic"
        verbose_name_plural = "Epics"

    def __str__(self):
        return f"{self.code}: {self.title}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = code_suivant(Epic.objects.filter(project=self.project).values_list('code', flat=True),
                                     f"{self.project.key}-E")
        if not self.color:
            self.color = self.COULEURS[Epic.objects.filter(project=self.project).count() % len(self.COULEURS)]
        super().save(*args, **kwargs)


class UserStory(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='stories')
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name='stories')
    epic = models.ForeignKey(Epic, on_delete=models.SET_NULL, null=True, blank=True, related_name='stories')
    code = models.CharField(max_length=20, blank=True, unique=True)
    title = models.CharField(max_length=200)
    persona = models.CharField(max_length=80, default="utilisateur", help_text="Rôle, sans « En tant que » (ex. étudiant)")
    action = models.TextField(help_text="Je veux...")
    benefit = models.TextField(help_text="Afin de...")
    acceptance_criteria = models.TextField(blank=True, help_text="Critères d'acceptation (Étant donné / Quand / Alors)")
    notes = models.TextField(blank=True, help_text="Notes techniques, maquettes, dépendances")
    priority = models.PositiveIntegerField(default=50, help_text="Score de priorité métier de 1 à 100")
    story_points = models.PositiveIntegerField(default=0, help_text="Points Fibonacci (0 = pas encore estimée)")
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
            # Code ticket façon Jira (BU-1, BU-2…) : toujours après le plus grand numéro, même après une suppression
            self.code = code_suivant(UserStory.objects.filter(project=self.project).values_list('code', flat=True),
                                     f"{self.project.key}-")
            while UserStory.objects.filter(code=self.code).exists():   # clé de projet réutilisée après suppression
                self.code = code_suivant([self.code], f"{self.project.key}-")
        super().save(*args, **kwargs)

    # --- Présentation et qualité -----------------------------------------------------------
    @property
    def narrative(self):
        """La phrase complète : « En tant qu'étudiant, je veux …, afin de …. »"""
        role = self.persona or "utilisateur"
        phrase = f"En tant {_elision('que', role)}, je veux {self.action}"
        if self.benefit:
            phrase += f" {_elision('afin de', self.benefit)}"
        return phrase + "."

    @property
    def priority_label(self):
        return libelle_priorite(self.priority)

    @property
    def criteria_count(self):
        return compter_criteres(self.acceptance_criteria)

    @property
    def ready_missing(self):
        """Ce qui manque pour respecter la Definition of Ready (story prête à entrer en sprint)."""
        manque = []
        if not (self.persona and self.action and self.benefit):
            manque.append("compléter le récit (rôle, besoin, bénéfice)")
        if not self.criteria_count:
            manque.append("ajouter des critères d'acceptation")
        if not self.story_points:
            manque.append("estimer la story (Planning Poker)")
        elif self.story_points > POINTS_A_DECOUPER:
            manque.append("découper la story (plus de 13 points)")
        return manque

    @property
    def is_ready(self):
        return not self.ready_missing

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
            self.code = code_suivant(Task.objects.filter(story=self.story).values_list('code', flat=True),
                                     f"{self.story.code}-T")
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
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
                             related_name='poker_votes')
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


