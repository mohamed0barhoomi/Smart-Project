"""
Montre les organisations recommandées pour un projet, avec leurs preuves. N'enregistre aucune recommandation.

    python manage.py recommander 3                       un projet
    python manage.py recommander                         tous les projets
    python manage.py recommander --scenarios             les projets fictifs de scenarios_fictifs.py
    python manage.py recommander --scenarios --csv DOSSIER    résultats complets, à ouvrir dans un tableur
"""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp import profil_projet, recommandation as reco, scenarios_fictifs
from EntreprisesApp.models import Entreprise
from EntreprisesApp.profil_organisation import lire_toutes
from Projet_App.models import Projet


class Command(BaseCommand):
    help = "Organisations recommandées pour un projet, par relation, avec les preuves."

    def add_arguments(self, parser):
        parser.add_argument("projet", nargs="?", type=int)
        parser.add_argument("--scenarios", action="store_true", help="Projets fictifs au lieu des projets enregistrés")
        parser.add_argument("--max", type=int, default=5, help="Résultats affichés par relation (5 par défaut)")
        parser.add_argument("--csv", metavar="DOSSIER", help="Écrit aussi tous les résultats dans ce dossier")

    def handle(self, *args, **options):
        if options["scenarios"]:
            sujets = [(code, s[0], reco.Projet(scenarios_fictifs.passages(s)))
                      for code, s in {**scenarios_fictifs.CALIBRAGE, **scenarios_fictifs.CONTROLE, **scenarios_fictifs.FINAL, **scenarios_fictifs.NEGATIFS}.items()]
        else:
            projets = Projet.objects.order_by("pk")
            if options["projet"]:
                projets = projets.filter(pk=options["projet"])
                if not projets:
                    raise CommandError(f"Le projet {options['projet']} n'existe pas.")
            sujets = []
            for p in projets:
                profil = profil_projet.obtenir(p)
                sujets.append((f"projet_{p.pk}", p.nom, reco.Projet(profil_projet.collecter(p), profil.analyse, profil.corrections)))
        organisations, lignes, refus = lire_toutes(Entreprise.objects.all()), [], []
        for code, nom, projet in sujets:
            resultat = reco.evaluer(projet, organisations)
            self._afficher(nom, resultat, options["max"])
            for categorie, liste in resultat.par_categorie.items():
                for rang, x in enumerate(liste, 1):
                    lignes.append([code, categorie, rang, x.entreprise.pk, x.entreprise.nom, x.entreprise.pays, x.force, x.score, x.identite["libelle"], x.informations["libelle"], x.pourquoi, " | ".join(x.exigences),
                                   " | ".join(f"{m.explication} (+{m.points:.0f}, {m.niveau_preuve}) PROJET {m.projet} ORGANISATION {m.organisation}" for m in x.motifs),
                                   " ; ".join(x.manques), " ; ".join(x.reserves), " ; ".join(x.informations["manques"])])
            refus += [[code, categorie, e.pk, e.nom, raison] for e, categorie, raison in resultat.ecartees]
        if options["csv"]:
            dossier = Path(options["csv"])
            dossier.mkdir(parents=True, exist_ok=True)
            (dossier / ".gitignore").write_text("*\n", encoding="utf-8")
            prefixe = "scenarios" if options["scenarios"] else "projets"
            self._ecrire(dossier / f"{prefixe}_recommandations.csv", ["projet", "relation", "rang", "id", "organisation", "pays", "force", "points", "identite", "informations", "pourquoi", "exigences du projet", "preuves",
                                                                      "manques", "reserves", "informations manquantes"], lignes)
            self._ecrire(dossier / f"{prefixe}_ecartees.csv", ["projet", "relation", "id", "organisation", "raison"], refus)
            self.stdout.write(self.style.SUCCESS(f"{len(lignes)} résultat(s) dans {dossier}"))

    @staticmethod
    def _ecrire(chemin, entete, lignes):
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerows([entete, *lignes])

    def _afficher(self, nom, resultat, maximum):
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n===== {nom}"))
        for message in resultat.messages:
            self.stdout.write(self.style.WARNING(f"  ! {message}"))
        for categorie, liste in resultat.par_categorie.items():
            compte = ", ".join(f"{n} {f}" for f in ("forte", "moyenne", "faible") if (n := sum(x.force == f for x in liste)))
            self.stdout.write(self.style.SUCCESS(f"\n{reco.CATEGORIES[categorie]} : {compte or 'aucune'}"))
            for x in liste[:maximum]:
                self.stdout.write(f"  - {x.entreprise.nom} [{x.force}, {x.score} points ; identité {x.identite['libelle']} ; informations {x.informations['libelle']}]")
                self.stdout.write(f"      pourquoi : {x.pourquoi}")
                for m in x.motifs[:4]:
                    self.stdout.write(f"      + {m.explication} (+{m.points:.0f}) — {m.projet[:90]} <-> {m.organisation[:130]}")
                if x.manques:
                    self.stdout.write(f"      manque : {', '.join(x.manques[:5])}")
                for reserve in x.reserves:
                    self.stdout.write(f"      réserve : {reserve}")
            if len(liste) > maximum:
                self.stdout.write(f"  … et {len(liste) - maximum} autre(s)")
        if resultat.generalistes:
            self.stdout.write(f"\nAccompagnent tout projet qui démarre, sans lien particulier avec celui-ci : {', '.join(e.nom for e in resultat.generalistes)}")
