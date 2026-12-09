"""
Évalue le pipeline IA avec la VRAIE API Groq sur les prompts de scripts/prompts_test.py.

Pour chaque prompt on vérifie :
  - que chaque étape produit un JSON conforme aux schémas (analyse, besoins, diagrammes) ;
  - que le PlantUML généré compile (plantuml.jar) ;
  - que le contrôle de cohérence ne trouve aucun problème ;
  - qu'un prompt vague déclenche des questions de clarification au lieu d'une génération.

Usage :   python scripts/evaluer_ia.py [bibliotheque ecommerce hotel vague]
Sortie :  scripts/resultats/<prompt>/ (JSON + .puml) et un résumé ; code de sortie 1 si un test échoue.
"""
import json
import os
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from ai import coherence, pipeline, plantuml  # noqa: E402
from ai.prompts import VERSION  # noqa: E402
from prompts_test import PROMPTS  # noqa: E402


# Pause entre deux prompts pour ne pas épuiser le quota gratuit de l'API (0 pour désactiver)
PAUSE_S = int(os.getenv("EVAL_PAUSE_S", "30"))


def evaluer(cle, cfg, dossier):
    rapport = {"prompt": cle, "attendu": cfg["attendu"], "ok": False, "details": []}
    debut = time.time()
    etapes = []
    try:
        res = pipeline.generer(cfg["texte"], cfg["titre"], lambda e, p, m: etapes.append(m))
    except pipeline.ClarificationNecessaire as e:
        rapport["questions"] = e.questions
        rapport["ok"] = cfg["attendu"] == "clarification"
        rapport["details"].append(f"clarification demandée ({len(e.questions)} questions)")
    except Exception as e:  # noqa: BLE001
        rapport["details"].append(f"ÉCHEC {type(e).__name__}: {e}")
    else:
        dossier.mkdir(parents=True, exist_ok=True)
        for nom, objet in (("analyse", res.analyse), ("besoins", res.besoins), ("diagrammes", res.diagrammes)):
            (dossier / f"{nom}.json").write_text(json.dumps(objet.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        (dossier / "usecase.puml").write_text(res.plantuml_usecase, encoding="utf-8")
        (dossier / "classes.puml").write_text(res.plantuml_classes, encoding="utf-8")

        compile_ok = True
        for nom, code in (("cas d'utilisation", res.plantuml_usecase), ("classes", res.plantuml_classes)):
            v = plantuml.verifier(code)
            etat = "compile" if v.valide and v.verifie else ("NON VÉRIFIÉ" if v.valide else "ERREUR " + plantuml.formater_erreur(v, code))
            compile_ok &= v.valide and v.verifie
            rapport["details"].append(f"PlantUML {nom} : {etat}")
        problemes = coherence.verifier(res.besoins, res.diagrammes, [a.nom for a in res.analyse.acteurs],
                                      [e.nom for e in res.analyse.entites])
        rapport["details"].append(f"{len(res.besoins.besoins_fonctionnels)} BF, {len(res.besoins.besoins_non_fonctionnels)} BNF, "
                                  f"{len(res.diagrammes.usecase.cas)} cas, {len(res.diagrammes.classes.classes)} classes")
        rapport["details"].append("cohérence : " + ("OK" if not problemes else f"{len(problemes)} problème(s) : {problemes}"))
        rapport["modeles"] = sorted(res.modeles)
        rapport["ok"] = cfg["attendu"] == "generation" and compile_ok and not problemes
    rapport["duree_s"] = round(time.time() - debut, 1)
    rapport["etapes"] = etapes
    return rapport


def main():
    choix = sys.argv[1:] or list(PROMPTS)
    print(f"Pipeline IA — prompts v{VERSION} — jar PlantUML : {'OK' if plantuml.jar_disponible() else 'ABSENT'}\n")
    rapports = []
    for i, cle in enumerate(choix):
        if i and PAUSE_S:
            time.sleep(PAUSE_S)          # le quota gratuit Groq (tokens/minute) se réinitialise chaque minute
        print(f"=== {cle} ===", flush=True)
        r = evaluer(cle, PROMPTS[cle], RACINE / "scripts" / "resultats" / cle)
        rapports.append(r)
        print(("  OK  " if r["ok"] else "  ÉCHEC ") + f"({r['duree_s']} s)")
        for d in r["details"]:
            print("   -", d)
        for q in r.get("questions", []):
            print("   ?", q)
    ok = sum(r["ok"] for r in rapports)
    print(f"\nRésultat : {ok}/{len(rapports)} prompts conformes")
    (RACINE / "scripts" / "resultats").mkdir(exist_ok=True)
    (RACINE / "scripts" / "resultats" / "rapport.json").write_text(json.dumps(rapports, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(0 if ok == len(rapports) else 1)


if __name__ == "__main__":
    main()
