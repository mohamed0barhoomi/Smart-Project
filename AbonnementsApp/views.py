from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from django.db.models import Count, Q, Sum
from django.http import Http404

from UtilisateursApp.listes import lire_choix, lire_date, lire_decimal, options_tri, trier, veut_pdf
from UtilisateursApp.pdf import numero_facture, pdf_facture, pdf_liste
from UtilisateursApp.views import admin_requis, est_admin, paginer

from .forms import AbonnementStatutForm, PaiementForm, PlanForm
from .models import (Paiement, SubscriptionPlan, UserSubscription, abonnement_en_cours,
                     changement_en_attente, mettre_a_jour_expirations)

CARTE_REFUSEE = "4000000000000002"


@admin_requis
def listPlans(request):
    plans = SubscriptionPlan.objects.annotate(
        nb_abonnes=Count('abonnements', filter=Q(abonnements__status='ACTIVE', abonnements__payment_status='PAID')))
    recherche = request.GET.get('q', '').strip()
    proposes = request.GET.get('actif', '') if request.GET.get('actif') in ('1', '0') else ''
    prix_min, prix_max = lire_decimal(request, 'prix_min'), lire_decimal(request, 'prix_max')
    filtres = []
    if recherche:
        plans = plans.filter(Q(name__icontains=recherche) | Q(description__icontains=recherche))
        filtres.append(f"Recherche « {recherche} »")
    if proposes:
        plans = plans.filter(is_active=proposes == '1')
        filtres.append("Proposés aux clients" if proposes == '1' else "Désactivés")
    if prix_min is not None:
        plans = plans.filter(price__gte=prix_min)
        filtres.append(f"Prix minimum : {prix_min} DT")
    if prix_max is not None:
        plans = plans.filter(price__lte=prix_max)
        filtres.append(f"Prix maximum : {prix_max} DT")
    plans, tri = trier(request, plans, {"nom": "name", "prix": "price", "duree": "duration_days",
                                        "abonnes": "nb_abonnes", "statut": "is_active"}, 'prix')

    if veut_pdf(request):
        lignes = [[p.name, f"{p.price} DT", f"{p.duration_days} jours", f"{p.price / p.duration_days:.2f} DT",
                   str(p.nb_abonnes), "Proposé" if p.is_active else "Désactivé"] for p in plans]
        return pdf_liste("Plans d'abonnement", ["Plan", "Prix", "Durée", "Prix / jour", "Abonnés actifs", "Statut"],
                         lignes, "plans", filtres, colonnes_droite=(1, 3, 4))

    return render(request, 'abonnement/plan_list.html', {
        "liste": paginer(request, plans), "tri": tri, "recherche": recherche, "actif": proposes,
        "options_tri": options_tri(
            ("prix", "Prix", "croissant", "décroissant"),
            ("nom", "Nom", "A → Z", "Z → A"),
            ("duree", "Durée", "plus courte", "plus longue"),
            ("abonnes", "Abonnés", "moins d'abonnés", "plus d'abonnés"),
            ("statut", "Statut", "désactivés d'abord", "proposés d'abord"),
        ),
        "prix_min": request.GET.get('prix_min', '') if prix_min is not None else '',
        "prix_max": request.GET.get('prix_max', '') if prix_max is not None else '',
        "filtre": bool(filtres),
    })


@admin_requis
def detailPlan(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    return render(request, 'abonnement/plan_details.html', {
        "plan": plan,
        "nb_abonnements": plan.abonnements.count(),
    })


@admin_requis
def createPlan(request):
    form = PlanForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        SubscriptionPlan.objects.create(**form.cleaned_data)
        messages.success(request, "Le plan a été ajouté.")
        return redirect('abonnement:plan_list')
    return render(request, 'abonnement/plan_form.html', {"form": form})


@admin_requis
def updatePlan(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    form = PlanForm(request.POST or None, plan=plan, initial={
        "name": plan.name,
        "price": plan.price,
        "duration_days": plan.duration_days,
        "description": plan.description,
        "is_active": plan.is_active,
    })
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        plan.name = data['name']
        plan.price = data['price']
        plan.duration_days = data['duration_days']
        plan.description = data['description']
        plan.is_active = data['is_active']
        plan.save()
        messages.success(request, "Le plan a été modifié.")
        return redirect('abonnement:plan_list')
    return render(request, 'abonnement/plan_form.html', {"form": form, "object": plan})


@admin_requis
def deletePlan(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    if request.method == "POST":
        try:
            plan.delete()
        except ProtectedError:
            return render(request, 'abonnement/plan_delete.html', {"plan": plan,
                "erreur": "Ce plan est utilisé par des abonnements : désactivez-le plutôt que de le supprimer."})
        messages.success(request, "Le plan a été supprimé.")
        return redirect('abonnement:plan_list')
    return render(request, 'abonnement/plan_delete.html', {"plan": plan})


@login_required
def listOffres(request):
    return render(request, 'abonnement/offres.html', {
        "liste": SubscriptionPlan.objects.filter(is_active=True),
        "en_cours": abonnement_en_cours(request.user),
        "en_attente": changement_en_attente(request.user),
    })


@login_required
def passerPro(request):
    """Bouton « Passer à Pro » (menu, tiroir, page des plans) : ouvre la souscription au plan Pro à 60 DT / mois."""
    from .essai import plan_pro_ou_creer
    plan = plan_pro_ou_creer()
    if not plan.is_active:
        messages.info(request, "L'offre Pro n'est pas disponible pour le moment.")
        return redirect('abonnement:offres')
    return redirect('abonnement:souscrire', pk=plan.pk)


@login_required
def souscrire(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk, is_active=True)
    en_cours = abonnement_en_cours(request.user)
    if en_cours and en_cours.payment_status == 'PAID' and en_cours.plan == plan:
        messages.info(request, "C'est déjà votre plan actuel.")
        return redirect('abonnement:mon_abonnement')

    if request.method == "POST":
        UserSubscription.objects.filter(user=request.user, status='ACTIVE', payment_status='PENDING').delete()
        abonnement = UserSubscription.objects.create(user=request.user, plan=plan)
        return redirect('abonnement:paiement', pk=abonnement.pk)
    return render(request, 'abonnement/souscrire.html', {"plan": plan, "en_cours": en_cours})


@login_required
def paiement(request, pk):
    abonnement = get_object_or_404(UserSubscription, pk=pk, user=request.user,
                                   status='ACTIVE', payment_status='PENDING')
    form = PaiementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data['numero'] == CARTE_REFUSEE:
            Paiement.objects.create(subscription=abonnement, amount=abonnement.plan.price,
                                    method='CARTE', status='FAILED')
            form.add_error(None, "Paiement refusé par la banque. Essayez une autre carte.")
        else:
            Paiement.objects.create(subscription=abonnement, amount=abonnement.plan.price,
                                    method='CARTE', status='PAID')
            changement = UserSubscription.objects.filter(user=request.user, status='ACTIVE',
                                                         payment_status='PAID').update(status='CANCELLED')
            abonnement.payment_status = 'PAID'
            abonnement.start_date = date.today()
            abonnement.end_date = abonnement.start_date + timedelta(days=abonnement.plan.duration_days)
            abonnement.save()
            if changement:
                messages.success(request, f"Paiement accepté. Vous êtes passé au plan {abonnement.plan.name}.")
            else:
                messages.success(request, "Paiement accepté. Votre abonnement est actif.")
            return redirect('abonnement:mon_abonnement')
    return render(request, 'abonnement/paiement.html', {"form": form, "abonnement": abonnement})


@login_required
def monAbonnement(request):
    abonnement = abonnement_en_cours(request.user)
    jours_restants = None
    if abonnement and abonnement.end_date:
        jours_restants = (abonnement.end_date - date.today()).days
    historique = UserSubscription.objects.filter(user=request.user).select_related('plan')
    if abonnement:
        historique = historique.exclude(pk=abonnement.pk)
    return render(request, 'abonnement/mon_abonnement.html', {
        "abonnement": abonnement,
        "en_attente": changement_en_attente(request.user),
        "jours_restants": jours_restants,
        "historique": historique,
        **historique_paiements(request),
    })


def historique_paiements(request):
    """Historique des paiements du client, avec recherche, filtres et tri."""
    filtres = []
    tous = Paiement.objects.filter(subscription__user=request.user).select_related('subscription__plan')
    paiements, valeurs = filtrer_paiements(request, tous, filtres)
    paiements, tri = trier(request, paiements, COLONNES_PAIEMENTS, '-date')
    return {
        "paiements": paiements, "a_des_paiements": tous.exists(), "tri": tri, **valeurs,
        "statuts": Paiement.STATUS_CHOICES, "filtre": bool(filtres),
        "total_depense": total_paye(tous),
    }


@login_required
def annulerAbonnement(request):
    abonnement = abonnement_en_cours(request.user)
    if abonnement is None:
        return redirect('abonnement:mon_abonnement')
    if request.method == "POST":
        abonnement.status = 'CANCELLED'
        abonnement.save()
        messages.success(request, "Votre abonnement a été annulé.")
        return redirect('abonnement:mon_abonnement')
    return render(request, 'abonnement/annuler.html', {"abonnement": abonnement})


@admin_requis
def listAbonnements(request):
    mettre_a_jour_expirations()
    abonnements = UserSubscription.objects.select_related('user', 'plan')
    recherche = request.GET.get('q', '').strip()
    statut = lire_choix(request, 'statut', UserSubscription.STATUS_CHOICES)
    paiement_statut = lire_choix(request, 'paiement', UserSubscription.PAYMENT_CHOICES)
    plan = request.GET.get('plan', '')
    plan = plan if plan.isdigit() and SubscriptionPlan.objects.filter(pk=plan).exists() else ''
    debut_du, fin_au = lire_date(request, 'debut_du'), lire_date(request, 'fin_au')
    filtres = []
    if recherche:
        for mot in recherche.split():
            abonnements = abonnements.filter(Q(user__username__icontains=mot) | Q(user__email__icontains=mot)
                                             | Q(user__first_name__icontains=mot) | Q(user__last_name__icontains=mot)
                                             | Q(plan__name__icontains=mot))
        filtres.append(f"Recherche « {recherche} »")
    if statut:
        abonnements = abonnements.filter(status=statut)
        filtres.append(f"Statut : {dict(UserSubscription.STATUS_CHOICES)[statut]}")
    if paiement_statut:
        abonnements = abonnements.filter(payment_status=paiement_statut)
        filtres.append(f"Paiement : {dict(UserSubscription.PAYMENT_CHOICES)[paiement_statut]}")
    if plan:
        abonnements = abonnements.filter(plan_id=plan)
        filtres.append(f"Plan : {SubscriptionPlan.objects.get(pk=plan).name}")
    if debut_du:
        abonnements = abonnements.filter(start_date__gte=debut_du)
        filtres.append(f"Début à partir du {debut_du:%d/%m/%Y}")
    if fin_au:
        abonnements = abonnements.filter(end_date__lte=fin_au)
        filtres.append(f"Fin avant le {fin_au:%d/%m/%Y}")
    abonnements, tri = trier(request, abonnements, {
        "client": "user__username", "plan": "plan__name", "prix": "plan__price", "debut": "start_date",
        "fin": "end_date", "statut": "status", "paiement": "payment_status", "creation": "created_at"}, '-creation')

    if veut_pdf(request):
        lignes = [[a.user.username, a.user.email, a.plan.name, f"{a.plan.price} DT", f"{a.start_date:%d/%m/%Y}",
                   f"{a.end_date:%d/%m/%Y}" if a.end_date else "—", a.get_status_display(),
                   a.get_payment_status_display()] for a in abonnements]
        return pdf_liste("Abonnements des clients",
                         ["Client", "E-mail", "Plan", "Prix", "Début", "Fin", "Statut", "Paiement"],
                         lignes, "abonnements", filtres, colonnes_droite=(3,))

    return render(request, 'abonnement/abonnement_list.html', {
        "liste": paginer(request, abonnements), "tri": tri,
        "options_tri": options_tri(
            ("creation", "Date de création", "plus anciens", "plus récents"),
            ("client", "Client", "A → Z", "Z → A"),
            ("plan", "Plan", "A → Z", "Z → A"),
            ("prix", "Prix", "croissant", "décroissant"),
            ("debut", "Date de début", "plus ancienne", "plus récente"),
            ("fin", "Date de fin", "plus proche", "plus lointaine"),
            ("statut", "Statut", "actifs d'abord", "expirés d'abord"),
            ("paiement", "Paiement", "payés d'abord", "en attente d'abord"),
        ),
        "statuts": UserSubscription.STATUS_CHOICES, "paiements_choix": UserSubscription.PAYMENT_CHOICES,
        "plans": SubscriptionPlan.objects.order_by('name'),
        "recherche": recherche, "statut": statut, "paiement": paiement_statut, "plan": plan,
        "debut_du": request.GET.get('debut_du', '') if debut_du else '',
        "fin_au": request.GET.get('fin_au', '') if fin_au else '',
        "filtre": bool(filtres),
    })


@admin_requis
def detailAbonnement(request, pk):
    abonnement = get_object_or_404(UserSubscription.objects.select_related('user', 'plan'), pk=pk)
    return render(request, 'abonnement/abonnement_details.html', {
        "abonnement": abonnement,
        "paiements": abonnement.paiements.all(),
    })


@admin_requis
def updateAbonnement(request, pk):
    abonnement = get_object_or_404(UserSubscription.objects.select_related('user', 'plan'), pk=pk)
    form = AbonnementStatutForm(request.POST or None, initial={"status": abonnement.status})
    if request.method == "POST" and form.is_valid():
        abonnement.status = form.cleaned_data['status']
        abonnement.save()
        messages.success(request, "Le statut de l'abonnement a été modifié.")
        return redirect('abonnement:abonnement_detail', pk=abonnement.pk)
    return render(request, 'abonnement/abonnement_form.html', {"form": form, "abonnement": abonnement})


@admin_requis
def deleteAbonnement(request, pk):
    abonnement = get_object_or_404(UserSubscription.objects.select_related('user', 'plan'), pk=pk)
    if request.method == "POST":
        abonnement.delete()
        messages.success(request, "L'abonnement a été supprimé.")
        return redirect('abonnement:abonnement_list')
    return render(request, 'abonnement/abonnement_delete.html', {"abonnement": abonnement})


def filtrer_paiements(request, paiements, filtres):
    """Filtres communs à la liste admin et à l'historique du client."""
    recherche = request.GET.get('q', '').strip()
    statut = lire_choix(request, 'statut', Paiement.STATUS_CHOICES)
    methode = lire_choix(request, 'methode', Paiement.METHOD_CHOICES)
    du, au = lire_date(request, 'du'), lire_date(request, 'au')
    montant_min, montant_max = lire_decimal(request, 'montant_min'), lire_decimal(request, 'montant_max')
    if recherche:
        for mot in recherche.split():
            paiements = paiements.filter(Q(subscription__user__username__icontains=mot)
                                         | Q(subscription__user__email__icontains=mot)
                                         | Q(subscription__plan__name__icontains=mot))
        filtres.append(f"Recherche « {recherche} »")
    if statut:
        paiements = paiements.filter(status=statut)
        filtres.append(f"Statut : {dict(Paiement.STATUS_CHOICES)[statut]}")
    if methode:
        paiements = paiements.filter(method=methode)
        filtres.append(f"Méthode : {dict(Paiement.METHOD_CHOICES)[methode]}")
    if du:
        paiements = paiements.filter(date__date__gte=du)
        filtres.append(f"Depuis le {du:%d/%m/%Y}")
    if au:
        paiements = paiements.filter(date__date__lte=au)
        filtres.append(f"Jusqu'au {au:%d/%m/%Y}")
    if montant_min is not None:
        paiements = paiements.filter(amount__gte=montant_min)
        filtres.append(f"Montant minimum : {montant_min} DT")
    if montant_max is not None:
        paiements = paiements.filter(amount__lte=montant_max)
        filtres.append(f"Montant maximum : {montant_max} DT")
    valeurs = {"recherche": recherche, "statut": statut, "methode": methode,
               "du": request.GET.get('du', '') if du else '', "au": request.GET.get('au', '') if au else '',
               "montant_min": request.GET.get('montant_min', '') if montant_min is not None else '',
               "montant_max": request.GET.get('montant_max', '') if montant_max is not None else ''}
    return paiements, valeurs


def total_paye(paiements):
    """Somme des paiements au statut « Payé », arrondie au centime."""
    total = paiements.filter(status='PAID').aggregate(t=Sum('amount'))['t'] or Decimal('0')
    return Decimal(total).quantize(Decimal('0.01'))


COLONNES_PAIEMENTS = {"date": "date", "montant": "amount", "client": "subscription__user__username",
                      "plan": "subscription__plan__name", "methode": "method", "statut": "status"}


@admin_requis
def listPaiements(request):
    filtres = []
    paiements, valeurs = filtrer_paiements(
        request, Paiement.objects.select_related('subscription__user', 'subscription__plan'), filtres)
    paiements, tri = trier(request, paiements, COLONNES_PAIEMENTS, '-date')
    total_encaisse = total_paye(paiements)

    if veut_pdf(request):
        lignes = [[f"{p.date:%d/%m/%Y %H:%M}", p.subscription.user.username, p.subscription.user.email,
                   p.subscription.plan.name, p.get_method_display(), p.get_status_display(), f"{p.amount} DT"]
                  for p in paiements]
        return pdf_liste("Paiements", ["Date", "Client", "E-mail", "Plan", "Méthode", "Statut", "Montant"],
                         lignes, "paiements", filtres, resume=f"Total encaissé (statut Payé) : {total_encaisse} DT",
                         colonnes_droite=(6,))

    return render(request, 'abonnement/paiement_list.html', {
        "liste": paginer(request, paiements), "tri": tri, **valeurs,
        "options_tri": options_tri(
            ("date", "Date", "plus anciens", "plus récents"),
            ("montant", "Montant", "croissant", "décroissant"),
            ("client", "Client", "A → Z", "Z → A"),
            ("plan", "Plan", "A → Z", "Z → A"),
            ("methode", "Méthode", "carte d'abord", "virement d'abord"),
            ("statut", "Statut", "échoués d'abord", "remboursés d'abord"),
        ),
        "statuts": Paiement.STATUS_CHOICES, "methodes": Paiement.METHOD_CHOICES,
        "total_encaisse": total_encaisse, "filtre": bool(filtres),
    })


@login_required
def facturePaiement(request, pk):
    """Facture PDF d'un paiement payé ou remboursé : visible par son client et par l'admin."""
    paiement = get_object_or_404(Paiement.objects.select_related('subscription__user', 'subscription__plan'),
                                 pk=pk, status__in=['PAID', 'REFUNDED'])
    if paiement.subscription.user != request.user and not est_admin(request.user):
        raise Http404
    return pdf_facture(paiement)


@admin_requis
@require_POST
def rembourserPaiement(request, pk):
    """Rembourse un paiement reçu : le paiement passe à « Remboursé » et l'abonnement payé est annulé."""
    paiement = get_object_or_404(Paiement, pk=pk, status='PAID')
    paiement.status = 'REFUNDED'
    paiement.save()
    abonnement = paiement.subscription
    if abonnement.status == 'ACTIVE':
        abonnement.status = 'CANCELLED'
        abonnement.save()
    messages.success(request, f"Le paiement de {paiement.amount} DT a été remboursé à "
                              f"{abonnement.user.username}. Son abonnement est annulé.")
    return redirect('abonnement:paiement_list')
