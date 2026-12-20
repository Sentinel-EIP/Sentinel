# Contribuer a Sentinel

## Demarrer

```bash
git clone git@github.com:Sentinel-EIP/Sentinel.git && cd Sentinel
cp .env.example .env
for v in POSTGRES_PASSWORD APP_DB_PASSWORD REDIS_PASSWORD API_SECRET_KEY; do
  sed -i.bak "s/^$v=$/$v=$(openssl rand -hex 32)/" .env   # .bak : exige par macOS
done
rm .env.bak
./scripts/dev.sh up            # l'api applique les migrations a son demarrage
```

Un secret vide fait echouer `docker compose` avec un message explicite.
Les comptes se creent sur invitation : voir le README pour le premier. Dans
`/docs`, `POST /auth/login` pose le cookie de session : les autres routes
marchent ensuite, inutile de passer par **Authorize**.

| Service  | URL                          |
| -------- | ---------------------------- |
| API      | http://localhost:8000/docs   |
| ML       | http://localhost:8100/docs   |
| Frontend | http://localhost:5173        |
| Postgres | `./scripts/dev.sh psql` (non publie) |

Tous les ports sont publies sur 127.0.0.1. Postgres et Redis ne sont pas
publies du tout, meme en dev : `./scripts/dev.sh psql` ouvre un psql avec le
role applicatif, `docker compose exec redis redis-cli` un client Redis
(authentifie via `REDISCLI_AUTH`). Sous Docker Desktop, l'hote ne voit pas les
IP des conteneurs : un tunnel SSH vers db n'a rien a viser.

Le schema Postgres porte le nom du role applicatif, et c'est une contrainte de
securite : ne pas le renommer, voir
[ADR 0001](docs/adr/0001-schema-applicatif-postgres.md). Les migrations
tournent avec ce role (`env.py` refuse le superutilisateur) ; un modele
SQLModel modifie s'accompagne d'une migration (`./scripts/dev.sh revision
"..."`), sinon `alembic check` fait echouer le smoke test de la CI.

**`.env` existant** (cree avant le role applicatif) : `docker compose` refuse de
demarrer tant que `APP_DB_PASSWORD` et `REDIS_PASSWORD` manquent. Les ajouter a
la main (`openssl rand -hex 32`), avec `APP_DB_USER=sentinel_app`, et verifier
que la ligne `API_SECRET_KEY=` ne porte pas de commentaire en fin de ligne : il
deviendrait la cle. `./scripts/dev.sh up` cree ensuite le role sur le volume
existant (`./scripts/dev.sh db-roles` le fait a la demande).

Commandes : `up`, `down`, `logs [service]`, `ps`, `migrate`, `revision "msg"`,
`test`, `lint`, `shell [service]`, `psql`, `db-roles`, `reset`.

## Dependances Python

Gerees par [uv](https://docs.astral.sh/uv/) : les versions exactes sont
verrouillees dans `backend/uv.lock` et `ml/uv.lock`, et les images comme la CI
installent ces versions.

- **Ajouter une dependance** : `uv add <paquet>` dans `backend/` ou `ml/`
  (`uv add --optional dev <paquet>` pour un outil de dev), puis committer
  `pyproject.toml` et `uv.lock`. La CI echoue si `uv.lock` n'est plus a jour.
- **Monter les versions** : Dependabot propose une PR chaque semaine ; a la
  main, `uv lock --upgrade`.
- **Installer sur un poste** : `uv sync --extra dev`.

Sur un hote SELinux (Fedora), les montages du depot portent l'option `:z` dans
les fichiers compose : sans elle, les conteneurs ne peuvent pas les lire.

## Branches et pull requests

Modele du dossier technique (`sentinel_deployment_cicd_plan.md`, section 4),
avec deux adaptations assumees, a reporter dans le dossier (voir
[ECARTS](docs/ECARTS.md), E9) : `dev` au lieu de `develop`, et `feat/`, `fix/`
(alignes sur les types de commit) au lieu de `feature/`.

- `main` — production ; build rouge interdit
- `dev` — integration, cible par defaut des PR
- `feat/<scope>-<sujet>`, `fix/<scope>-<sujet>` — travail courant
- `hotfix/*` — correctif urgent de production
- `release/*` — preparation de version (SemVer, tags `-rc`)
- `staging/*` — pre-production

Regles de PR, imposees par les rulesets `protection-dev` et `protection-main` :

- PR obligatoire, avec l'approbation d'un code owner de chaque zone touchee
  (`.github/CODEOWNERS`) et les conversations resolues ; ni push direct, ni
  force-push, ni suppression de `dev` ou `main` ;
- `dev` : **squash merge** seul. Le commit reprend le titre de la PR (ou celui
  de son commit, s'il est seul) et, dans son corps, les messages des commits :
  commitlint controle le titre et chaque commit (check `Titre de PR`) ;
- `main` : **merge commit** seul, pour les livraisons `dev -> main`. Un squash
  recreerait une divergence entre les deux branches ;
- checks requis : `CI — ok` et `Titre de PR — Conventional Commits` ;
- le lead dev (equipe `lead`) peut merger une PR sans attendre ces conditions,
  jamais pousser directement.

Une pile de PR (chacune basee sur la precedente) se merge en merge commit dans
les branches de la pile ; apres un squash sur `dev`, la PR suivante se rebase.

## La CI

`.github/workflows/` :

| Fichier | Role |
|---|---|
| `ci.yml` | Chef d'orchestre : repere les parties modifiees, lance leurs briques, rend le verdict `CI — ok` |
| `_backend.yml`, `_ml.yml`, `_frontend.yml` | Lint, types et tests de chaque partie |
| `_docker.yml` | Build des images (`docker-bake.hcl`), Trivy, puis la stack demarre et repond (smoke) |
| `_securite.yml` | gitleaks (secrets) et pip-audit (dependances Python) |
| `pr-titre.yml` | Titre de PR et messages de ses commits conformes a Conventional Commits (pour Dependabot : le titre seul) |
| `copie-ecole.yml` | Copie du depot vers celui de l'ecole a chaque push sur `main` |

Une PR ne lance que les briques des parties qu'elle touche ; modifier un
workflow les relance toutes.

## Verifier avant de pousser

Avec la stack de dev demarree (`./scripts/dev.sh up`) :

```bash
./scripts/dev.sh lint     # ruff, format, mypy, eslint, tsc : comme la CI
./scripts/dev.sh test     # tests backend, ml et frontend
```

## Commits

Conventional Commits, verifies par `commitlint` sur chaque PR : le titre de la
PR (reverifie a chaque renommage) et, vers `dev`, chaque commit propre a la PR
(vers `main`, les commits sont les squash deja sur `dev`). Le scope est
**obligatoire**. Avec le squash merge, le commit de `dev` reprend le **titre de
la PR**, ou celui du commit s'il est seul.

- Corps du commit : 100 caracteres au plus par ligne.
- Une suggestion validee depuis l'interface GitHub cree un commit : lui donner
  un message conforme dans la fenetre de validation (« Apply suggestions from
  code review » est refuse).
- Les commits de fusion (« Merge branch ... »), `fixup!`, `amend!` et
  `Revert "..."` ne sont pas controles. Seul dans une PR, un tel commit
  donnerait son titre au squash : le corriger dans la fenetre de fusion.

```
feat(risk): ajoute le plafond de pertes consecutives
fix(api): corrige le code 500 sur symbole inconnu
```

Scopes autorises : `frontend`, `api`, `auth`, `db`, `model`, `data`,
`strategy`, `broker`, `risk`, `core`, `infra`, `config`, `ci`, `cd`, `docs`,
`deps`, `repo`.

## Definition of Done

Une fonctionnalite est terminee quand :

- ses tests unitaires existent et passent ;
- ses cas d'erreur sont verifies ;
- son impact risque est couvert par un test ;
- son comportement est observable (metriques `/metrics`, logs structures) et
  trace dans les dashboards de test (`sentinel_testing_policy.md`, section 8) ;
- la CI est verte, sans exception.

Seuils de couverture, appliques par la CI : backend >= 70 % au global, et
>= 90 % pour chaque paquet critique declare dans `backend/pyproject.toml`
(`[tool.sentinel]`, aujourd'hui `app/risk` et `app/execution`) ; frontend
>= 60 % (`frontend/vite.config.ts`). Un nouveau module critique s'ajoute a
cette liste, pas ailleurs.

## Regles produit

Chaque regle indique sa source ; en cas de doute, le dossier technique fait foi.

**Issues du dossier technique** (`sentinel_solution_track_action_plan.md`,
US1.4 et US3.x ; `sentinel_technology_environment.md`, couches 4 et 5) :

1. **Nature des sorties : Sentinel prédit et sécurise à l'action.** Décision
   du 2026-09-27, à valider avec Aurel ([ECARTS](docs/ECARTS.md), E10).
   Sentinel fournit une analyse directionnelle, tendance et signal (US3.1,
   US3.3), puis évalue l'action que le trader s'apprête à prendre et ajuste la
   protection. Toute sortie affichée porte son niveau de confiance, mesuré et
   non décoré, et son explication (US3.4) ; une analyse diffusée n'est pas une
   recommandation d'investissement personnalisée.
2. **Le risk-governor a le dernier mot.** Aucun ordre ne part sans passer par
   ses garde-fous (drawdown, exposition, suspension, mode cash : couche 4), et
   l'execution est progressive : analyse seule, paper trading, puis reel
   encadre (US1.4, couche 5).

**Issues du design system v1.2** (`frontend/src/styles/tokens.css`, absent du
dossier) :

3. **`risk-critical` (rouge) est reserve au depassement d'un seuil de risque.**
   Un chiffre negatif ordinaire s'ecrit en `value-negative` ; aucun rouge ni
   vert reflexe sur les prix.
4. **L'etat « perime » se declenche sur le heartbeat de la connexion**, jamais
   sur l'absence de variation d'un prix.

**Decisions d'equipe absentes du dossier**, a y reporter ou a abandonner
(ECARTS, E9) :

5. **Tout score affiche porte sa fiabilite historique mesuree**, au-dela du
   simple niveau de confiance demande par le dossier.
6. **Durcir une regle de risque est immediat ; l'assouplir attend 24 h.**
   Les seuils d'alerte sont aujourd'hui fixes dans le code
   (`backend/app/risk/alerts.py`) : la regle s'appliquera quand ils deviendront
   reglables.

## Ecarts connus

Les limites acceptees ou en attente de decision sont dans
[docs/ECARTS.md](docs/ECARTS.md), avec leur symptome : si quelque chose casse
de facon inexpliquee, commencer par la. Ajouter une entree plutot que de
laisser un contournement sans trace.

## Secrets

Jamais dans le depot. `gitleaks` tourne sur chaque PR. Les variables passent
par `.env`, documente dans `.env.example`.
