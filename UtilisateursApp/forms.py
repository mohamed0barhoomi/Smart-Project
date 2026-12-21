from django import forms
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from .models import User, validate_gmail
from .validators import validate_telephone


NOUVEAU_MOT_DE_PASSE = {"autocomplete": "new-password"}
SANS_AUTOCOMPLETION = {"autocomplete": "off"}

ROLES_TOUS = [
    ('USER', 'Client'),
    ('ADMIN', 'Administrateur'),
]


class ConnexionForm(forms.Form):
    username = forms.CharField(label="E-mail ou nom d'utilisateur", max_length=254,
                               widget=forms.TextInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(label="Mot de passe",
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


MESSAGES_OBLIGATOIRE = {"required": "Ce champ est obligatoire."}


class InscriptionForm(forms.Form):
    """Inscription publique. Le compte n'est créé qu'après la saisie du code reçu par e-mail (OTP)."""
    first_name = forms.CharField(label="Prénom", max_length=150, error_messages=MESSAGES_OBLIGATOIRE,
                                 widget=forms.TextInput(attrs={"autocomplete": "given-name", "placeholder": "Votre prénom"}))
    last_name = forms.CharField(label="Nom", max_length=150, error_messages=MESSAGES_OBLIGATOIRE,
                                widget=forms.TextInput(attrs={"autocomplete": "family-name", "placeholder": "Votre nom"}))
    email = forms.EmailField(label="Adresse Gmail", validators=[validate_gmail],
                             error_messages={**MESSAGES_OBLIGATOIRE,
                                             "invalid": "Adresse e-mail invalide (exemple : nom@gmail.com)."},
                             widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "nom@gmail.com"}))
    telephone = forms.CharField(label="Téléphone", max_length=20, required=False,
                                widget=forms.TextInput(attrs={"autocomplete": "tel", "placeholder": "Facultatif",
                                                              "inputmode": "tel"}))
    password1 = forms.CharField(label="Mot de passe", error_messages=MESSAGES_OBLIGATOIRE, strip=False,
                                widget=forms.PasswordInput(render_value=True,   # pas besoin de retaper après une erreur
                                                           attrs={**NOUVEAU_MOT_DE_PASSE, "placeholder": "8 caractères min."}))
    password2 = forms.CharField(label="Confirmation", error_messages=MESSAGES_OBLIGATOIRE, strip=False,
                                widget=forms.PasswordInput(render_value=True,
                                                           attrs={**NOUVEAU_MOT_DE_PASSE, "placeholder": "Retapez le mot de passe"}))

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée. Connectez-vous ou utilisez une autre adresse.")
        return email

    def clean_telephone(self):
        telephone = self.cleaned_data['telephone'].strip()
        if telephone:
            validate_telephone(telephone)
            telephone = "".join(c for c in telephone if c.isdigit() or c == "+")
        return telephone

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1:
            # On vérifie les règles avec un utilisateur « fictif » : le mot de passe ne doit pas ressembler au nom/e-mail
            fictif = User(first_name=cleaned_data.get('first_name', ''), last_name=cleaned_data.get('last_name', ''),
                          email=cleaned_data.get('email', ''))
            try:
                validate_password(password1, fictif)
            except forms.ValidationError as e:
                self.add_error('password1', e)
        if password1 and password2 and password1 != password2:
            self.add_error('password2', "Les deux mots de passe ne sont pas identiques.")
        return cleaned_data


class CodeOTPForm(forms.Form):
    code = forms.CharField(label="Code de confirmation", min_length=6, max_length=6,
                           error_messages={"required": "Saisissez le code à 6 chiffres reçu par e-mail.",
                                           "min_length": "Le code contient 6 chiffres.",
                                           "max_length": "Le code contient 6 chiffres."},
                           widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric",
                                                         "pattern": "[0-9]{6}", "placeholder": "123456",
                                                         "autofocus": True}))

    def clean_code(self):
        code = self.cleaned_data['code'].strip()
        if not code.isdigit():
            raise forms.ValidationError("Le code ne contient que des chiffres.")
        return code


class CompteForm(forms.Form):
    """Création d'un compte par l'administrateur (avec nom d'utilisateur, sans code OTP)."""
    username = forms.CharField(label="Nom d'utilisateur", max_length=150)
    email = forms.EmailField(label="Adresse e-mail", validators=[validate_gmail])
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    telephone = forms.CharField(label="Téléphone", max_length=20, required=False, validators=[validate_telephone])
    password1 = forms.CharField(label="Mot de passe", widget=forms.PasswordInput(attrs=NOUVEAU_MOT_DE_PASSE))
    password2 = forms.CharField(label="Confirmation du mot de passe", widget=forms.PasswordInput(attrs=NOUVEAU_MOT_DE_PASSE))

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Ce nom d'utilisateur est déjà utilisé.")
        return username

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', "Les deux mots de passe ne sont pas identiques.")
        elif password1:
            try:
                validate_password(password1)
            except forms.ValidationError as e:
                self.add_error('password1', e)

        return cleaned_data


class ProfilForm(forms.Form):
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="Adresse e-mail", validators=[validate_gmail])
    telephone = forms.CharField(label="Téléphone", max_length=20, required=False, validators=[validate_telephone])

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email=email).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email


class MotDePasseForm(forms.Form):
    ancien = forms.CharField(label="Mot de passe actuel",
                             widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
    nouveau1 = forms.CharField(label="Nouveau mot de passe", widget=forms.PasswordInput(attrs=NOUVEAU_MOT_DE_PASSE))
    nouveau2 = forms.CharField(label="Confirmation du nouveau mot de passe",
                               widget=forms.PasswordInput(attrs=NOUVEAU_MOT_DE_PASSE))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_ancien(self):
        ancien = self.cleaned_data['ancien']
        if not self.user.check_password(ancien):
            raise forms.ValidationError("Le mot de passe actuel est incorrect.")
        return ancien

    def clean(self):
        cleaned_data = super().clean()
        nouveau1 = cleaned_data.get('nouveau1')
        nouveau2 = cleaned_data.get('nouveau2')
        if nouveau1 and nouveau2 and nouveau1 != nouveau2:
            self.add_error('nouveau2', "Les deux mots de passe ne sont pas identiques.")
        elif nouveau1:
            try:
                validate_password(nouveau1, self.user)
            except forms.ValidationError as e:
                self.add_error('nouveau1', e)
        return cleaned_data


class UtilisateurCreateForm(CompteForm):
    role = forms.ChoiceField(label="Rôle", choices=ROLES_TOUS)
    field_order = ['username', 'email', 'first_name', 'last_name', 'telephone', 'role', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(SANS_AUTOCOMPLETION)
        self.fields["email"].widget.attrs.update(SANS_AUTOCOMPLETION)


class UtilisateurUpdateForm(ProfilForm):
    username = forms.CharField(label="Nom d'utilisateur", max_length=150,
                               widget=forms.TextInput(attrs=SANS_AUTOCOMPLETION))
    role = forms.ChoiceField(label="Rôle", choices=ROLES_TOUS)
    is_active = forms.BooleanField(label="Compte actif", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update(SANS_AUTOCOMPLETION)

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("Ce nom d'utilisateur est déjà utilisé.")
        return username


class ReinitialiserMotDePasseForm(SetPasswordForm):
    error_messages = {"password_mismatch": "Les deux mots de passe ne sont pas identiques."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Nouveau mot de passe"
        self.fields["new_password2"].label = "Confirmation du nouveau mot de passe"
        self.fields["new_password1"].help_text = ""
        for champ in self.fields.values():
            champ.widget.attrs.update(NOUVEAU_MOT_DE_PASSE)
