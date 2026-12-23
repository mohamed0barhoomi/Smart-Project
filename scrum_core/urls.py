from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    EpicViewSet, ProjectViewSet, SprintViewSet, UserStoryViewSet,
    TaskViewSet, ProjectMemberViewSet, UserListViewSet,
    PlanningPokerViewSet
)

router = DefaultRouter()
router.register(r'projects', ProjectViewSet, basename='project')
router.register(r'sprints', SprintViewSet, basename='sprint')
router.register(r'stories', UserStoryViewSet, basename='story')
router.register(r'epics', EpicViewSet, basename='epic')
router.register(r'tasks', TaskViewSet, basename='task')
router.register(r'members', ProjectMemberViewSet, basename='member')
router.register(r'users', UserListViewSet, basename='user')
router.register(r'poker', PlanningPokerViewSet, basename='poker')

urlpatterns = [
    path('api/', include(router.urls)),
]
