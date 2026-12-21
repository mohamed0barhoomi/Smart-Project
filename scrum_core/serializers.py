from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()  # utilisateur personnalisé du projet (UtilisateursApp.User)
from .models import (
    Project, Sprint, UserStory, Task, ProjectMember,
    SprintDailySnapshot, PlanningPokerSession, PlanningPokerVote,
    ScrumRole, ProjectStatus, SprintStatus, StoryStatus, TaskStatus
)



class UserMinimalSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name', 'email', 'full_name']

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


class UserStorySerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    sprint_name = serializers.CharField(source='sprint.name', read_only=True)
    tasks = TaskSerializer(many=True, read_only=True)
    total_tasks = serializers.IntegerField(read_only=True)
    completed_tasks = serializers.IntegerField(read_only=True)

    class Meta:
        model = UserStory
        fields = [
            'id', 'code', 'project', 'sprint', 'sprint_name',
            'title', 'persona', 'action', 'benefit', 'acceptance_criteria',
            'priority', 'story_points', 'status', 'status_display',
            'order', 'tasks', 'total_tasks', 'completed_tasks',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['code', 'created_at', 'updated_at']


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

    def get_stories_count(self, obj):
        return obj.stories.count()

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'error': "La date de fin du sprint doit être postérieure à la date de début."})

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
            'id', 'session', 'voter_name', 'role', 'initials',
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


