"""
Aperçu des capacités à ajouter, à partir des sites lus par lire_sites.

    python manage.py apercu_enrichissement DOSSIER               écrit les fichiers à relire ; rien en base
    python manage.py apercu_enrichissement DOSSIER --appliquer   enregistre les lignes « garder » de propositions.csv

Une décision (et un niveau corrigé) déjà écrits dans propositions.csv sont conservés quand on relance l'aperçu. Sans décision, rien n'est enregistré.
"""
import csv
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp import enrichissement
from EntreprisesApp.management.commands.lire_sites import deja_lus

CHAMPS = ["decision", "motif", "entreprise", "organisation", "libelle", "niveau", "type", "phrase", "url", "page", "lue_le", "methode"]


def lire_csv(chemin):
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ecrire_csv(chemin, champs, lignes):
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        sortie = csv.DictWriter(f, champs, delimiter=";", extrasaction="ignore")
        sortie.writeheader()
        sortie.writerows(lignes)


class Command(BaseCommand):
    help = "Prépare, puis enregistre après relecture, les capacités lues sur les sites officiels."

    def add_arguments(self, parser):
        parser.add_argument("dossier")
        parser.add_argument("--appliquer", action="store_true", help="Enregistrer les propositions marquées « garder »")

    def handle(self, *args, **options):
        dossier = Path(options["dossier"])
        relues = lire_csv(dossier / "propositions.csv")
        if options["appliquer"]:
            if not relues:
                raise CommandError("Aucune proposition : lancez d'abord l'aperçu.")
            sans = sum(p["decision"] not in (enrichissement.GARDER, enrichissement.ECARTER) for p in relues)
            if sans:
                raise CommandError(f"{sans} proposition(s) sans décision : écrivez « garder » ou « écarter » dans propositions.csv.")
            r = enrichissement.appliquer(relues)
            self.stdout.write(self.style.SUCCESS(f"{r.get('capacites', 0)} capacité(s) enregistrée(s) pour {r['organisations']} organisation(s) ; "
                                                 f"{r['ignorees']} déjà connue(s), laissée(s) telle(s) quelle(s)"))
            return
        sites = deja_lus(dossier)
        if not sites:
            raise CommandError("Aucun site lu : lancez d'abord lire_sites.")
        bilans, propositions, refus = enrichissement.proposer(sites)
        # La décision vaut pour cette phrase précise : si la phrase change, il faut relire
        decisions = {(p["entreprise"], p["libelle"], p["phrase"]): (p["decision"], p["motif"], p["niveau"]) for p in relues if p["decision"]}
        for p in propositions:
            p["decision"], p["motif"], p["niveau"] = decisions.get((str(p["entreprise"]), p["libelle"], p["phrase"]), ("", "", p["niveau"]))
        ecrire_csv(dossier / "propositions.csv", CHAMPS, propositions)
        ecrire_csv(dossier / "mentions_refusees.csv", ["entreprise", "organisation", "libelle", "refus", "phrase", "url"], refus)
        ecrire_csv(dossier / "sites.csv", list(bilans[0]), bilans)
        ecrire_csv(dossier / "sites_en_echec.csv", list(bilans[0]), [b for b in bilans if b["issue_site"] in enrichissement.ETATS.values()])
        ecrire_csv(dossier / "sites_a_verifier.csv", list(bilans[0]), [b for b in bilans if b["issue_site"] in (enrichissement.SITE_DOUTEUX, enrichissement.SITE_ETRANGER)])
        ecrire_csv(dossier / "sans_preuve.csv", list(bilans[0]),
                   [b for b in bilans if b["resultat"] in (enrichissement.SANS_PREUVE, enrichissement.TEXTE_INSUFFISANT)])
        for issue, nombre in Counter(b["issue_site"] for b in bilans).most_common():
            self.stdout.write(f"{nombre:4}  {issue}")
        self.stdout.write(self.style.SUCCESS(f"{len(propositions)} proposition(s) pour {len({p['entreprise'] for p in propositions})} organisation(s), "
                                             f"{len(refus)} mention(s) refusée(s). Relisez {dossier / 'propositions.csv'}."))
