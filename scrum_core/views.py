from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.http import HttpResponse
from datetime import timedelta, date
import csv

from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from .models import (
    Epic, Project, Sprint, UserStory, Task, ProjectMember, FIBONACCI,
    SprintDailySnapshot, PlanningPokerSession, PlanningPokerVote,
    PokerSessionStatus, ScrumRole, ProjectStatus, SprintStatus, StoryStatus, TaskStatus
)
from .permissions import a_le_role, projets_visibles, role_dans
from .serializers import (
    EpicSerializer, ProjectSerializer, SprintSerializer, UserStorySerializer,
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
        return super().get_queryset().filter(pk__in=projets_visibles(self.request.user))

    def perform_create(self, serializer):
        projet = serializer.save()
        # Le créateur du projet en devient le Product Owner (et peut donc le voir et le gérer)
        ProjectMember.objects.get_or_create(user=self.request.user, project=projet,
                                            defaults={'role': ScrumRole.PRODUCT_OWNER})

    def _exiger_po(self, projet):
        if not a_le_role(self.request.user, projet, ScrumRole.PRODUCT_OWNER):
            raise PermissionDenied("Seul le Product Owner du projet peut le modifier ou le supprimer.")

    def perform_update(self, serializer):
        self._exiger_po(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._exiger_po(instance)
        instance.delete()

    @action(detail=False, methods=['post'])
    def reset_data(self, request):
        """Vide l'espace : supprime uniquement les projets dont l'utilisateur est Product Owner."""
        projets = Project.objects.filter(members__user=request.user, members__role=ScrumRole.PRODUCT_OWNER)
        nombre = projets.count()
        projets.delete()
        return Response({'status': 'cleared', 'deleted_projects': nombre})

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
        qs = super().get_queryset().filter(project__in=projets_visibles(self.request.user))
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
    User stories du Product Backlog : CRUD, affectation au sprint, classement, duplication,
    et génération à partir des besoins d'un projet SmartProjects (aperçu puis import).
    """
    queryset = UserStory.objects.all().select_related('project', 'sprint', 'epic').prefetch_related('tasks__assigned_to')
    serializer_class = UserStorySerializer

    def get_queryset(self):
        qs = super().get_queryset().filter(project__in=projets_visibles(self.request.user))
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
        """Planifier une story dans un sprint, ou la renvoyer au backlog."""
        story = self.get_object()
        sprint_id = request.data.get('sprint_id')
        if sprint_id:
            sprint = get_object_or_404(Sprint, id=sprint_id, project=story.project)
            if sprint.status == SprintStatus.COMPLETED:
                return Response({'error': "Ce sprint est clôturé."}, status=status.HTTP_400_BAD_REQUEST)
            story.sprint = sprint
            if story.status == StoryStatus.BACKLOG:
                story.status = StoryStatus.TODO
        else:
            story.sprint = None
            if story.status != StoryStatus.DONE:
                story.status = StoryStatus.BACKLOG
        story.save()
        return Response(UserStorySerializer(story).data)

    @action(detail=True, methods=['post'])
    def update_status(self, request, pk=None):
        """Mettre à jour le statut de la story (une story sans sprint reste au backlog)."""
        story = self.get_object()
        new_status = request.data.get('status')
        if new_status not in StoryStatus.values:
            return Response({'error': f"Statut invalide. Choix : {StoryStatus.values}"}, status=status.HTTP_400_BAD_REQUEST)
        if story.sprint is None and new_status not in (StoryStatus.BACKLOG, StoryStatus.DONE):
            return Response({'error': "Planifiez d'abord la story dans un sprint."}, status=status.HTTP_400_BAD_REQUEST)
        story.status = new_status
        story.save()
        return Response(UserStorySerializer(story).data)

    @action(detail=False, methods=['post'])
    def reorder(self, request):
        """Nouvel ordre du backlog (glisser-déposer) : {"project": id, "ids": [ids dans l'ordre]}."""
        projet = get_object_or_404(projets_visibles(request.user), pk=request.data.get('project'))
        ids = request.data.get('ids') or []
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            return Response({'error': "Liste d'identifiants invalide."}, status=status.HTTP_400_BAD_REQUEST)
        stories = {st.id: st for st in UserStory.objects.filter(project=projet, id__in=ids)}
        if len(stories) != len(set(ids)):
            return Response({'error': "Certaines stories n'appartiennent pas à ce projet."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            for rang, sid in enumerate(ids, start=1):
                if stories[sid].order != rang:
                    UserStory.objects.filter(pk=sid).update(order=rang)
        return Response({'status': 'ok'})

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        source = self.get_object()
        copie = UserStory.objects.create(
            project=source.project, epic=source.epic, title=f"{source.title} (copie)"[:200],
            persona=source.persona, action=source.action, benefit=source.benefit,
            acceptance_criteria=source.acceptance_criteria, notes=source.notes,
            priority=source.priority, story_points=source.story_points, status=StoryStatus.BACKLOG,
            order=source.order,
        )
        return Response(UserStorySerializer(copie).data, status=status.HTTP_201_CREATED)

    # --- Génération depuis les besoins d'un projet SmartProjects -----------------------------
    @action(detail=False, methods=['get'])
    def import_sources(self, request):
        """Projets SmartProjects de l'utilisateur qui ont des besoins fonctionnels."""
        from .generation import sources_disponibles
        return Response(sources_disponibles(request.user))

    @action(detail=False, methods=['post'])
    def import_preview(self, request):
        """Propose des epics et des user stories (récit, critères, points) sans rien enregistrer."""
        from Chat_App.groq_client import ErreurLLM
        from .generation import ErreurGeneration, proposer_stories
        projet = get_object_or_404(projets_visibles(request.user), pk=request.data.get('project'))
        try:
            apercu = proposer_stories(request.user, request.data.get('source'), projet)
        except ErreurLLM as e:
            return Response({'error': f"L'IA n'a pas pu générer les stories : {e}"}, status=status.HTTP_502_BAD_GATEWAY)
        except ErreurGeneration as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(apercu)

    @action(detail=False, methods=['post'])
    def import_apply(self, request):
        """Enregistre les epics/stories retenues dans l'aperçu (toutes vont dans le Product Backlog)."""
        from .generation import enregistrer_import
        projet = get_object_or_404(projets_visibles(request.user), pk=request.data.get('project'))
        epics = request.data.get('epics')
        if not isinstance(epics, list) or not epics:
            return Response({'error': "Aucune story à importer."}, status=status.HTTP_400_BAD_REQUEST)
        resultat = enregistrer_import(projet, epics)
        if not resultat['stories']:
            return Response({'error': "Aucune story valide à importer."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(resultat, status=status.HTTP_201_CREATED)


class EpicViewSet(viewsets.ModelViewSet):
    """Epics du projet : regroupent les user stories par grand objectif métier."""
    queryset = Epic.objects.all().select_related('project').prefetch_related('stories')
    serializer_class = EpicSerializer

    def get_queryset(self):
        qs = super().get_queryset().filter(project__in=projets_visibles(self.request.user))
        project_id = self.request.query_params.get('project')
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs


class TaskViewSet(viewsets.ModelViewSet):
    """
    CRUD complet pour les Tâches (US-34, US-40, US-41, US-42, US-43).
    Déplacement fluide sur le tableau Kanban & horodatage.
    """
    queryset = Task.objects.all().select_related('story__project', 'assigned_to')
    serializer_class = TaskSerializer

    def get_queryset(self):
        qs = super().get_queryset().filter(story__project__in=projets_visibles(self.request.user))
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

            synchroniser_story(task.story)

            return Response(TaskSerializer(task).data)
        return Response({'error': f"Statut invalide. Choix : {TaskStatus.values}"}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def log_hours(self, request, pk=None):
        """Enregistrer des heures passées sur la tâche."""
        task = self.get_object()
        try:
            hours = float(str(request.data.get('hours', '')).replace(',', '.'))
        except (TypeError, ValueError):
            hours = 0
        if not 0 < hours <= 24:
            return Response({'error': "Saisissez un nombre d'heures entre 0,1 et 24."}, status=status.HTTP_400_BAD_REQUEST)
        task.logged_hours = round(task.logged_hours + hours, 1)
        task.save()
        return Response(TaskSerializer(task).data)

    def perform_update(self, serializer):
        task = serializer.save()
        synchroniser_story(task.story)

    def perform_destroy(self, instance):
        story = instance.story
        instance.delete()
        synchroniser_story(story)


def synchroniser_story(story):
    """Le statut d'une story planifiée suit ses tâches : toutes finies -> Terminé ; une reprise -> En cours."""
    if story.sprint_id is None:
        return
    statuts = list(story.tasks.values_list('status', flat=True))
    if not statuts:
        return
    nouveau = story.status
    if all(s == TaskStatus.DONE for s in statuts):
        nouveau = StoryStatus.DONE
    elif story.status == StoryStatus.DONE:
        nouveau = StoryStatus.IN_PROGRESS
    elif any(s in (TaskStatus.IN_PROGRESS, TaskStatus.DONE, TaskStatus.BLOCKED) for s in statuts) and story.status == StoryStatus.TODO:
        nouveau = StoryStatus.IN_PROGRESS
    if nouveau != story.status:
        story.status = nouveau
        story.save(update_fields=['status', 'updated_at'])


class ProjectMemberViewSet(viewsets.ModelViewSet):
    queryset = ProjectMember.objects.all().select_related('user', 'project')
    serializer_class = ProjectMemberSerializer

    def get_queryset(self):
        qs = super().get_queryset().filter(project__in=projets_visibles(self.request.user))
        project_id = self.request.query_params.get('project')
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs

    def _exiger_gestion(self, projet):
        if not a_le_role(self.request.user, projet, ScrumRole.PRODUCT_OWNER, ScrumRole.SCRUM_MASTER):
            raise PermissionDenied("Seuls le Product Owner et le Scrum Master gèrent l'équipe.")

    def perform_update(self, serializer):
        self._exiger_gestion(serializer.instance.project)
        if serializer.validated_data.get('project', serializer.instance.project) != serializer.instance.project:
            raise PermissionDenied("Un membre ne peut pas changer de projet.")
        serializer.save()

    def perform_destroy(self, instance):
        self._exiger_gestion(instance.project)
        if instance.role == ScrumRole.PRODUCT_OWNER and instance.project.members.filter(role=ScrumRole.PRODUCT_OWNER).count() == 1:
            raise PermissionDenied("Le projet doit garder au moins un Product Owner.")
        instance.delete()

    def create(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        projet = get_object_or_404(projets_visibles(request.user), pk=data.get('project'))
        self._exiger_gestion(projet)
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
    Planning Poker : chaque membre de l'équipe du projet vote en suite de Fibonacci, puis on révèle les cartes,
    on calcule le consensus et on applique l'estimation à la story.
    """
    queryset = PlanningPokerSession.objects.all().prefetch_related('votes', 'story')
    serializer_class = PlanningPokerSessionSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    FIBONACCI = FIBONACCI
    VALEURS = [str(v) for v in FIBONACCI] + ['?']

    def get_queryset(self):
        return super().get_queryset().filter(story__project__in=projets_visibles(self.request.user))

    @staticmethod
    def _frais(session):
        """Sérialise la session relue en base (les votes préchargés par get_object() seraient périmés)."""
        return PlanningPokerSessionSerializer(PlanningPokerSession.objects.prefetch_related('votes').get(pk=session.pk)).data

    @staticmethod
    def _nom(user):
        nom = f"{user.first_name} {user.last_name}".strip()
        return nom or user.username

    def _synchroniser_participants(self, session):
        """Les votants sont les membres du projet ; les anciens votants fictifs sont retirés.
        N'écrit en base que si quelque chose change (cette lecture est appelée souvent)."""
        membres = list(session.story.project.members.select_related('user'))
        votes = {v.user_id: v for v in session.votes.all()}
        ids_membres = {m.user_id for m in membres}
        obsoletes = [v.id for uid, v in votes.items() if uid is None or uid not in ids_membres]
        obsoletes += list(session.votes.filter(user__isnull=True).values_list('id', flat=True))
        if obsoletes:
            PlanningPokerVote.objects.filter(id__in=obsoletes).delete()
        for m in membres:
            nom = self._nom(m.user)
            initiales = ("".join(p[0] for p in nom.split()[:2]).upper() or nom[:2].upper())[:5]
            role = m.get_role_display()
            v = votes.get(m.user_id)
            if v is None:
                PlanningPokerVote.objects.create(session=session, user=m.user, voter_name=nom, role=role,
                                                 initials=initiales, is_bot=False, vote_value='')
            elif (v.voter_name, v.role, v.initials) != (nom, role, initiales):
                v.voter_name, v.role, v.initials = nom, role, initiales
                v.save(update_fields=['voter_name', 'role', 'initials'])

    @action(detail=False, methods=['get'])
    def current(self, request):
        """Session de vote en cours pour une story (créée au besoin)."""
        stories = UserStory.objects.filter(project__in=projets_visibles(request.user))
        story_id = request.query_params.get('story_id')
        if story_id:
            story = get_object_or_404(stories, id=story_id)
        else:
            story = stories.filter(sprint__status=SprintStatus.ACTIVE).first() or stories.first()
        if not story:
            return Response({'empty': True, 'message': "Aucune User Story disponible."}, status=status.HTTP_200_OK)

        with transaction.atomic():
            actives = PlanningPokerSession.objects.filter(
                story=story, status__in=[PokerSessionStatus.VOTING, PokerSessionStatus.REVEALED]).order_by('id')
            session = actives.first() or PlanningPokerSession.objects.create(story=story, status=PokerSessionStatus.VOTING)
            # Une seule session ouverte par story : un doublon (requêtes simultanées) est fusionné dans la plus ancienne
            for doublon in actives.exclude(pk=session.pk):
                for v in doublon.votes.exclude(vote_value=''):
                    session.votes.filter(user=v.user, vote_value='').update(vote_value=v.vote_value, rationale=v.rationale)
                doublon.delete()
            self._synchroniser_participants(session)
        return Response(self._frais(session))

    @action(detail=True, methods=['post'])
    def vote(self, request, pk=None):
        """Vote de l'utilisateur connecté (1, 2, 3, 5, 8, 13, 21 ou « ? »)."""
        session = self.get_object()
        if session.status != PokerSessionStatus.VOTING:
            return Response({'error': "Les cartes sont déjà révélées : lancez un nouveau tour pour revoter."},
                            status=status.HTTP_400_BAD_REQUEST)
        valeur = str(request.data.get('vote_value', '')).strip()
        if valeur not in self.VALEURS:
            return Response({'error': "Choisissez une carte : 1, 2, 3, 5, 8, 13, 21 ou ?."}, status=status.HTTP_400_BAD_REQUEST)
        nom = self._nom(request.user)
        vote, _ = PlanningPokerVote.objects.get_or_create(
            session=session, user=request.user,
            defaults={'voter_name': nom, 'role': role_dans(request.user, session.story.project) or '',
                      'initials': nom[:2].upper()})
        vote.vote_value = valeur
        vote.rationale = (request.data.get('rationale') or '').strip()[:500]
        vote.save()
        return Response(self._frais(session))

    @action(detail=True, methods=['post'])
    def simulate_bots(self, request, pk=None):
        """Démo / équipe absente : propose un vote pour les membres qui n'ont pas encore voté."""
        session = self.get_object()
        story = session.story
        base = story.story_points if story.story_points in self.FIBONACCI else 5
        idx = self.FIBONACCI.index(base)
        ecarts = [0, 1, 0, -1, 0, 1]
        for n, vote in enumerate(session.votes.filter(vote_value='').exclude(user=request.user)):
            cible = self.FIBONACCI[max(0, min(len(self.FIBONACCI) - 1, idx + ecarts[n % len(ecarts)]))]
            vote.vote_value = str(cible)
            vote.is_bot = True
            vote.rationale = "Vote simulé (à confirmer par le membre)."
            vote.save()
        return Response(self._frais(session))

    @action(detail=True, methods=['post'])
    def reveal(self, request, pk=None):
        """Révéler les cartes : estimation suggérée (Fibonacci la plus proche de la moyenne) et consensus."""
        session = self.get_object()
        numeriques = [int(v) for v in session.votes.values_list('vote_value', flat=True) if v.isdigit()]
        if not numeriques:
            return Response({'error': "Il faut au moins un vote chiffré avant de révéler les cartes."},
                            status=status.HTTP_400_BAD_REQUEST)
        moyenne = sum(numeriques) / len(numeriques)
        session.suggested_estimate = min(self.FIBONACCI, key=lambda x: (abs(x - moyenne), x))
        session.consensus_percentage = round(max(numeriques.count(x) for x in set(numeriques)) / len(numeriques) * 100, 1)
        session.status = PokerSessionStatus.REVEALED
        session.save()
        return Response(self._frais(session))

    @action(detail=True, methods=['post'])
    def apply(self, request, pk=None):
        """Appliquer l'estimation retenue à la story."""
        session = self.get_object()
        try:
            estimation = int(request.data.get('estimate') or session.suggested_estimate or 0)
        except (TypeError, ValueError):
            estimation = 0
        if estimation not in self.FIBONACCI:
            return Response({'error': "L'estimation doit être une valeur de Fibonacci (1, 2, 3, 5, 8, 13, 21)."},
                            status=status.HTTP_400_BAD_REQUEST)
        story = session.story
        story.story_points = estimation
        story.save()
        session.status = PokerSessionStatus.APPLIED
        session.suggested_estimate = estimation
        session.save()
        return Response({
            'message': f"{story.code} estimée à {estimation} points.",
            'story': UserStorySerializer(story).data,
            'session': self._frais(session)
        })

    @action(detail=True, methods=['post'])
    def reset(self, request, pk=None):
        """Nouveau tour de vote."""
        session = self.get_object()
        session.status = PokerSessionStatus.VOTING
        session.round_number += 1
        session.suggested_estimate = None
        session.consensus_percentage = 0.0
        session.save()
        session.votes.update(vote_value='', rationale='', is_bot=False)
        return Response(self._frais(session))
