"""
Règles de validation de l'inscription : téléphone et sécurité du mot de passe.
(L'adresse e-mail doit finir par @gmail.com ; le code OTP envoyé prouve qu'elle existe vraiment.)
"""
import re

from django.core.exceptions import ValidationError

TELEPHONE_REGEX = re.compile(r"^\+?[0-9]{8,15}$")


def validate_telephone(valeur):
    """8 à 15 chiffres, avec un « + » facultatif au début (ex. 22123456 ou +21622123456)."""
    nettoye = re.sub(r"[\s.\-()]", "", valeur)
    if not TELEPHONE_REGEX.match(nettoye):
        raise ValidationError("Numéro invalide : 8 à 15 chiffres, avec éventuellement « + » au début (ex. +216 22 123 456).",
                              code="telephone_invalide")


class ComplexiteMotDePasseValidator:
    """Au moins une majuscule, une minuscule, un chiffre et un caractère spécial."""

    REGLES = [
        (r"[A-Z]", "une lettre majuscule"),
        (r"[a-z]", "une lettre minuscule"),
        (r"[0-9]", "un chiffre"),
        (r"[^A-Za-z0-9]", "un caractère spécial (ex. ! @ # ?)"),
    ]

    def validate(self, password, user=None):
        manquants = [texte for regex, texte in self.REGLES if not re.search(regex, password)]
        if manquants:
            raise ValidationError("Le mot de passe doit contenir au moins " + ", ".join(manquants) + ".",
                                  code="mot_de_passe_trop_simple")

    def get_help_text(self):
        return "Votre mot de passe doit contenir une majuscule, une minuscule, un chiffre et un caractère spécial."
