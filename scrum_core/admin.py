from django.contrib import admin
from .models import (
    Project, Sprint, UserStory, Task, ProjectMember,
    SprintDailySnapshot, PlanningPokerSession, PlanningPokerVote
)


class ProjectMemberInline(admin.TabularInline):

    model = ProjectMember
    extra = 1


class SprintInline(admin.TabularInline):
    model = Sprint
    extra = 0
    show_change_link = True
    fields = ('sprint_number', 'name', 'status', 'start_date', 'end_date', 'velocity_planned', 'velocity_achieved')


class TaskInline(admin.TabularInline):
    model = Task
    extra = 0
    show_change_link = True
    fields = ('code', 'title', 'assigned_to', 'status', 'estimated_hours', 'logged_hours')


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('key', 'name', 'status', 'client_name', 'start_date', 'total_stories_count', 'progress_display')
    list_filter = ('status', 'start_date')
    search_fields = ('key', 'name', 'client_name', 'description')
    inlines = [ProjectMemberInline, SprintInline]

    def total_stories_count(self, obj):
        return obj.total_stories
    total_stories_count.short_description = "Stories"

    def progress_display(self, obj):
        return f"{obj.completion_percentage}%"
    progress_display.short_description = "Avancement"


@admin.register(Sprint)
class SprintAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'sprint_number', 'status', 'start_date', 'end_date', 'total_points_display', 'progress_display')
    list_filter = ('status', 'project')
    search_fields = ('name', 'goal', 'project__name', 'project__key')

    def total_points_display(self, obj):
        return f"{obj.completed_points} / {obj.total_points} pts"
    total_points_display.short_description = "Effort réalisé"

    def progress_display(self, obj):
        return f"{obj.progress_percentage}%"
    progress_display.short_description = "Progression"


@admin.register(UserStory)
class UserStoryAdmin(admin.ModelAdmin):
    list_display = ('code', 'title', 'project', 'sprint', 'priority', 'story_points', 'status')
    list_filter = ('status', 'priority', 'project', 'sprint')
    search_fields = ('code', 'title', 'action', 'benefit')
    inlines = [TaskInline]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('code', 'title', 'story', 'assigned_to', 'status', 'estimated_hours', 'logged_hours')
    list_filter = ('status', 'story__project', 'assigned_to')
    search_fields = ('code', 'title', 'description', 'blocked_reason')


@admin.register(ProjectMember)
class ProjectMemberAdmin(admin.ModelAdmin):
    list_display = ('user', 'project', 'role', 'skills', 'capacity_hours_per_sprint')
    list_filter = ('role', 'project')
    search_fields = ('user__username', 'skills', 'project__name')


@admin.register(SprintDailySnapshot)
class SprintDailySnapshotAdmin(admin.ModelAdmin):
    list_display = ('sprint', 'day_number', 'date', 'remaining_points', 'ideal_points', 'burned_points', 'blocked_tasks_count')
    list_filter = ('sprint',)


class PlanningPokerVoteInline(admin.TabularInline):
    model = PlanningPokerVote
    extra = 0


@admin.register(PlanningPokerSession)
class PlanningPokerSessionAdmin(admin.ModelAdmin):
    list_display = ('story', 'round_number', 'status', 'suggested_estimate', 'consensus_percentage', 'created_at')
    list_filter = ('status',)
    inlines = [PlanningPokerVoteInline]



