#!/usr/bin/env python3
"""Parties du depot touchees par une PR ou un push : decide quels jobs de CI lancer.

Une PR qui ne touche que la documentation ne reconstruit pas les images ; une PR
qui ne touche que le frontend ne relance pas les tests Python. Tout changement de
la CI elle-meme (workflows, scripts) relance tout : la CI doit se valider entiere.

Sorties (une par zone, "true" ou "false") : backend, ml, frontend, stack, tooling.
  stack   : les images ou leur assemblage ont change (build, Trivy, smoke)
  tooling : la CI ou ses scripts ont change (meta-tests de verifier.sh)

Usage :
  python3 scripts/ci/changed_areas.py BASE HEAD [--github-output FICHIER]
  python3 scripts/ci/changed_areas.py --all [--github-output FICHIER]
BASE vide ou fait de zeros (premier push d'une branche) : tout est lance.
"""

import argparse
import fnmatch
import subprocess
import sys

# Motifs fnmatch sur les chemins relatifs a la racine ("*" traverse les "/").
AREAS: dict[str, tuple[str, ...]] = {
    "backend": ("backend/*",),
    "ml": ("ml/*",),
    "frontend": ("frontend/*",),
    "stack": (
        "backend/*",
        "ml/*",
        "frontend/*",
        "infra/docker/*",
        "infra/nginx/*",
        "infra/db/*",
        "docker-compose.yml",
        "docker-compose.dev.yml",
        ".dockerignore",
        ".env.example",
    ),
    "tooling": (".github/workflows/*", ".github/actions/*", "scripts/*"),
}
# Toucher la CI relance toutes les zones.
EVERYTHING = AREAS["tooling"]


def changed_files(base: str, head: str) -> list[str] | None:
    """None si la comparaison est impossible (base absente apres un force-push)."""
    # Trois points : ce que la branche apporte depuis son point de depart, pas
    # ce qui a bouge sur la base entre-temps.
    res = subprocess.run(  # noqa: S603 - git avec des SHA, sans shell
        ["git", "diff", "--name-only", f"{base}...{head}"],  # noqa: S607
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"Comparaison {base}...{head} impossible : tout est lance.\n{res.stderr}")
        return None
    return [f for f in res.stdout.splitlines() if f]


def classify(files: list[str] | None) -> dict[str, bool]:
    """None : tout lancer (lancement manuel, premier push d'une branche)."""
    if files is None or any(fnmatch.fnmatch(f, p) for f in files for p in EVERYTHING):
        return dict.fromkeys(AREAS, True)
    return {
        area: any(fnmatch.fnmatch(f, p) for f in files for p in patterns)
        for area, patterns in AREAS.items()
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("base", nargs="?", default="")
    parser.add_argument("head", nargs="?", default="HEAD")
    parser.add_argument("--all", action="store_true", help="tout lancer")
    parser.add_argument("--github-output", help="fichier $GITHUB_OUTPUT")
    args = parser.parse_args()

    if args.all or not args.base.strip("0"):
        files = None
        print("Tout est lance (lancement manuel ou premier push).")
    else:
        files = changed_files(args.base, args.head)
        if files is not None:
            print(f"{len(files)} fichier(s) modifie(s) :")
            for f in files:
                print(f"   {f}")

    areas = classify(files)
    print()
    for area, on in areas.items():
        print(f"   {area:9} {'oui' if on else 'non'}")
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as out:
            for area, on in areas.items():
                out.write(f"{area}={'true' if on else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
