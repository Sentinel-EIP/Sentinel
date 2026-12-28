# SENTINEL

**Plateforme d'aide à la décision d'investissement, orientée risque**


Sentinel est un projet EIP centre sur la robustesse, la transparence et le
controle utilisateur. Le projet combine :

- analyse de marche (indicateurs techniques + modeles IA),
- synthese de signaux comprehensibles,
- gouvernance stricte du risque (drawdown, exposition, mode cash),
- exécution progressive (analyse seule -> paper trading -> exécution réelle encadrée).

## Fonctionnalités clés

- **Architecture modulaire** : ingestion données, analyse IA, synthèse, risk governor, exécution, interface.
- **Application web hébergée** : la bêta (mars-mai 2027) tournera sur le serveur de l'équipe ; seul le pont MetaTrader 5 (un Expert Advisor, « Sentinel Bridge ») s'installera chez l'utilisateur.
- **IA explicable** : recommandations traçables et auditables.
- **Résilience** : mode dégradé et continuité de service en cas de panne d'un module.

## Demarrage rapide

```bash
cp .env.example .env
for v in POSTGRES_PASSWORD APP_DB_PASSWORD REDIS_PASSWORD API_SECRET_KEY; do
  sed -i.bak "s/^$v=$/$v=$(openssl rand -hex 32)/" .env   # .bak : exige par macOS
done
rm .env.bak
./scripts/dev.sh up            # l'api applique les migrations a son demarrage
```

API sur http://localhost:8000/docs, frontend sur http://localhost:5173.

Les comptes se creent sur invitation. Pour le premier :

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml \
  exec api python -m app.cli inviter <email> --admin
```

puis ouvrir le lien affiche. Les emails du dev sont visibles sur
http://localhost:8025 (Mailpit). Les bougies BTCUSDC et ETHUSDC arrivent dans la
minute (collecte au demarrage du worker, puis tous les quarts d'heure).
Voir [CONTRIBUTING.md](CONTRIBUTING.md) pour les commandes et conventions.

## API

Toutes les routes, sauf `/health*`, `/auth/*` et `/bridge/*`, exigent une session : un
cookie httpOnly pose par `/auth/login` ou `/auth/register`. Les routes `/admin/*`
sont reservees aux administrateurs. Une requete qui modifie quelque chose doit
venir de l'application (`APP_URL` ou `API_CORS_ORIGINS`).

| Route                         | Role                                              |
| ----------------------------- | ------------------------------------------------- |
| `POST /auth/login`, `/auth/logout` | connexion par email, deconnexion (cookie de session) |
| `POST /auth/invitation`, `/auth/register` | verifier une invitation, creer le compte |
| `POST /auth/password/forgot`, `/auth/password/reset` | lien par email, nouveau mot de passe |
| `POST /admin/invitations`, `GET` et `DELETE` | inviter (lien toujours renvoye), lister, revoquer |
| `GET /admin/users`, `POST /admin/users/{id}/password-reset` | comptes (derniere connexion, analyses sur 7 jours), lien de reinitialisation de secours |
| `POST /admin/users/{id}/deactivate`, `/reactivate`, `DELETE /admin/users/{id}` | couper ou rendre l'acces d'un compte, le supprimer |
| `GET /users/me`, `/users/me/activity` | compte et journal d'actions               |
| `POST /users/me/password`     | changer de mot de passe (ferme toutes les sessions, en ouvre une nouvelle) |
| `GET /market/assets`, `/market/assets/{symbol}` | actifs suivis, dernier prix, historique disponible |
| `GET /market/symbols`, `/market/candles` | historique de marche (TimescaleDB)     |
| `POST /analysis/volatility`   | cone de volatilite (service ML), enregistre       |
| `GET /analysis/results`       | historique des resultats IA de l'utilisateur      |
| `GET /risk/summary`, `/alerts` | volatilite, drawdowns, alertes de seuil          |
| `GET /risk/rules`, `PUT /risk/rules/{kind}` | limites du gilet pare-balles, etat du jour, changements en attente |
| `POST /risk/check`, `GET /risk/checks` | controle d'une position avant de la prendre, journal des controles |
| `GET /risk/behavior`          | surtrading, trading de revanche, positions trop grosses, sur 7 jours |
| `GET` et `PUT /portfolio/account` | compte simule : capital declare, gains, journee  |
| `GET` et `POST /portfolio/positions`, `POST /portfolio/positions/{id}/close` | positions simulees : lister, ouvrir, fermer |
| `WS /ws/prices`               | prix en direct des actifs suivis (protocole : `backend/app/api/routes/live.py`) |
| `POST /mt5/pairing-code`, `GET` et `DELETE /mt5/bridge` | relier un MetaTrader 5, etat du pont et du compte, deconnecter |
| `GET /mt5/positions`, `/mt5/symbols`, `/mt5/limits` | compte MetaTrader : positions, actifs, limites du gilet |
| `POST /mt5/check`, `POST /mt5/orders`, `GET /mt5/orders`, `/mt5/orders/{client_order_id}` | controler puis envoyer un ordre (coupe par defaut : `MT5_ORDERS_ENABLED`) |
| `POST /bridge/pair`, `/bridge/sync` | reserve a l'Expert Advisor « Sentinel Bridge » (`docs/PONT-MT5.md`) |

Services : `api`, `worker` (collecte, jobs), `scheduler` (planification),
`feed` (prix en direct, une connexion au flux Binance), `ml` (modeles), `db` (PostgreSQL + TimescaleDB), `backup` (sauvegarde nocturne
de la base, voir `docs/SAUVEGARDE-BASE.md`), `redis`, `frontend`, `proxy`.

## Stack

| Couche        | Technologies                                        |
| ------------- | --------------------------------------------------- |
| Backend       | Python 3.11, FastAPI, SQLModel, Alembic, Celery      |
| Donnees       | PostgreSQL 18 + TimescaleDB, Redis                   |
| IA / ML       | PyTorch, scikit-learn, ta, transformers              |
| Frontend      | React 19, Vite, Zustand, TradingView Lightweight Charts |
| Infra         | Docker, Docker Compose, Nginx                        |
| Observabilite | Prometheus, Grafana, Loki (phase ulterieure)         |

## Structure du repository

```
backend/     API FastAPI, workers Celery, migrations   (api, auth, db, core, risk)
ml/          service des modeles IA, image separee     (model, data)
frontend/    interface React + design system v1.2      (frontend)
infra/       Dockerfiles, configuration Nginx          (infra, config)
scripts/     dev.sh, point d'entree unique ; ci/        (infra)
docs/        adr/, deploiement, sauvegardes, ECARTS.md  (docs)
.github/     CI : lint, tests, securite, build         (ci, cd)
EIP-documentation/
  deliverables/        livrables rediges du projet
  workshops/guides/    supports atelier en markdown
  workshops/pdfs/      PDFs de reference et supports officiels
  context/             contexte projet
```

Le service ML est volontairement separe du backend : ses dependances pesent
environ 2 Go, et les melanger imposerait ce poids a chaque rebuild de l'API.

## Environnements

| Environnement | Usage                                      |
| ------------- | ------------------------------------------ |
| Local Dev     | poste developpeur, `docker-compose.dev.yml` |
| Shared Dev    | equipe, deploiement auto depuis `dev`       |
| Staging       | miroir de production, validation des RC     |
| Production    | execution stable, sauvegardes et alerting   |


La documentation est centralisée dans `EIP-documentation/` :
- `EIP-documentation/deliverables/` : livrables rédigés du projet
- `EIP-documentation/workshops/guides/` : supports atelier en markdown
- `EIP-documentation/workshops/pdfs/` : PDFs de référence et supports officiels
- `EIP-documentation/context/` : contexte projet
