from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.conf import settings

from AbonnementsApp.models import (Paiement, abonnement_en_cours, mettre_a_jour_expirations,
                                   nb_abonnements_actifs, revenus_du_mois)
from AbonnementsApp.statistiques import alertes_admin, repartition_par_plan, revenus_par_mois
from Estimation_App.models import Estimation

from . import otp
from .forms import (CodeOTPForm, ConnexionForm, InscriptionForm, MotDePasseForm, ProfilForm,
                    ReinitialiserMotDePasseForm, UtilisateurCreateForm, UtilisateurUpdateForm)
from .listes import lire_choix, lire_date, options_tri, trier, veut_pdf
from .models import User
from .pdf import pdf_fiche_utilisateur, pdf_liste


def est_admin(user):
    return user.is_superuser or user.role == 'ADMIN'


def admin_requis(vue):
    @wraps(vue)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not est_admin(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return wrapper


def paginer(request, queryset, par_page=10):
    page = Paginator(queryset, par_page).get_page(request.GET.get('page'))
    page.plage = page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1)
    return page


def _url_existe(nom):
    """True si ce nom d'URL existe dans le projet (les apps des autres membres peuvent être absentes)."""
    try:
        reverse(nom)
        return True
    except NoReverseMatch:
        return False


def _projets_disponibles():
    """True seulement si le modèle Projet des amis (related_name='projets') est installé."""
    return any(r.get_accessor_name() == 'projets' for r in User._meta.related_objects)


def _nb_projets(utilisateur):
    return utilisateur.projets.count() if _projets_disponibles() else None


def accueil(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    from AbonnementsApp.essai import limite_essai, prix_pro
    return render(request, 'accueil.html', {"essai_projets": limite_essai(), "prix_pro": prix_pro()})


@never_cache
def connexion(request):
    if request.user.is_authenticated:
        return redirect('utilisateur:dashboard')

    form = ConnexionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        identifiant = form.cleaned_data['username'].strip()
        if "@" in identifiant:   # connexion avec l'adresse e-mail
            compte = User.objects.filter(email__iexact=identifiant).first()
            identifiant = compte.username if compte else identifiant
        user = authenticate(request, username=identifiant, password=form.cleaned_data['password'])
        if user is None:
            form.add_error(None, "E-mail (ou nom d'utilisateur) ou mot de passe incorrect.")
        else:
            login(request, user)
            suivant = request.GET.get('next')
            if suivant and url_has_allowed_host_and_scheme(suivant, allowed_hosts={request.get_host()}):
                return redirect(suivant)
            return redirect('utilisateur:dashboard')

    return render(request, 'auth/login.html', {"form": form})


def deconnexion(request):
    if request.method == "POST":
        logout(request)
    return redirect('utilisateur:login')


def _nom_utilisateur_libre(email):
    """Crée un nom d'utilisateur à partir de l'e-mail (ali.ben@gmail.com -> ali.ben, puis ali.ben2...)."""
    base = "".join(c for c in email.split("@")[0] if c.isalnum() or c in "._-")[:140] or "client"
    nom, numero = base, 1
    while User.objects.filter(username__iexact=nom).exists():
        numero += 1
        nom = f"{base}{numero}"
    return nom


CLE_PREREMPLIR = "inscription_preremplir"   # infos gardées par « Modifier mon adresse »


@never_cache
def inscription(request):
    """Étape 1 : formulaire. Si tout est valide, on envoie un code par e-mail (le compte n'est pas encore créé)."""
    if request.user.is_authenticated:
        return redirect('utilisateur:dashboard')

    # Après « Modifier mon adresse », on reprend les informations déjà saisies (sauf le mot de passe).
    form = InscriptionForm(request.POST if request.method == "POST" else None,
                           initial=request.session.pop(CLE_PREREMPLIR, None))
    if request.method == "POST" and form.is_valid():
        try:
            otp.demarrer(request, form.cleaned_data)
        except Exception as e:   # serveur SMTP injoignable, identifiants e-mail faux...
            print(f"[OTP] envoi impossible -> {e}")
            otp.terminer(request)
            form.add_error(None, "Impossible d'envoyer l'e-mail de confirmation pour le moment. Réessayez dans quelques minutes.")
        else:
            return redirect('utilisateur:inscription_verifier')

    return render(request, 'auth/inscription.html', {"form": form})


@never_cache
def inscriptionVerifier(request):
    """Étape 2 : saisie du code. Le compte est créé et activé seulement si le code est correct."""
    attente = otp.en_attente(request)
    if attente is None:
        messages.error(request, "Votre inscription a expiré. Remplissez à nouveau le formulaire.")
        return redirect('utilisateur:inscription')

    form = CodeOTPForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        valide, erreur = otp.verifier(request, form.cleaned_data['code'])
        if not valide:
            form.add_error('code', erreur)
        elif User.objects.filter(email__iexact=attente["email"]).exists():
            otp.terminer(request)
            messages.error(request, "Cette adresse e-mail vient d'être utilisée pour un autre compte.")
            return redirect('utilisateur:inscription')
        else:
            otp.terminer(request)
            user = User.objects.create(
                username=_nom_utilisateur_libre(attente["email"]),
                email=attente["email"],
                password=attente["password"],          # déjà haché par make_password
                first_name=attente["first_name"],
                last_name=attente["last_name"],
                telephone=attente["telephone"],
                role='USER',                           # une inscription crée toujours un client
                is_active=True,
            )
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, "Adresse e-mail confirmée : votre compte est créé. Bienvenue !")
            return redirect('utilisateur:dashboard')

    return render(request, 'auth/inscription_code.html', {
        "form": form,
        "email": attente["email"],
        "attente_renvoi": otp.secondes_avant_renvoi(request),
        "minutes": settings.OTP_DUREE_MINUTES,
        "mode_console": settings.EMAIL_BACKEND.endswith("console.EmailBackend"),
    })


@require_POST
def inscriptionRenvoyer(request):
    if otp.en_attente(request) is None:
        return redirect('utilisateur:inscription')
    attente = otp.secondes_avant_renvoi(request)
    if attente:
        messages.error(request, f"Patientez encore {attente} secondes avant de demander un nouveau code.")
    else:
        try:
            otp.renvoyer(request)
            messages.success(request, "Un nouveau code vous a été envoyé.")
        except Exception as e:
            print(f"[OTP] envoi impossible -> {e}")
            messages.error(request, "Impossible d'envoyer l'e-mail pour le moment. Réessayez dans quelques minutes.")
    return redirect('utilisateur:inscription_verifier')


@require_POST
def inscriptionAnnuler(request):
    """« Modifier mon adresse » : on abandonne l'inscription en attente, mais le formulaire reste prérempli."""
    attente = otp.terminer(request)
    if attente:
        request.session[CLE_PREREMPLIR] = {cle: attente.get(cle, "")
                                           for cle in ("first_name", "last_name", "email", "telephone")}
    return redirect('utilisateur:inscription')


MODULES_CLIENT = [
    {"titre": "Mes projets", "description": "Décrire une idée et générer les besoins et les diagrammes UML.", "url": "projet_list", "icone": "layers"},
    {"titre": "Recommandations", "description": "Les organisations qui correspondent à chacun de vos projets.", "url": "entreprise:recommandations_projets", "icone": "building"},
    {"titre": "Rapports", "description": "Coût, délai et résumé de vos projets.", "url": None},
    {"titre": "Espace Scrum", "description": "Backlog, sprints et suivi des tâches.", "url": None},
    {"titre": "Mon abonnement", "description": "Votre offre, ses dates et le statut de vos paiements.", "url": "abonnement:offres", "icone": "card"},
    {"titre": "Mon profil", "description": "Vos informations personnelles et votre mot de passe.", "url": "utilisateur:profil", "icone": "user"},
]


def stats_estimations(nb_graphique=10):
    """Totaux des estimations de tous les projets + données des 2 graphiques."""
    # Estimation_App garde un historique : on ne compte que la dernière estimation terminée de chaque projet.
    vues, dernieres = set(), []   # du plus récent au plus ancien
    for e in Estimation.objects.filter(etat="terminee").select_related("projet").order_by("-created_at", "-pk"):
        if e.projet_id not in vues:
            vues.add(e.projet_id)
            dernieres.append(e)
    nb = len(dernieres)
    # Les plus récentes pour les graphiques (dans l'ordre chronologique, de gauche à droite)
    recentes = dernieres[:nb_graphique][::-1]
    return {
        "nb_estimations": nb,
        "cout_total": sum((e.cout_total for e in dernieres), 0),
        "delai_moyen": (sum((e.duree_semaines for e in dernieres), 0) / nb) if nb else 0,
        # json_script (dans le template) transmet ces listes au JavaScript de Chart.js
        "graph_labels": [e.projet.nom for e in recentes],
        "graph_couts": [float(e.cout_total) for e in recentes],
        "graph_delais": [float(e.duree_semaines) for e in recentes],
    }


@login_required
def dashboard(request):
    if est_admin(request.user):
        return render(request, 'dashboard/admin.html', {
            **stats_estimations(),
            "nb_total": User.objects.count(),
            "nb_clients": User.objects.exclude(Q(role='ADMIN') | Q(is_superuser=True)).count(),
            "nb_admins": User.objects.filter(Q(role='ADMIN') | Q(is_superuser=True)).count(),
            "nb_abonnements_actifs": nb_abonnements_actifs(),
            "revenus_du_mois": revenus_du_mois(),
            "derniers": User.objects.order_by('-date_joined')[:5],
            **revenus_par_mois(),
            **repartition_par_plan(),
            "alertes": alertes_admin(),
        })
    modules = [m for m in MODULES_CLIENT if m["url"] and _url_existe(m["url"])]
    return render(request, 'dashboard/client.html', {
        "modules": modules,
        "abonnement": abonnement_en_cours(request.user),
        "nb_projets": _nb_projets(request.user),
    })


@login_required
def profil(request):
    return render(request, 'profil/details.html')


@login_required
def modifierProfil(request):
    user = request.user
    form = ProfilForm(request.POST or None, user=user, initial={
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "telephone": user.telephone,
    })

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        user.first_name = data['first_name']
        user.last_name = data['last_name']
        user.email = data['email']
        user.telephone = data['telephone']
        user.save()
        messages.success(request, "Votre profil a été mis à jour.")
        return redirect('utilisateur:profil')

    return render(request, 'profil/form.html', {"form": form})


@login_required
def changerMotDePasse(request):
    form = MotDePasseForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        request.user.set_password(form.cleaned_data['nouveau1'])
        request.user.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, "Votre mot de passe a été modifié.")
        return redirect('utilisateur:profil')

    return render(request, 'profil/password.html', {"form": form})


@admin_requis
def listUtilisateurs(request):
    utilisateurs = User.objects.all()
    colonnes = {"nom": "username", "email": "email", "role": "role", "statut": "is_active",
                "inscription": "date_joined", "connexion": "last_login"}
    if _projets_disponibles():
        utilisateurs = utilisateurs.annotate(nb_projets=Count('projets'))
        colonnes["projets"] = "nb_projets"

    # Filtres (tous combinables)
    recherche = request.GET.get('q', '').strip()
    role = lire_choix(request, 'role', User.ROLE_CHOICES)
    actif = request.GET.get('actif', '') if request.GET.get('actif') in ('1', '0') else ''
    abonne = request.GET.get('abonne', '') if request.GET.get('abonne') in ('1', '0') else ''
    du, au = lire_date(request, 'du'), lire_date(request, 'au')
    filtres = []   # texte lisible des filtres, affiché dans le PDF

    if recherche:
        # Chaque mot doit apparaître quelque part (ex. « ali ben » trouve Ali Ben Salah)
        for mot in recherche.split():
            utilisateurs = utilisateurs.filter(Q(username__icontains=mot) | Q(first_name__icontains=mot)
                                               | Q(last_name__icontains=mot) | Q(email__icontains=mot))
        filtres.append(f"Recherche « {recherche} »")
    if role:
        # un super-utilisateur compte comme administrateur (même règle que le badge)
        est_admin_q = Q(role='ADMIN') | Q(is_superuser=True)
        utilisateurs = utilisateurs.filter(est_admin_q) if role == 'ADMIN' else utilisateurs.exclude(est_admin_q)
        filtres.append(f"Rôle : {dict(User.ROLE_CHOICES)[role]}")
    if actif:
        utilisateurs = utilisateurs.filter(is_active=actif == '1')
        filtres.append("Comptes actifs" if actif == '1' else "Comptes désactivés")
    if abonne:
        mettre_a_jour_expirations()
        avec_abonnement = Q(abonnements__status='ACTIVE', abonnements__payment_status='PAID')
        if abonne == '1':
            utilisateurs = utilisateurs.filter(avec_abonnement).distinct()
            filtres.append("Avec abonnement actif")
        else:
            utilisateurs = utilisateurs.exclude(avec_abonnement)
            filtres.append("Sans abonnement actif")
    if du:
        utilisateurs = utilisateurs.filter(date_joined__date__gte=du)
        filtres.append(f"Inscrits depuis le {du:%d/%m/%Y}")
    if au:
        utilisateurs = utilisateurs.filter(date_joined__date__lte=au)
        filtres.append(f"Inscrits jusqu'au {au:%d/%m/%Y}")

    utilisateurs, tri = trier(request, utilisateurs, colonnes, '-inscription')

    if veut_pdf(request):
        lignes = [[u.username, u.get_full_name() or "—", u.email, u.libelle_role,
                   "Actif" if u.is_active else "Désactivé", f"{u.date_joined:%d/%m/%Y}",
                   f"{u.last_login:%d/%m/%Y}" if u.last_login else "Jamais"] for u in utilisateurs]
        return pdf_liste("Liste des utilisateurs",
                         ["Utilisateur", "Nom complet", "E-mail", "Rôle", "Statut", "Inscrit le", "Dernière connexion"],
                         lignes, "utilisateurs", filtres)

    return render(request, 'utilisateur/list.html', {
        "liste": paginer(request, utilisateurs),
        "roles": User.ROLE_CHOICES,
        "recherche": recherche, "role": role, "actif": actif, "abonne": abonne,
        "du": request.GET.get('du', '') if du else '', "au": request.GET.get('au', '') if au else '',
        "tri": tri,
        "options_tri": options_tri(
            ("inscription", "Date d'inscription", "plus anciens", "plus récents"),
            ("nom", "Nom d'utilisateur", "A → Z", "Z → A"),
            ("email", "E-mail", "A → Z", "Z → A"),
            ("connexion", "Dernière connexion", "plus ancienne", "plus récente"),
            ("role", "Rôle", "Administrateurs d'abord", "Clients d'abord"),
            ("statut", "Statut", "désactivés d'abord", "actifs d'abord"),
            *([("projets", "Projets", "moins de projets", "plus de projets")] if "projets" in colonnes else []),
        ),
        "avec_projets": "projets" in colonnes,
        "filtre": bool(filtres),
    })


@admin_requis
def ficheUtilisateurPDF(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    paiements = list(Paiement.objects.filter(subscription__user=utilisateur).select_related('subscription__plan'))
    return pdf_fiche_utilisateur(utilisateur, abonnement_en_cours(utilisateur), paiements, _nb_projets(utilisateur))


@admin_requis
def toggleActifUtilisateur(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if utilisateur == request.user:
            messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
        else:
            utilisateur.is_active = not utilisateur.is_active
            utilisateur.save()
            etat = "activé" if utilisateur.is_active else "désactivé"
            messages.success(request, f"Le compte {utilisateur.username} a été {etat}.")
    suivant = request.POST.get('next')
    if suivant and url_has_allowed_host_and_scheme(suivant, allowed_hosts={request.get_host()}):
        return redirect(suivant)
    return redirect('utilisateur:utilisateur_list')


@admin_requis
def detailUtilisateur(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    return render(request, 'utilisateur/details.html', {
        "utilisateur": utilisateur,
        "nb_projets": _nb_projets(utilisateur),
        "abonnement": abonnement_en_cours(utilisateur),
    })


@admin_requis
def createUtilisateur(request):
    form = UtilisateurCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        User.objects.create_user(
            username=data['username'],
            email=data['email'],
            password=data['password1'],
            first_name=data['first_name'],
            last_name=data['last_name'],
            telephone=data['telephone'],
            role=data['role'],
        )
        messages.success(request, "L'utilisateur a été ajouté.")
        return redirect('utilisateur:utilisateur_list')

    return render(request, 'utilisateur/form.html', {"form": form})


@admin_requis
def updateUtilisateur(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    form = UtilisateurUpdateForm(request.POST or None, user=utilisateur, initial={
        "username": utilisateur.username,
        "first_name": utilisateur.first_name,
        "last_name": utilisateur.last_name,
        "email": utilisateur.email,
        "telephone": utilisateur.telephone,
        "role": utilisateur.role,
        "is_active": utilisateur.is_active,
    })
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if utilisateur == request.user and (data['role'] != utilisateur.role or not data['is_active']):
            # sinon l'administrateur pourrait se bloquer lui-même
            form.add_error(None, "Vous ne pouvez pas changer votre propre rôle ni désactiver votre propre compte.")
            return render(request, 'utilisateur/form.html', {"form": form, "object": utilisateur})
        utilisateur.username = data['username']
        utilisateur.first_name = data['first_name']
        utilisateur.last_name = data['last_name']
        utilisateur.email = data['email']
        utilisateur.telephone = data['telephone']
        utilisateur.role = data['role']
        utilisateur.is_active = data['is_active']
        utilisateur.save()
        messages.success(request, "L'utilisateur a été modifié.")
        return redirect('utilisateur:utilisateur_list')

    return render(request, 'utilisateur/form.html', {"form": form, "object": utilisateur})


@admin_requis
def reinitialiserMotDePasse(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    form = ReinitialiserMotDePasseForm(utilisateur, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        if utilisateur == request.user:
            update_session_auth_hash(request, utilisateur)
        messages.success(request, f"Le mot de passe de {utilisateur.username} a été réinitialisé.")
        return redirect('utilisateur:utilisateur_detail', pk=utilisateur.pk)
    return render(request, 'utilisateur/password.html', {"form": form, "utilisateur": utilisateur})


@admin_requis
def deleteUtilisateur(request, pk):
    utilisateur = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if utilisateur == request.user:
            return render(request, 'utilisateur/delete.html', {"utilisateur": utilisateur,
                "nb_projets": _nb_projets(utilisateur),
                "erreur": "Vous ne pouvez pas supprimer votre propre compte."})
        utilisateur.delete()
        messages.success(request, "L'utilisateur a été supprimé.")
        return redirect('utilisateur:utilisateur_list')

    return render(request, 'utilisateur/delete.html', {"utilisateur": utilisateur,
                                                       "nb_projets": _nb_projets(utilisateur)})