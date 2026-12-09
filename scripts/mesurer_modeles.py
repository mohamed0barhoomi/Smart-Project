"""
Mesure la durée du pipeline IA (vraie API Groq) pour CHAQUE modèle pris isolément, sur les prompts de génération.
Sert à choisir l'ordre de GROQ_MODELS : le plus rapide qui reste conforme en premier.

Usage :  python scripts/mesurer_modeles.py [modele1,modele2,...]      (par défaut : les modèles de GROQ_MODELS)
Pause de MESURE_PAUSE_S secondes (60 par défaut) entre deux essais pour laisser le quota par minute se reconstituer.
Sortie : tableau dans la console + scripts/resultats/durees_modeles.json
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

from django.conf import settings  # noqa: E402

from ai import coherence, pipeline, plantuml  # noqa: E402
from prompts_test import PROMPTS  # noqa: E402

PAUSE_S = int(os.getenv("MESURE_PAUSE_S", "60"))


def essai(modele, cfg):
    settings.GROQ_MODELS = [modele]
    debut = time.time()
    try:
        res = pipeline.generer(cfg["texte"], cfg["titre"])
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "duree_s": round(time.time() - debut, 1), "detail": f"{type(e).__name__}: {str(e)[:120]}"}
    compile_ok = all(plantuml.verifier(c).valide for c in (res.plantuml_usecase, res.plantuml_classes))
    problemes = coherence.verifier(res.besoins, res.diagrammes, [a.nom for a in res.analyse.acteurs], [e.nom for e in res.analyse.entites])
    return {"ok": compile_ok and not problemes, "duree_s": round(time.time() - debut, 1),
            "detail": "conforme" if compile_ok and not problemes else f"{len(problemes)} incohérence(s), compile={compile_ok}"}


def main():
    modeles = sys.argv[1].split(",") if len(sys.argv) > 1 else list(settings.GROQ_MODELS)
    prompts = [k for k, v in PROMPTS.items() if v["attendu"] == "generation"]
    resultats, premier = {}, True
    for m in modeles:
        for k in prompts:
            if not premier:
                time.sleep(PAUSE_S)
            premier = False
            r = essai(m, PROMPTS[k])
            resultats.setdefault(m, {})[k] = r
            print(f"{m:28s} {k:12s} {r['duree_s']:6.1f} s  {'OK ' if r['ok'] else 'KO '} {r['detail']}", flush=True)
    print("\nMoyenne par modèle (essais conformes seulement) :")
    for m, par in resultats.items():
        bons = [r["duree_s"] for r in par.values() if r["ok"]]
        print(f"  {m:28s} {sum(r['ok'] for r in par.values())}/{len(par)} conformes, moyenne {sum(bons) / len(bons):.1f} s" if bons
              else f"  {m:28s} 0/{len(par)} conforme")
    Path(RACINE / "scripts" / "resultats" / "durees_modeles.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
