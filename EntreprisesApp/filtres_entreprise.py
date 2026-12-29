"""Recherche dans l'annuaire et filtres des recommandations. Tous les critères sont facultatifs et se combinent (ET)."""
from django import forms
from django.db.models import Q

from .correspondance import normaliser_nom
from .models import CapaciteEntreprise, Entreprise
from .pays import nom_pays


def _valeurs(champ):
    """Valeurs présentes en base pour un champ : on ne propose que des filtres qui donnent un résultat."""
    return list(Entreprise.objects.exclude(**{champ: ""}).order_by(champ).values_list(champ, flat=True).distinct())


class EntrepriseRechercheForm(forms.Form):
    q = forms.CharField(label="Nom", required=False, max_length=150,
                        widget=forms.TextInput(attrs={"placeholder": "Nom de l'organisation"}))
    capacite = forms.CharField(label="Service ou technologie", required=False, max_length=150,
                               widget=forms.TextInput(attrs={"placeholder": "Ex. : Python, cloud…"}))
    type_organisation = forms.ChoiceField(label="Type d'organisation", required=False)
    pays = forms.ChoiceField(label="Pays", required=False)
    secteur = forms.ChoiceField(label="Secteur", required=False)
    statut_verification = forms.ChoiceField(label="Vérification", required=False,
                                            choices=[("", "Tous les niveaux"), *Entreprise.STATUTS_VERIFICATION])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["type_organisation"].choices = [("", "Tous les types")] + Entreprise.TYPES_ORGANISATION
        self.fields["pays"].choices = [("", "Tous les pays")] + sorted(
            ((code, nom_pays(code)) for code in _valeurs("pays")), key=lambda c: c[1])
        self.fields["secteur"].choices = [("", "Tous les secteurs")] + [(s, s) for s in _valeurs("secteur")]

    def criteres(self):
        """Critères valides et non vides (un critère invalide est ignoré)."""
        self.is_valid()
        return {cle: v for cle, v in getattr(self, "cleaned_data", {}).items() if v}

    def filtrer(self, entreprises):
        criteres = self.criteres()
        for champ in ("type_organisation", "pays", "secteur", "statut_verification"):
            if champ in criteres:
                entreprises = entreprises.filter(**{champ: criteres[champ]})
        if "q" in criteres:
            entreprises = entreprises.filter(nom_normalise__contains=normaliser_nom(criteres["q"]))
        if "capacite" in criteres:
            # Terme identique (synonymes compris) ou premier mot : « java » ne trouve pas « javascript »
            cle = CapaciteEntreprise.cle(criteres["capacite"])
            trouvees = CapaciteEntreprise.objects.filter(
                Q(libelle_normalise=cle) | Q(libelle_normalise__startswith=f"{cle} "))
            entreprises = entreprises.filter(pk__in=trouvees.values("entreprise"))
        return entreprises


class RecommandationFiltreForm(forms.Form):
    """Filtre et trie des recommandations déjà calculées : ne change ni leur force ni leurs preuves."""
    pays = forms.ChoiceField(label="Pays", required=False)
    secteur = forms.ChoiceField(label="Secteur", required=False)
    force = forms.ChoiceField(label="Correspondance", required=False, choices=[("", "Tous les niveaux"), ("moyenne", "Fortes et moyennes"), ("forte", "Fortes seulement")])
    identite = forms.ChoiceField(label="Identité", required=False, choices=[("", "Toutes les identités"), (Entreprise.VERIFIEE, "Identité vérifiée")])
    tri = forms.ChoiceField(label="Trier par", required=False, choices=[("", "Trier : pertinence"), ("recent", "Informations les plus récentes"), ("nom", "Nom (A-Z)"), ("-nom", "Nom (Z-A)"),
                                                                               ("pays", "Pays, puis pertinence")])

    def __init__(self, data, entreprises):
        """`entreprises` : celles des résultats, pour ne proposer que des filtres utiles."""
        super().__init__(data)
        self.fields["pays"].choices = [("", "Tous les pays"), *sorted({(e.pays, nom_pays(e.pays)) for e in entreprises if e.pays}, key=lambda c: c[1])]
        self.fields["secteur"].choices = [("", "Tous les secteurs"), *((s, s) for s in sorted({e.secteur for e in entreprises if e.secteur}, key=normaliser_nom))]
        self.is_valid()                                      # un critère invalide est ignoré
        self.criteres = {cle: v for cle, v in self.cleaned_data.items() if v}

    @property
    def actif(self):
        return bool(set(self.criteres) - {"tri"})

    def garde(self, entreprise):
        c = self.criteres
        return (c.get("pays", entreprise.pays) == entreprise.pays and c.get("secteur", entreprise.secteur) == entreprise.secteur
                and c.get("identite", entreprise.statut_verification) == entreprise.statut_verification)

    def appliquer(self, liste):
        c = self.criteres
        forces = {"forte": {"forte"}, "moyenne": {"forte", "moyenne"}}.get(c.get("force"))
        gardees = [x for x in liste if self.garde(x.entreprise) and (not forces or x.force in forces)]
        nom, tri = lambda x: normaliser_nom(x.entreprise.nom), c.get("tri", "")
        lue = lambda x: max((s.date_collecte.timestamp() for s in x.entreprise.sources.all()), default=0)
        cle = {"nom": nom, "-nom": nom, "recent": lue, "pays": lambda x: nom_pays(x.entreprise.pays)}.get(tri)
        # Le tri est stable : à pays ou date égale, la pertinence reste
        return sorted(gardees, key=cle, reverse=tri in ("-nom", "recent")) if cle else gardees
