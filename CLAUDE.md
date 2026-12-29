# CLAUDE.md — dépôt Sentinel

Consignes pour Claude (et pour toute IA de code) qui travaille sur ce dépôt. Ce fichier fait foi : si tu codes avec un autre outil, fais-le adapter par ton IA et refais l'adaptation quand il change.

## Le projet

Sentinel est un outil d'aide à la décision pour traders particuliers : tableau de bord avec indicateurs IA, assistant qui évalue une position avant qu'elle soit prise, analyse du comportement, et « gilet pare-balles » (limites réglées par le trader, qui avertissent ou bloquent selon son choix). Sentinel ne trade jamais seul : aucun ordre ne part sans le clic du trader.

- Backend : FastAPI + WebSocket, PostgreSQL, Redis, Celery, Docker
- Front : React + Vite + TypeScript, React Router (navigation), Zustand (état), Lightweight Charts (graphiques), Vitest et React Testing Library (tests). Styles en CSS avec les variables de `tokens.css` : on n'utilise ni Tailwind ni Radix dans les composants. N'ajoute pas de bibliothèque d'interface sans en parler.
- Trading réel : MetaTrader 5, via l'Expert Advisor « Sentinel Bridge »
- Prix : API publique Binance (BTC, ETH), derrière une couche « fournisseur de données » interchangeable

## Avant de coder

- Chaque tâche part d'une issue GitHub. Lis-la en entier, critères d'acceptation compris.
- Tâche non triviale : propose d'abord un plan (fichiers touchés, approche) et attends l'accord avant de coder.
- Code contre un contrat écrit : le contrat front-back et le contrat d'interface avec Sentinel-Lab (#138). N'invente jamais un format, une route ou un message qui n'y est pas. S'il manque quelque chose, dis-le au lieu de l'inventer.

## Règles de code

- Le développeur est responsable de sa PR. Il peut relire en diagonale le code généré, mais il doit comprendre ce qu'il fait.
- **broker, risk et auth** : code sensible (ordres réels, limites du trader, accès). Code lisible, pas de raccourci, et signale clairement dans la PR ce qui y est modifié : la relecture humaine y est complète.
- Un fichier = une responsabilité (un composant React, un module, un service). Vise moins de 300 lignes par fichier et moins de 50 lignes par fonction. Au-delà, découpe plutôt que d'empiler.
- Pas de nouvelle dépendance sans l'accord d'un humain de l'équipe. Propose-la d'abord (laquelle et pourquoi), et note-la dans la PR.
- Ne touche pas à ce que la tâche ne demande pas.

## Tests

- On blinde de tests : chaque fonctionnalité arrive avec les siens, cas normaux et cas limites.
- Un test vérifie la **règle métier**, pas ce que le code fait déjà. Exemple : « une perte du jour de 3 % bloque les nouveaux trades si la limite est à 2 % et le mode est "bloquer" ».
- Le développeur vérifie que les tests font bien ce qu'ils sont censés faire : qu'ils testent les bonnes choses et attendent le bon résultat. Il choisit comment (les lire, en discuter avec toi…). Quand il te le demande, explique clairement ce que chaque test vérifie et pourquoi.
- **Ne modifie jamais un test pour le faire passer.** Si un test échoue, corrige le code, ou explique pourquoi le test est faux et demande avant de le changer.

## Sécurité et données

- Jamais de clé, mot de passe, jeton ou donnée personnelle dans le code, un commit, un log ou un prompt. Les secrets sont dans Vaultwarden et passent par des variables d'environnement.
- **Si le développeur te transmet un secret** (clé, mot de passe, jeton, donnée personnelle) dans un message, un fichier ou du code : arrête-toi et préviens-le tout de suite. Ne l'utilise pas, ne le recopie nulle part. Dis-lui de considérer ce secret comme compromis : il doit le révoquer et en générer un nouveau, le ranger dans Vaultwarden, et le retirer de l'historique git s'il a été commité. Ne reprends la tâche qu'une fois que c'est fait.
- Jamais de données de marché dans le dépôt (licence Binance non commerciale) : elles sont téléchargées par le serveur ou par Sentinel-Lab, jamais commitées.
- Pas de fichier de licence ajouté au dépôt : la licence n'est pas encore choisie.

## Commits et branches

- Conventional Commits, scope obligatoire, en minuscules : `type(scope): description`
- Types : feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert
- Scopes : frontend, api, auth, db, model, data, strategy, broker, risk, core, infra, config, ci, cd, docs, deps, repo
- Exemple : `fix(risk): corriger le calcul de la perte du jour`
- 100 caractères au plus par ligne, pour le titre comme pour le corps du commit. Pas de point final au titre.
- commitlint (`commitlint.config.cjs`) vérifie le titre de la PR **et chaque commit** d'une PR vers `dev` : un seul commit non conforme bloque la fusion, même avec un bon titre. Le corriger en réécrivant le message du commit.
- Branches : `main` (production), `dev` (intégration), `feat/<scope>-<sujet>`, `fix/<scope>-<sujet>`, `docs/…`, `chore/…`. Les PR vont vers `dev`.
- Pas de ligne Co-Authored-By, ni de mention « Generated with … » dans les PR.
- Le détail (commits de fusion, suggestions validées depuis GitHub) est dans `CONTRIBUTING.md`, section « Commits ».

## Pull requests

- Une PR = un sujet. Plusieurs tâches possibles si elles portent sur le même sujet, chacune liée à son issue (`Closes #…`).
- Fusion en squash vers `dev` : le commit reprend le titre de la PR (ou celui du commit, s'il est seul), qui suit donc la norme de commit.
- Checks obligatoires : `CI — ok` (lint, types, tests, images Docker, sécurité) et `Titre de PR — Conventional Commits` (titre et commits).
- Fusion : approbation d'un code owner de chaque zone touchée (`.github/CODEOWNERS`) et conversations résolues.
- Description : le modèle `.github/PULL_REQUEST_TEMPLATE.md` (ce qui change, Definition of Done, documentation à mettre à jour), complété par : comment tester, ce qui touche broker, risk ou auth, les dépendances ajoutées.

## Revue de code (Claude en revue de PR)

- Regroupe les remarques mineures dans un seul commentaire. Garde les commentaires sur une ligne pour les vrais problèmes (bug, sécurité, règle métier, contrat non respecté).
- Après avoir traité un commentaire de revue, résous son fil.
- Ne résous jamais un fil ouvert par un membre de l'équipe sans l'avoir traité ou lui avoir répondu.
- Avant de demander une fusion, vérifie qu'aucun fil n'est ouvert : tous les fils doivent être résolus.
