from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()  # utilisateur personnalisé du projet (UtilisateursApp.User)
import re

from .models import (
    Epic, Project, Sprint, UserStory, Task, ProjectMember,
    SprintDailySnapshot, PlanningPokerSession, PlanningPokerVote,
    ScrumRole, ProjectStatus, SprintStatus, StoryStatus, TaskStatus,
    POINTS_VALIDES, nettoyer_recit
)
from .permissions import projets_visibles



class ProjetVisibleMixin:
    """Refuse de créer/modifier un objet dans un projet dont l'utilisateur n'est pas membre."""

    def _projets(self):
        requete = self.context.get('request')
        return projets_visibles(requete.user) if requete else Project.objects.all()

    def verifier_projet(self, projet, champ='project'):
        if projet is not None and not self._projets().filter(pk=projet.pk).exists():
            raise serializers.ValidationError({champ: "Projet introuvable."})


def _texte_obligatoire(valeur, message):
    if not (valeur or '').strip():
        raise serializers.ValidationError(message)
    return valeur


class UserMinimalSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name', 'full_name']   # pas d'e-mail : liste visible par tous

    def get_full_name(self, obj):
        name = f"{obj.first_name} {obj.last_name}".strip()
        return name if name else obj.username


class ProjectMemberSerializer(serializers.ModelSerializer):
    user_details = UserMinimalSerializer(source='user', read_only=True)
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = ProjectMember
        fields = [
            'id', 'user', 'user_details', 'project', 'role', 'role_display',
            'skills', 'capacity_hours_per_sprint'
        ]


class TaskSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    assigned_to_details = UserMinimalSerializer(source='assigned_to', read_only=True)
    story_code = serializers.CharField(source='story.code', read_only=True)

    class Meta:
        model = Task
        fields = [
            'id', 'code', 'story', 'story_code', 'title', 'description',
            'assigned_to', 'assigned_to_details', 'status', 'status_display',
            'blocked_reason', 'estimated_hours', 'logged_hours', 'order',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['code', 'created_at', 'updated_at']

    def validate_title(self, v):
        return _texte_obligatoire(v, "Le titre de la tâche est obligatoire.").strip()

    def validate_estimated_hours(self, v):
        if v is None or v < 0 or v > 200:
            raise serializers.ValidationError("L'estimation doit être comprise entre 0 et 200 heures.")
        return v

    def validate_logged_hours(self, v):
        if v is None or v < 0:
            raise serializers.ValidationError("Les heures passées ne peuvent pas être négatives.")
        return v

    def validate(self, attrs):
        story = attrs.get('story', getattr(self.instance, 'story', None))
        requete = self.context.get('request')
        if story and requete and not projets_visibles(requete.user).filter(pk=story.project_id).exists():
            raise serializers.ValidationError({'story': "User story introuvable."})
        user = attrs.get('assigned_to')
        if user and story and not story.project.members.filter(user=user).exists():
            raise serializers.ValidationError({'assigned_to': "Ce collaborateur ne fait pas partie de l'équipe du projet."})
        return attrs


class EpicSerializer(ProjetVisibleMixin, serializers.ModelSerializer):
    stories_count = serializers.SerializerMethodField()
    total_points = serializers.SerializerMethodField()
    done_points = serializers.SerializerMethodField()

    class Meta:
        model = Epic
        fields = ['id', 'project', 'code', 'title', 'description', 'color', 'order',
                  'stories_count', 'total_points', 'done_points', 'created_at']
        read_only_fields = ['code', 'created_at']

    def get_stories_count(self, obj):
        return len(obj.stories.all())

    def get_total_points(self, obj):
        return sum(s.story_points for s in obj.stories.all())

    def get_done_points(self, obj):
        return sum(s.story_points for s in obj.stories.all() if s.status == StoryStatus.DONE)

    def validate_title(self, v):
        return _texte_obligatoire(v, "Le titre de l'epic est obligatoire.").strip()

    def validate_color(self, v):
        if v and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise serializers.ValidationError("Couleur invalide (format #RRGGBB).")
        return v

    def validate(self, attrs):
        self.verifier_projet(attrs.get('project'))
        if self.instance and 'project' in attrs and attrs['project'] != self.instance.project:
            raise serializers.ValidationError({'project': "Une epic ne peut pas changer de projet."})
        return attrs


class UserStorySerializer(ProjetVisibleMixin, serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    sprint_name = serializers.CharField(source='sprint.name', read_only=True)
    sprint_status = serializers.CharField(source='sprint.status', read_only=True)
    epic_title = serializers.CharField(source='epic.title', read_only=True)
    epic_code = serializers.CharField(source='epic.code', read_only=True)
    epic_color = serializers.CharField(source='epic.color', read_only=True)
    tasks = TaskSerializer(many=True, read_only=True)
    total_tasks = serializers.SerializerMethodField()
    completed_tasks = serializers.SerializerMethodField()
    narrative = serializers.CharField(read_only=True)
    priority_label = serializers.CharField(read_only=True)
    criteria_count = serializers.IntegerField(read_only=True)
    ready_missing = serializers.ListField(read_only=True)
    is_ready = serializers.BooleanField(read_only=True)
    persona = serializers.CharField(max_length=80, required=False)

    class Meta:
        model = UserStory
        fields = [
            'id', 'code', 'project', 'sprint', 'sprint_name', 'sprint_status',
            'epic', 'epic_title', 'epic_code', 'epic_color',
            'title', 'persona', 'action', 'benefit', 'narrative', 'acceptance_criteria', 'notes',
            'priority', 'priority_label', 'story_points', 'status', 'status_display',
            'order', 'tasks', 'total_tasks', 'completed_tasks',
            'criteria_count', 'ready_missing', 'is_ready',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['code', 'created_at', 'updated_at']

    def get_total_tasks(self, obj):
        return len(obj.tasks.all())

    def get_completed_tasks(self, obj):
        return sum(1 for t in obj.tasks.all() if t.status == TaskStatus.DONE)

    # --- Champs du récit : obligatoires et sans préfixe en double -------------------------
    def validate_title(self, v):
        return _texte_obligatoire(v, "Donnez un titre court à la story.").strip()

    def validate_persona(self, v):
        v = nettoyer_recit('persona', v)
        return _texte_obligatoire(v, "Indiquez le rôle de l'utilisateur (ex. étudiant).")

    def validate_action(self, v):
        v = nettoyer_recit('action', v)
        return _texte_obligatoire(v, "Décrivez ce que l'utilisateur veut faire.")

    def validate_benefit(self, v):
        v = nettoyer_recit('benefit', v)
        return _texte_obligatoire(v, "Expliquez la valeur apportée (afin de …).")

    def validate_acceptance_criteria(self, v):
        return "\n".join(l.rstrip() for l in (v or "").strip().splitlines())

    def validate_story_points(self, v):
        if v not in POINTS_VALIDES:
            raise serializers.ValidationError("Utilisez la suite de Fibonacci : 1, 2, 3, 5, 8, 13 ou 21 (0 = non estimée).")
        return v

    def validate_priority(self, v):
        if v is None or not 1 <= v <= 100:
            raise serializers.ValidationError("La priorité doit être comprise entre 1 et 100.")
        return v

    def validate(self, attrs):
        projet = attrs.get('project', getattr(self.instance, 'project', None))
        self.verifier_projet(attrs.get('project'))
        if self.instance and 'project' in attrs and attrs['project'] != self.instance.project:
            raise serializers.ValidationError({'project': "Une story ne peut pas changer de projet."})

        sprint = attrs.get('sprint', getattr(self.instance, 'sprint', None))
        if 'sprint' in attrs and sprint is not None:
            if sprint.project_id != getattr(projet, 'id', None):
                raise serializers.ValidationError({'sprint': "Ce sprint appartient à un autre projet."})
            ancien = getattr(self.instance, 'sprint_id', None)
            if sprint.status == SprintStatus.COMPLETED and sprint.id != ancien:
                raise serializers.ValidationError({'sprint': "Ce sprint est clôturé : choisissez un sprint planifié ou en cours."})

        epic = attrs.get('epic')
        if epic is not None and epic.project_id != getattr(projet, 'id', None):
            raise serializers.ValidationError({'epic': "Cette epic appartient à un autre projet."})

        # Statut cohérent avec le sprint : sans sprint -> Backlog (sauf story déjà terminée) ; planifiée -> au moins « À faire »
        statut = attrs.get('status', getattr(self.instance, 'status', StoryStatus.BACKLOG))
        if sprint is None and statut != StoryStatus.DONE:
            statut = StoryStatus.BACKLOG
        elif sprint is not None and statut == StoryStatus.BACKLOG:
            statut = StoryStatus.TODO
        attrs['status'] = statut
        return attrs

    def create(self, validated_data):
        validated_data.setdefault('persona', 'utilisateur')
        if 'order' not in validated_data:
            dernier = UserStory.objects.filter(project=validated_data['project']).order_by('-order').first()
            validated_data['order'] = (dernier.order + 1) if dernier else 1
        return super().create(validated_data)


class SprintSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    project_key = serializers.CharField(source='project.key', read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True)
    total_points = serializers.IntegerField(read_only=True)
    completed_points = serializers.IntegerField(read_only=True)
    progress_percentage = serializers.FloatField(read_only=True)
    current_day = serializers.IntegerField(read_only=True)
    days_remaining = serializers.IntegerField(read_only=True)
    stories_count = serializers.SerializerMethodField()

    class Meta:
        model = Sprint
        fields = [
            'id', 'project', 'project_key', 'project_name',
            'name', 'sprint_number', 'goal', 'start_date', 'end_date',
            'status', 'status_display', 'velocity_planned', 'velocity_achieved',
            'total_points', 'completed_points', 'progress_percentage',
            'current_day', 'days_remaining', 'stories_count',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['velocity_planned', 'velocity_achieved', 'created_at', 'updated_at']
        validators = []   # numéro de sprint unique : vérifié dans validate() avec un message en français

    def get_stories_count(self, obj):
        return obj.stories.count()

    def validate_name(self, v):
        return _texte_obligatoire(v, "Le nom du sprint est obligatoire.").strip()

    def validate(self, attrs):
        requete = self.context.get('request')
        projet_saisi = attrs.get('project')
        if projet_saisi and requete and not projets_visibles(requete.user).filter(pk=projet_saisi.pk).exists():
            raise serializers.ValidationError({'project': "Projet introuvable."})
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'error': "La date de fin du sprint doit être postérieure à la date de début."})
        numero = attrs.get('sprint_number', getattr(self.instance, 'sprint_number', None))
        projet = attrs.get('project', getattr(self.instance, 'project', None))
        if numero and projet:
            doublon = Sprint.objects.filter(project=projet, sprint_number=numero)
            if self.instance:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError({'error': f"Le sprint n°{numero} existe déjà dans ce projet."})

        status_val = attrs.get('status', getattr(self.instance, 'status', SprintStatus.PLANNED))
        project = attrs.get('project', getattr(self.instance, 'project', None))
        if status_val == SprintStatus.ACTIVE and project:
            qs = Sprint.objects.filter(project=project, status=SprintStatus.ACTIVE)
            if self.instance:
                qs = qs.exclude(id=self.instance.id)
            if qs.exists():
                active_sp = qs.first()
                raise serializers.ValidationError(
                    {'error': f"Le sprint '{active_sp.name}' est déjà actif sur ce projet. Un seul sprint peut être actif à la fois."}
                )
        return attrs


class ProjectSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    total_sprints = serializers.IntegerField(read_only=True)
    total_stories = serializers.IntegerField(read_only=True)
    completed_stories = serializers.IntegerField(read_only=True)
    completion_percentage = serializers.FloatField(read_only=True)
    active_sprint = SprintSerializer(read_only=True)
    members = ProjectMemberSerializer(many=True, read_only=True)

    class Meta:
        model = Project
        fields = [
            'id', 'key', 'name', 'description', 'client_name',
            'status', 'status_display', 'start_date', 'end_date',
            'total_sprints', 'total_stories', 'completed_stories',
            'completion_percentage', 'active_sprint', 'members',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {'key': {'validators': []}}   # unicité vérifiée dans validate_key (message en français)

    def validate_key(self, v):
        v = (v or '').strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9]{1,9}", v):
            raise serializers.ValidationError("La clé doit contenir 2 à 10 lettres ou chiffres, sans espace (ex. BU).")
        doublon = Project.objects.filter(key=v)
        if self.instance:
            doublon = doublon.exclude(pk=self.instance.pk)
        if doublon.exists():
            raise serializers.ValidationError("Cette clé est déjà utilisée par un autre projet.")
        return v

    def validate_name(self, v):
        return _texte_obligatoire(v, "Le nom du projet est obligatoire.").strip()

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'error': "La date de fin du projet ne peut pas être antérieure à la date de début."})
        return attrs


class SprintDailySnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = SprintDailySnapshot
        fields = [
            'id', 'sprint', 'day_number', 'date', 'remaining_points',
            'ideal_points', 'burned_points', 'blocked_tasks_count', 'logged_hours_today'
        ]


class PlanningPokerVoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlanningPokerVote
        fields = [
            'id', 'session', 'user', 'voter_name', 'role', 'initials',
            'is_bot', 'vote_value', 'rationale', 'created_at'
        ]


class PlanningPokerSessionSerializer(serializers.ModelSerializer):
    votes = PlanningPokerVoteSerializer(many=True, read_only=True)
    story_code = serializers.CharField(source='story.code', read_only=True)
    story_title = serializers.CharField(source='story.title', read_only=True)
    story_points = serializers.IntegerField(source='story.story_points', read_only=True)

    class Meta:
        model = PlanningPokerSession
        fields = [
            'id', 'story', 'story_code', 'story_title', 'story_points',
            'status', 'round_number', 'suggested_estimate',
            'consensus_percentage', 'votes', 'created_at', 'updated_at'
        ]


