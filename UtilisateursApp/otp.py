"""
Code OTP de l'inscription.

Pendant l'inscription, le compte n'existe PAS encore : les informations du formulaire (avec le mot
de passe déjà haché) sont gardées dans la session avec le code. Le compte est créé et activé seulement
quand l'utilisateur saisit le bon code, avant son expiration et en moins de OTP_ESSAIS_MAX essais.
"""
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.utils import timezone

CLE_SESSION = "inscription_en_attente"


def generer_code():
    return f"{secrets.randbelow(1_000_000):06d}"   # 6 chiffres, aléatoire sûr


def envoyer_code(email, prenom, code):
    minutes = settings.OTP_DUREE_MINUTES
    send_mail(
        subject=f"{code} est votre code de confirmation SmartProjects",
        message=(f"Bonjour {prenom},\n\n"
                 f"Votre code de confirmation est : {code}\n\n"
                 f"Il est valable {minutes} minutes. Si vous n'avez pas demandé à créer un compte, ignorez cet e-mail.\n\n"
                 "L'équipe SmartProjects"),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )


def demarrer(request, donnees):
    """Garde l'inscription en attente dans la session et envoie un premier code."""
    request.session[CLE_SESSION] = {
        "first_name": donnees["first_name"],
        "last_name": donnees["last_name"],
        "email": donnees["email"],
        "telephone": donnees["telephone"],
        "password": make_password(donnees["password1"]),   # jamais le mot de passe en clair dans la session
    }
    renvoyer(request)


def renvoyer(request):
    attente = request.session[CLE_SESSION]
    code = generer_code()
    envoyer_code(attente["email"], attente["first_name"], code)
    attente.update({
        "code": make_password(code),                         # le code est aussi haché
        "expire": timezone.now().timestamp() + settings.OTP_DUREE_MINUTES * 60,
        "envoye": timezone.now().timestamp(),
        "essais": 0,
    })
    request.session.modified = True


def en_attente(request):
    return request.session.get(CLE_SESSION)


def secondes_avant_renvoi(request):
    attente = en_attente(request)
    if not attente:
        return 0
    return max(0, int(attente["envoye"] + settings.OTP_DELAI_RENVOI - timezone.now().timestamp()))


def verifier(request, code):
    """Renvoie (True, None) si le code est bon, sinon (False, message d'erreur clair)."""
    attente = en_attente(request)
    if timezone.now().timestamp() > attente["expire"]:
        return False, "Ce code a expiré. Cliquez sur « Renvoyer le code » pour en recevoir un nouveau."
    if attente["essais"] >= settings.OTP_ESSAIS_MAX:
        return False, "Trop d'essais incorrects. Cliquez sur « Renvoyer le code » pour en recevoir un nouveau."
    if not check_password(code, attente["code"]):
        attente["essais"] += 1
        request.session.modified = True
        restants = settings.OTP_ESSAIS_MAX - attente["essais"]
        if restants <= 0:
            return False, "Code incorrect. Trop d'essais : demandez un nouveau code."
        return False, f"Code incorrect. Il vous reste {restants} essai{'s' if restants > 1 else ''}."
    return True, None


def terminer(request):
    return request.session.pop(CLE_SESSION, None)
