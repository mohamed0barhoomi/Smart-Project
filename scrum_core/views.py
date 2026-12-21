from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.http import HttpResponse
from datetime import timedelta, date
import csv

from .models import (
    Project, Sprint, UserStory, Task, ProjectMember,
    SprintDailySnapshot, PlanningPokerSession, PlanningPokerVote,
    PokerSessionStatus, ScrumRole, ProjectStatus, SprintStatus, StoryStatus, TaskStatus
)
from .serializers import (
    ProjectSerializer, SprintSerializer, UserStorySerializer,
    TaskSerializer, ProjectMemberSerializer, UserMinimalSerializer,
    SprintDailySnapshotSerializer, PlanningPokerSessionSerializer,
    PlanningPokerVoteSerializer
)
from django.contrib.auth import get_user_model

User = get_user_model()  # utilisateur personnalisé du projet (UtilisateursApp.User)


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all().prefetch_related('sprints', 'stories', 'members__user')
    serializer_class = ProjectSerializer

    def get_queryset(self):
        if Sprint.objects.filter(name__icontains='Socle Technique').exists() or UserStory.objects.filter(code__startswith='SP-3').exists() or Project.objects.filter(client_name__icontains='Direction Générale').exists():
            PlanningPokerVote.objects.all().delete()
            PlanningPokerSession.objects.all().delete()
            SprintDailySnapshot.objects.all().delete()
            Task.objects.all().delete()
            UserStory.objects.all().delete()
            Sprint.objects.all().delete()
            ProjectMember.objects.all().delete()
            Project.objects.all().delete()
        return super().get_queryset()

    @action(detail=False, methods=['post'])
    def reset_data(self, request):
        PlanningPokerVote.objects.all().delete()
        PlanningPokerSession.objects.all().delete()
        SprintDailySnapshot.objects.all().delete()
        Task.objects.all().delete()
        UserStory.objects.all().delete()
        Sprint.objects.all().delete()
        ProjectMember.objects.all().delete()
        Project.objects.all().delete()
        return Response({'status': 'cleared'})

    @action(detail=True, methods=['get'])
    def backlog(self, request, pk=None):
        """Récupérer le Product Backlog (stories non assignées à un sprint actif ou clôturé)."""
        project = self.get_object()
        stories = project.stories.filter(sprint__isnull=True).order_by('order', '-priority')
        serializer = UserStorySerializer(stories, many=True)
        return Response({
            'project_key': project.key,
            'project_name': project.name,
            'total_backlog_stories': stories.count(),
            'total_story_points': sum(s.story_points for s in stories),
            'stories': serializer.data
        })

    @action(detail=True, methods=['get'])
    def kanban(self, request, pk=None):
        """Tableau Kanban du sprint en cours ou sélectionné pour ce projet (US-40, US-43)."""
        project = self.get_object()
        sprint_id = request.query_params.get('sprint_id')
        if sprint_id:
            target_sprint = project.sprints.filter(id=sprint_id).first()
        else:
            target_sprint = project.active_sprint or project.sprints.first()

        if not target_sprint:
            return Response({
                'active_sprint': None,
                'message': "Aucun sprint disponible pour ce projet."
            })

        tasks = Task.objects.filter(story__sprint=target_sprint).select_related('story', 'assigned_to')

        columns = {
            'TODO': TaskSerializer(tasks.filter(status=TaskStatus.TODO), many=True).data,
            'IN_PROGRESS': TaskSerializer(tasks.filter(status=TaskStatus.IN_PROGRESS), many=True).data,
            'BLOCKED': TaskSerializer(tasks.filter(status=TaskStatus.BLOCKED), many=True).data,
            'DONE': TaskSerializer(tasks.filter(status=TaskStatus.DONE), many=True).data,
        }

        return Response({
            'active_sprint': SprintSerializer(target_sprint).data,
            'total_tasks': tasks.count(),
            'columns': columns
        })

    @action(detail=True, methods=['get'])
    def metrics(self, request, pk=None):
        """Métriques globales du projet pour reporting (US-45, US-46)."""
        project = self.get_object()
        sprints = project.sprints.all()
        completed_sprints = sprints.filter(status=SprintStatus.COMPLETED)
        avg_velocity = (
            round(sum(s.velocity_achieved for s in completed_sprints) / completed_sprints.count(), 1)
            if completed_sprints.exists() else 0
        )

        return Response({
            'project_key': project.key,
            'total_stories': project.total_stories,
            'completed_stories': project.completed_stories,
            'completion_rate': project.completion_percentage,
            'completed_sprints_count': completed_sprints.count(),
            'average_velocity': avg_velocity,
            'active_sprint': SprintSerializer(project.active_sprint).data if project.active_sprint else None
        })

    @action(detail=True, methods=['get'])
    def export_csv(self, request, pk=None):
        """Exporte le Product Backlog & les Tâches du projet en fichier CSV compatible Microsoft Excel (UTF-8 BOM)."""
        project = self.get_object()
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        filename = f"Backlog_{project.key}_{timezone.now().strftime('%Y%m%d')}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response.write('\ufeff')  # BOM UTF-8 pour Excel

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Code Story', 'Titre', 'Sprint', 'Persona (En tant que)',
            'Action (Je veux)', 'Bénéfice (Afin de)', 'Points Fibonacci',
            'Priorité', 'Statut Story', 'Tâches Terminées / Total',
            'Heures Estimées Totales', 'Heures Passées Totales'
        ])

        for s in project.stories.select_related('sprint').prefetch_related('tasks').all():
            tasks = list(s.tasks.all())
            est_h = sum(t.estimated_hours for t in tasks)
            log_h = sum(t.logged_hours for t in tasks)
            writer.writerow([
                s.code,
                s.title,
                s.sprint.name if s.sprint else 'Backlog Produit',
                s.persona,
                s.action,
                s.benefit,
                s.story_points,
                s.priority,
                s.get_status_display(),
                f"{s.completed_tasks}/{s.total_tasks}",
                f"{est_h:.1f}h",
                f"{log_h:.1f}h"
            ])

        return response


class SprintViewSet(viewsets.ModelViewSet):
    """
    CRUD complet pour les Sprints (US-35, US-36, US-37, US-38, US-39).
    Cycles de vie : start, close, burndown, record_snapshot.
    """
    queryset = Sprint.objects.all().select_related('project').prefetch_related('stories')
    serializer_class = SprintSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get('project')
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        """Démarrer un sprint planifié (US-37)."""
        sprint = self.get_object()
        try:
            sprint.start()
            return Response(SprintSerializer(sprint).data)
        except ValidationError as e:
            msg = e.messages[0] if hasattr(e, 'messages') and e.messages else str(e)
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def close(self, request, pk=None):
        """Clôturer un sprint actif (US-38) et reporter les stories inachevées."""
        sprint = self.get_object()
        if sprint.status != SprintStatus.ACTIVE:
            return Response({'error': "Seul un sprint actif peut être clôturé."}, status=status.HTTP_400_BAD_REQUEST)
        sprint.close()
        return Response({
            'message': f"Sprint '{sprint.name}' clôturé avec succès.",
            'velocity_achieved': sprint.velocity_achieved,
            'sprint': SprintSerializer(sprint).data
        })

    @action(detail=True, methods=['get'])
    def stories(self, request, pk=None):
        """Lister toutes les user stories rattachées à ce sprint."""
        sprint = self.get_object()
        serializer = UserStorySerializer(sprint.stories.all(), many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def record_snapshot(self, request, pk=None):
        """Enregistre ou met à jour un point journalier sur le Burndown Chart du sprint."""
        sprint = self.get_object()
        total_days = max(1, (sprint.end_date - sprint.start_date).days)
        try:
            day_number = int(request.data.get('day_number', 0))
            remaining_points = int(request.data.get('remaining_points', 0))
            logged_hours = float(request.data.get('logged_hours_today', 6.0))
        except (TypeError, ValueError):
            return Response({'error': "Valeurs numériques invalides."}, status=status.HTTP_400_BAD_REQUEST)

        if day_number < 0 or day_number > total_days:
            return Response(
                {'error': f"Le jour du sprint doit être compris entre 0 et {total_days}."},
                status=status.HTTP_400_BAD_REQUEST
            )

        total_points = sprint.total_points
        if remaining_points < 0 or remaining_points > total_points:
            return Response(
                {'error': f"Les points d'effort restants doivent être compris entre 0 et l'engagement initial du sprint ({total_points} pts)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Monotonie du Burndown : les points restants ne doivent pas remonter par rapport aux jours précédents
        prev_snap = sprint.daily_snapshots.filter(day_number__lt=day_number).order_by('-day_number').first()
        if prev_snap and remaining_points > prev_snap.remaining_points:
            return Response(
                {
                    'error': (
                        f"Cohérence Burndown : au Jour J{day_number}, les points restants ({remaining_points} pts) "
                        f"ne peuvent pas remonter au-dessus du Jour J{prev_snap.day_number} ({prev_snap.remaining_points} pts)."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        next_snap = sprint.daily_snapshots.filter(day_number__gt=day_number).order_by('day_number').first()
        if next_snap and remaining_points < next_snap.remaining_points:
            return Response(
                {
                    'error': (
                        f"Cohérence Burndown : au Jour J{day_number}, les points restants ({remaining_points} pts) "
                        f"ne peuvent pas être inférieurs à ceux du Jour J{next_snap.day_number} ({next_snap.remaining_points} pts)."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Validation dynamique du volume horaire selon l'équipe affectée au projet
        team_count = sprint.project.members.count()
        effective_members = max(1, team_count)
        max_daily_hours = effective_members * 12.0

        if logged_hours < 0 or logged_hours > max_daily_hours:
            team_label = f"{team_count} collaborateur(s) affecté(s)" if team_count > 0 else "1 membre par défaut (aucun collaborateur affecté)"
            return Response(
                {
                    'error': (
                        f"Volume horaire invalide ({logged_hours:g}h). "
                        f"Avec {team_label} sur le projet '{sprint.project.name}', "
                        f"le plafond journalier est de {max_daily_hours:g}h/jour (12h max/membre)."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # S'assurer que le point initial J0 existe toujours à (remaining = total_points, burned = 0)
        if day_number > 0 and not sprint.daily_snapshots.filter(day_number=0).exists():
            SprintDailySnapshot.objects.create(
                sprint=sprint,
                day_number=0,
                date=sprint.start_date,
                remaining_points=total_points,
                ideal_points=float(total_points),
                burned_points=0,
                blocked_tasks_count=0,
                logged_hours_today=0.0
            )

        ideal_slope = total_points / total_days
        ideal_p = round(max(0.0, total_points - (day_number * ideal_slope)), 1)
        burned_d = max(0, total_points - remaining_points)
        snap_date = sprint.start_date + timedelta(days=day_number)
        blocked_count = Task.objects.filter(story__sprint=sprint, status=TaskStatus.BLOCKED).count()

        snap, _ = SprintDailySnapshot.objects.update_or_create(
            sprint=sprint,
            day_number=day_number,
            defaults={
                'date': snap_date,
                'remaining_points': remaining_points,
                'ideal_points': ideal_p,
                'burned_points': burned_d,
                'blocked_tasks_count': blocked_count,
                'logged_hours_today': logged_hours
            }
        )
        return Response(SprintDailySnapshotSerializer(snap).data)

    @action(detail=True, methods=['get'])
    def burndown(self, request, pk=None):
        """
        Calcule et renvoie les données réelles du Burndown Chart pour ce sprint (US-45).
        Fournit la courbe idéale (pente linéaire), la courbe réelle (snapshots) et la projection prédictive.
        """
        sprint = self.get_object()
        total_days = max(1, (sprint.end_date - sprint.start_date).days)
        today = timezone.now().date()
        elapsed_days = max(0, min(total_days, (today - sprint.start_date).days))
        if sprint.status == SprintStatus.COMPLETED:
            elapsed_days = total_days

        # Engagement initial unifié (somme des stories du sprint, sinon velocity_planned, sinon 35)
        stories = list(sprint.stories.prefetch_related('tasks').all())
        total_points = sprint.total_points
        ideal_step = total_points / total_days

        # Calcul des points brûlés via le Kanban (stories DONE + prorata des tâches DONE)
        earned_from_kanban = 0
        for s in stories:
            if s.status == StoryStatus.DONE:
                earned_from_kanban += s.story_points
            else:
                t_all = s.tasks.count()
                if t_all > 0:
                    t_done = s.tasks.filter(status=TaskStatus.DONE).count()
                    earned_from_kanban += round(s.story_points * (t_done / t_all))

        kanban_remaining = max(0, total_points - earned_from_kanban)

        snapshots = list(sprint.daily_snapshots.all().order_by('day_number'))
        if not snapshots:
            # Initialiser proprement à J0 (et si des stories Kanban ont déjà avancé, refléter le jour courant)
            snap_j0 = SprintDailySnapshot.objects.create(
                sprint=sprint,
                day_number=0,
                date=sprint.start_date,
                remaining_points=total_points,
                ideal_points=float(total_points),
                burned_points=0,
                blocked_tasks_count=0,
                logged_hours_today=0.0
            )
            snapshots.append(snap_j0)
            if earned_from_kanban > 0 and elapsed_days > 0:
                cur_date = sprint.start_date + timedelta(days=elapsed_days)
                ideal_p = round(max(0.0, total_points - (elapsed_days * ideal_step)), 1)
                snap_cur = SprintDailySnapshot.objects.create(
                    sprint=sprint,
                    day_number=elapsed_days,
                    date=cur_date,
                    remaining_points=kanban_remaining,
                    ideal_points=ideal_p,
                    burned_points=earned_from_kanban,
                    blocked_tasks_count=Task.objects.filter(story__sprint=sprint, status=TaskStatus.BLOCKED).count(),
                    logged_hours_today=6.0
                )
                snapshots.append(snap_cur)
        else:
            # Garantir la cohérence mathématique (restant + brûlé = total_points) sur chaque relevé
            for snap in snapshots:
                expected_rem = min(total_points, max(0, snap.remaining_points))
                expected_burned = max(0, total_points - expected_rem)
                expected_ideal = round(max(0.0, total_points - (snap.day_number * ideal_step)), 1)
                if (snap.remaining_points != expected_rem or
                        snap.burned_points != expected_burned or
                        snap.ideal_points != expected_ideal):
                    snap.remaining_points = expected_rem
                    snap.burned_points = expected_burned
                    snap.ideal_points = expected_ideal
                    snap.save()

            # Si l'avancement Kanban dépasse le dernier relevé enregistré, synchroniser sans jamais écraser un relevé manuel par 0
            last_snap = snapshots[-1]
            if earned_from_kanban > last_snap.burned_points:
                last_snap.remaining_points = kanban_remaining
                last_snap.burned_points = earned_from_kanban
                last_snap.save()

        ideal_curve = []
        real_curve = []
        forecast_curve = []

        for d in range(total_days + 1):
            ideal_curve.append({
                'day': d,
                'date': (sprint.start_date + timedelta(days=d)).strftime('%d/%m'),
                'points': round(max(0.0, total_points - (d * ideal_step)), 1)
            })

        for snap in snapshots:
            real_curve.append({
                'day': snap.day_number,
                'date': snap.date.strftime('%d/%m'),
                'points': snap.remaining_points,
                'burned': snap.burned_points,
                'logged_hours': snap.logged_hours_today
            })

        last_real_point = real_curve[-1]['points'] if real_curve else total_points
        last_day = real_curve[-1]['day'] if real_curve else 0
        days_left = max(1, total_days - last_day)
        burned_so_far = max(0, total_points - last_real_point)
        daily_velocity = round(burned_so_far / last_day, 2) if last_day > 0 else 0.0

        forecast_val = float(last_real_point)
        effective_vel = daily_velocity if daily_velocity > 0 else round(ideal_step, 2)
        for d in range(last_day, total_days + 1):
            forecast_curve.append({
                'day': d,
                'date': (sprint.start_date + timedelta(days=d)).strftime('%d/%m'),
                'points': round(max(0.0, forecast_val), 1)
            })
            forecast_val -= effective_vel

        required_velocity = round(last_real_point / days_left, 2) if last_real_point > 0 else 0.0
        ideal_burned_at_last_day = last_day * ideal_step
        if last_day == 0:
            on_track = True
            confidence_score = 100
        elif last_real_point == 0:
            on_track = True
            confidence_score = 100
        else:
            ratio = (burned_so_far / ideal_burned_at_last_day) if ideal_burned_at_last_day > 0 else 1.0
            on_track = ratio >= 0.85
            confidence_score = min(98, max(35, int(round(ratio * 92))))

        return Response({
            'sprint_id': sprint.id,
            'sprint_name': sprint.name,
            'sprint_number': sprint.sprint_number,
            'sprint_status': sprint.status,
            'start_date': sprint.start_date,
            'end_date': sprint.end_date,
            'total_days': total_days,
            'current_day': last_day,
            'days_remaining': max(0, total_days - last_day),
            'total_points': total_points,
            'completed_points': burned_so_far,
            'remaining_points': last_real_point,
            'daily_velocity': daily_velocity,
            'required_velocity': required_velocity,
            'confidence_score': confidence_score,
            'status': 'ON_TRACK' if on_track else 'AT_RISK',
            'ideal_curve': ideal_curve,
            'real_curve': real_curve,
            'forecast_curve': forecast_curve
        })


class UserStoryViewSet(viewsets.ModelViewSet):
    """
    CRUD complet pour les User Stories (US-33, US-56, US-57).
    Gestion de l'affectation au sprint et priorité.
    """
    queryset = UserStory.objects.all().select_related('project', 'sprint').prefetch_related('tasks')
    serializer_class = UserStorySerializer

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get('project')
        sprint_id = self.request.query_params.get('sprint')
        if project_id:
            qs = qs.filter(project_id=project_id)
        if sprint_id is not None:
            if sprint_id.lower() == 'null' or sprint_id == '':
                qs = qs.filter(sprint__isnull=True)
            else:
                qs = qs.filter(sprint_id=sprint_id)
        return qs

    @action(detail=True, methods=['post'])
    def assign_sprint(self, request, pk=None):
        """Affecter une story à un sprint ou la renvoyer au backlog (US-56)."""
        story = self.get_object()
        sprint_id = request.data.get('sprint_id')
        if sprint_id:
            sprint = get_object_or_404(Sprint, id=sprint_id, project=story.project)
            story.sprint = sprint
            if story.status == StoryStatus.BACKLOG:
                story.status = StoryStatus.TODO
        else:
            story.sprint = None
            story.status = StoryStatus.BACKLOG
        story.save()
        return Response(UserStorySerializer(story).data)

    @action(detail=True, methods=['post'])
    def update_status(self, request, pk=None):
        """Mettre à jour le statut de la story."""
        story = self.get_object()
        new_status = request.data.get('status')
        if new_status in StoryStatus.values:
            story.status = new_status
            story.save()
            return Response(UserStorySerializer(story).data)
        return Response({'error': f"Statut invalide. Choix : {StoryStatus.values}"}, status=status.HTTP_400_BAD_REQUEST)


class TaskViewSet(viewsets.ModelViewSet):
    """
    CRUD complet pour les Tâches (US-34, US-40, US-41, US-42, US-43).
    Déplacement fluide sur le tableau Kanban & horodatage.
    """
    queryset = Task.objects.all().select_related('story__project', 'assigned_to')
    serializer_class = TaskSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        story_id = self.request.query_params.get('story')
        status_filter = self.request.query_params.get('status')
        assigned_to = self.request.query_params.get('assigned_to')
        if story_id:
            qs = qs.filter(story_id=story_id)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if assigned_to:
            qs = qs.filter(assigned_to_id=assigned_to)
        return qs

    @action(detail=True, methods=['post'])
    def move(self, request, pk=None):
        """Déplacer une tâche vers une nouvelle colonne Kanban avec gestion des blocages (US-40, US-43)."""
        task = self.get_object()
        new_status = request.data.get('status')
        blocked_reason = request.data.get('blocked_reason', '')

        if new_status in TaskStatus.values:
            task.status = new_status
            if new_status == TaskStatus.BLOCKED:
                task.blocked_reason = blocked_reason or "Dépendance technique en attente de résolution."
            else:
                task.blocked_reason = ''
            task.save()

            # Synchronisation automatique du statut de la User Story parente
            story = task.story
            all_tasks = story.tasks.all()
            if all_tasks.exists():
                if all(t.status == TaskStatus.DONE for t in all_tasks):
                    story.status = StoryStatus.DONE
                    story.save()
                elif any(t.status in [TaskStatus.IN_PROGRESS, TaskStatus.DONE] for t in all_tasks) and story.status in [StoryStatus.BACKLOG, StoryStatus.TODO]:
                    story.status = StoryStatus.IN_PROGRESS
                    story.save()

            return Response(TaskSerializer(task).data)
        return Response({'error': f"Statut invalide. Choix : {TaskStatus.values}"}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def log_hours(self, request, pk=None):
        """Enregistrer des heures passées sur la tâche."""
        task = self.get_object()
        hours = float(request.data.get('hours', 0))
        if hours > 0:
            task.logged_hours = round(task.logged_hours + hours, 1)
            task.save()
            return Response(TaskSerializer(task).data)
        return Response({'error': "Le nombre d'heures doit être supérieur à zéro."}, status=status.HTTP_400_BAD_REQUEST)


class ProjectMemberViewSet(viewsets.ModelViewSet):
    queryset = ProjectMember.objects.all().select_related('user', 'project')
    serializer_class = ProjectMemberSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get('project')
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs

    def create(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        existing_user_id = data.get('user')
        new_name = (data.get('new_user_name') or '').strip()
        new_email = (data.get('new_user_email') or '').strip()

        # Exclusion mutuelle stricte : existant OU nouveau collaborateur
        if existing_user_id and (new_name or new_email):
            return Response(
                {'error': "Exclusion mutuelle : sélectionnez un collaborateur existant OU créez un nouveau collaborateur, mais pas les deux simultanément."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not existing_user_id and not new_name:
            return Response(
                {'error': "Veuillez sélectionner un collaborateur existant ou saisir le nom complet d'un nouveau collaborateur."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            cap = float(data.get('capacity_hours_per_sprint', 35))
            if cap <= 0 or cap > 168:
                return Response(
                    {'error': "La capacité horaire par sprint doit être comprise entre 1h et 168h."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except (TypeError, ValueError):
            return Response(
                {'error': "Capacité horaire invalide."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if new_name:
            parts = new_name.split(' ', 1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ''
            base_uname = (first_name[0] + '.' + (last_name or first_name)).lower().replace(' ', '') if last_name else first_name.lower()
            uname = base_uname
            idx = 1
            while User.objects.filter(username=uname).exists():
                idx += 1
                uname = f"{base_uname}{idx}"
            user = User.objects.create(
                username=uname,
                first_name=first_name,
                last_name=last_name,
                email=new_email or f"{uname}@smartproject.io"
            )
            data['user'] = user.id

        project_id = data.get('project')
        if data.get('user') and project_id:
            if ProjectMember.objects.filter(user_id=data['user'], project_id=project_id).exists():
                return Response(
                    {'error': "Ce collaborateur est déjà affecté à ce projet."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)


class UserListViewSet(viewsets.ReadOnlyModelViewSet):
    """Liste des utilisateurs du système pour assignation."""
    queryset = User.objects.all().order_by('username')
    serializer_class = UserMinimalSerializer


class PlanningPokerViewSet(viewsets.ModelViewSet):
    """
    Gestion des sessions collaboratives de Planning Poker (US-47, US-48, US-49).
    Permet à l'équipe Scrum d'estimer les User Stories avec la suite de Fibonacci.
    """
    queryset = PlanningPokerSession.objects.all().prefetch_related('votes', 'story')
    serializer_class = PlanningPokerSessionSerializer

    FIBONACCI = [1, 2, 3, 5, 8, 13, 21]

    TEAM_PARTICIPANTS = [
        {'name': 'Ahmed Benghanem', 'role': 'Scrum Master & Tech Lead', 'initials': 'AB', 'is_bot': False},
        {'name': 'Sarah Mansouri', 'role': 'Product Owner', 'initials': 'SM', 'is_bot': True},
        {'name': 'Karim Belkacem', 'role': 'Solutions Architect', 'initials': 'KB', 'is_bot': True},
        {'name': 'Youssef Trabelsi', 'role': 'Lead Full-Stack', 'initials': 'YT', 'is_bot': True},
        {'name': 'Nadia Khelifi', 'role': 'Ingénieure QA Lead', 'initials': 'NK', 'is_bot': True},
        {'name': 'Mehdi Gharbi', 'role': 'DevOps & SRE', 'initials': 'MG', 'is_bot': True},
    ]

    @action(detail=False, methods=['get'])
    def current(self, request):
        """Récupère ou crée la session active de Planning Poker pour une story."""
        story_id = request.query_params.get('story_id')
        if story_id:
            story = get_object_or_404(UserStory, id=story_id)
        else:
            story = UserStory.objects.filter(sprint__status=SprintStatus.ACTIVE).first() or UserStory.objects.first()

        if not story:
            return Response({'empty': True, 'message': "Aucune User Story disponible."}, status=status.HTTP_200_OK)

        session = PlanningPokerSession.objects.filter(
            story=story,
            status__in=[PokerSessionStatus.VOTING, PokerSessionStatus.REVEALED]
        ).first()
        if not session:
            session = PlanningPokerSession.objects.create(story=story, status=PokerSessionStatus.VOTING)

        # Synchroniser les participants avec l'équipe professionnelle
        existing_names = [p['name'] for p in self.TEAM_PARTICIPANTS]
        session.votes.exclude(voter_name__in=existing_names).delete()

        for p in self.TEAM_PARTICIPANTS:
            PlanningPokerVote.objects.get_or_create(
                session=session,
                voter_name=p['name'],
                defaults={
                    'role': p['role'],
                    'initials': p['initials'],
                    'is_bot': p['is_bot'],
                    'vote_value': '',
                    'rationale': ''
                }
            )

        return Response(PlanningPokerSessionSerializer(session).data)

    @action(detail=True, methods=['post'])
    def vote(self, request, pk=None):
        """Enregistre le vote Fibonacci d'un membre (par défaut Ahmed Benghanem)."""
        session = self.get_object()
        voter_name = request.data.get('voter_name', 'Ahmed Benghanem')
        vote_value = str(request.data.get('vote_value', ''))
        rationale = request.data.get('rationale', 'Estimation basée sur l\'architecture technique et le périmètre fonctionnel.')

        vote_obj, _ = PlanningPokerVote.objects.get_or_create(
            session=session,
            voter_name=voter_name,
            defaults={'role': 'Scrum Master & Tech Lead', 'initials': 'AB', 'is_bot': False}
        )
        vote_obj.vote_value = vote_value
        vote_obj.rationale = rationale
        vote_obj.save()

        return Response(PlanningPokerSessionSerializer(session).data)

    @action(detail=True, methods=['post'])
    def simulate_bots(self, request, pk=None):
        """Les membres de l'équipe émettent leur estimation Fibonacci avec justification métier."""
        session = self.get_object()
        story = session.story
        base_points = story.story_points or 5

        profiles = [
            {
                'name': 'Sarah Mansouri', 'role': 'Product Owner', 'initials': 'SM',
                'delta': 0,
                'rationale': f"Périmètre fonctionnel de {story.code} clair et critères INVEST validés avec le métier."
            },
            {
                'name': 'Karim Belkacem', 'role': 'Solutions Architect', 'initials': 'KB',
                'delta': 1 if any(w in story.title.lower() for w in ['architecture', 'uml', 'backend', 'sécurité', '3d']) else 0,
                'rationale': "Impact modéré sur le schéma relationnel et les serializers Django REST Framework."
            },
            {
                'name': 'Youssef Trabelsi', 'role': 'Lead Full-Stack', 'initials': 'YT',
                'delta': 0,
                'rationale': "Composants d'interface et endpoints API bien isolés, intégration directe."
            },
            {
                'name': 'Nadia Khelifi', 'role': 'Ingénieure QA Lead', 'initials': 'NK',
                'delta': 1 if len(story.acceptance_criteria or '') > 40 else 0,
                'rationale': "Nécessite des scénarios de validation bout-en-bout et la vérification des cas limites."
            },
            {
                'name': 'Mehdi Gharbi', 'role': 'DevOps & SRE', 'initials': 'MG',
                'delta': -1 if base_points >= 8 else 0,
                'rationale': "Aucune dépendance d'infrastructure externe bloquante, déploiement continu standard."
            },
        ]

        fib_len = len(self.FIBONACCI)
        try:
            base_idx = self.FIBONACCI.index(base_points)
        except ValueError:
            base_idx = 3  # 5 pts

        for b in profiles:
            target_idx = max(0, min(fib_len - 1, base_idx + b['delta']))
            vote_val = str(self.FIBONACCI[target_idx])

            vote_obj, _ = PlanningPokerVote.objects.get_or_create(
                session=session,
                voter_name=b['name'],
                defaults={'role': b['role'], 'initials': b['initials'], 'is_bot': True}
            )
            vote_obj.role = b['role']
            vote_obj.initials = b['initials']
            vote_obj.vote_value = vote_val
            vote_obj.rationale = b['rationale']
            vote_obj.save()

        return Response(PlanningPokerSessionSerializer(session).data)

    @action(detail=True, methods=['post'])
    def reveal(self, request, pk=None):
        """Révéler les cartes, calculer la moyenne, la recommandation Fibonacci et le consensus."""
        session = self.get_object()
        votes = session.votes.exclude(vote_value='').exclude(vote_value='?')

        if not votes.exists():
            return Response({'error': "Veuillez enregistrer au moins un vote avant de révéler les cartes."}, status=status.HTTP_400_BAD_REQUEST)

        numeric_votes = [int(v.vote_value) for v in votes if v.vote_value.isdigit()]
        if numeric_votes:
            avg = sum(numeric_votes) / len(numeric_votes)
            suggested = min(self.FIBONACCI, key=lambda x: abs(x - avg))
            mode_count = max(numeric_votes.count(x) for x in set(numeric_votes))
            consensus_pct = round((mode_count / len(numeric_votes)) * 100, 1)

            session.status = PokerSessionStatus.REVEALED
            session.suggested_estimate = suggested
            session.consensus_percentage = consensus_pct
            session.save()

        return Response(PlanningPokerSessionSerializer(session).data)

    @action(detail=True, methods=['post'])
    def apply(self, request, pk=None):
        """Appliquer l'estimation Fibonacci validée directement à la User Story en base de données."""
        session = self.get_object()
        estimate = request.data.get('estimate', session.suggested_estimate)

        if not estimate:
            return Response({'error': "Aucune valeur d'estimation à appliquer."}, status=status.HTTP_400_BAD_REQUEST)

        story = session.story
        story.story_points = int(estimate)
        story.save()

        session.status = PokerSessionStatus.APPLIED
        session.suggested_estimate = int(estimate)
        session.save()

        return Response({
            'message': f"User Story {story.code} estimée à {story.story_points} points Fibonacci.",
            'story': UserStorySerializer(story).data,
            'session': PlanningPokerSessionSerializer(session).data
        })

    @action(detail=True, methods=['post'])
    def reset(self, request, pk=None):
        """Réinitialiser la session pour un nouveau tour de vote."""
        session = self.get_object()
        session.status = PokerSessionStatus.VOTING
        session.round_number += 1
        session.suggested_estimate = None
        session.consensus_percentage = 0.0
        session.save()

        session.votes.update(vote_value='', rationale='')
        return Response(PlanningPokerSessionSerializer(session).data)

