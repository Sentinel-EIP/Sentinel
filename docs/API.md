# Contrat front-back

Le contrat entre le front (React) et l'API (FastAPI) : ce que le front peut
appeler, ce qu'il reçoit, et comment réagir aux erreurs. Issue : #182.

- **Partie 1 à 4 : en place.** Les routes existent sur `dev`, avec leurs tests.
- **Partie 5 : proposé pour la bêta.** Le gilet pare-balles en paper trading
  (#174, #211). Rien n'est codé tant que cette partie n'est pas validée.
- **Partie 6 : ce que le front d'Aurel appelle aujourd'hui**
  (`feat/sprint-frontend-aurel`) et la réponse à chaque appel.

## Source de vérité

Les schémas exacts (champs, types, valeurs permises) sont générés par FastAPI
depuis le code :

- `http://localhost:8000/docs` en dev (Swagger) ;
- `http://localhost:8000/openapi.json` : à donner à `openapi-typescript` pour
  générer les types TypeScript du front, au lieu de les écrire à la main.

Ce document fixe ce qu'OpenAPI ne dit pas : les conventions, les erreurs, le
WebSocket, et les règles métier derrière les routes.

## 1. Conventions

| Sujet | Règle |
|---|---|
| Adresse | Le navigateur appelle `/api/<route>` sur l'origine du site (le proxy retire `/api`). Le WebSocket est `/ws/prices`. |
| Format | JSON, `Content-Type: application/json` |
| Noms de champs | `snake_case` (`last_price`, `created_at`). Le front convertit s'il veut du camelCase. |
| Dates | ISO 8601 en UTC, avec fuseau (`2026-12-19T18:00:00Z`) |
| Prix, quantités, montants | nombres JSON. Montants en **devise de cotation** de l'actif : **EUR** pour les paires suivies (`BTCEUR`, `ETHEUR`, `SOLEUR`). Pas de dollar. |
| Pourcentages | en pourcent : `2.5` veut dire 2,5 % |
| Symbole | `^[A-Z0-9]{2,20}$`, par exemple `BTCEUR` |
| Unités de temps | bougies : `1h`, `1d` (voir `GET /market/symbols`) ; analyse de volatilité : `1h`, `4h`, `1d` |
| Listes | tableau JSON direct, ordre précisé par la route |

## 2. Session, origine, erreurs

**Session par cookie.** `POST /auth/login` pose un cookie `HttpOnly`
(`sentinel_session` en local, `__Host-sentinel_session` en https), envoyé tout
seul par le navigateur. Le front ne stocke **aucun** jeton. Fin de session :
7 jours sans activité, 30 jours au plus, déconnexion, changement ou
réinitialisation du mot de passe, compte désactivé.

**Au chargement**, le front appelle `GET /users/me` : 200, la session est
valide ; 401, il affiche la connexion.

**Origine.** Les requêtes qui écrivent (`POST`, `PUT`, `PATCH`, `DELETE`) sont
refusées (403) si l'en-tête `Origin` n'est pas celui du site : protection
contre les requêtes forgées depuis un autre site. Un front servi par le proxy
n'a rien à faire.

**Erreurs.** Toute erreur a la même forme :

```json
{ "error": { "code": "not_found", "message": "Aucune bougie 1h pour ETHEUR" } }
```

Le front décide d'après le statut HTTP et `code`. `message` est lisible, en
français, mais ne sert pas à la logique.

| Statut | `code` | Quand |
|---|---|---|
| 401 | `unauthorized` | pas de session, session terminée, identifiants faux |
| 403 | `forbidden` | origine refusée, route admin sans être admin |
| 404 | `not_found` | ressource inconnue, **ou qui appartient à un autre utilisateur** |
| 409 | `conflict` | e-mail déjà utilisé, historique trop court pour une analyse |
| 422 | `validation_error` | paramètres invalides, avec `details` : `[{ "loc": [...], "message": "...", "type": "..." }]` |
| 429 | — | trop de tentatives sur `/auth/*` ou sur le changement de mot de passe (10 par minute et par adresse IP, avec une marge de 10 d’un coup), réponse du proxy |
| 503 | `service_unavailable` | service d'analyse injoignable |
| 500 | `internal_error` | erreur imprévue, sans détail interne |

## 3. Routes en place

Toutes demandent une session, sauf `/health*` et `/auth/*`. Les routes
`/admin/*` demandent un compte admin.

| Route | Rôle |
|---|---|
| `GET /health`, `GET /health/ready` | sondes ; `ready` : 503 si la base, Redis ou le ML manque |
| `POST /auth/login`, `POST /auth/logout` | connexion (pose le cookie), déconnexion |
| `POST /auth/invitation` | lit une invitation (e-mail, expiration) avant l'inscription |
| `POST /auth/register` | crée le compte depuis une invitation, et connecte |
| `POST /auth/password/forgot`, `POST /auth/password/reset` | mot de passe oublié (202 même si l'e-mail est inconnu), réinitialisation |
| `GET /users/me` | le compte connecté |
| `POST /users/me/password` | changer son mot de passe (les autres sessions sont fermées) |
| `GET /users/me/activity?limit` | son journal d'actions (connexions, changements de mot de passe…) |
| `GET/POST /admin/invitations`, `DELETE /admin/invitations/{id}` | inviter des testeurs |
| `GET /admin/users`, `POST /admin/users/{id}/deactivate`, `…/reactivate`, `DELETE /admin/users/{id}`, `POST /admin/users/{id}/password-reset` | gérer les comptes |
| `GET /market/symbols` | symboles et unités de temps collectés, première et dernière bougie, trous, données périmées |
| `GET /market/assets`, `GET /market/assets/{symbol}` | actifs suivis : nom, devise, dernier prix connu |
| `GET /market/candles?symbol&timeframe&limit&end` | historique OHLCV, ordre chronologique : le format attendu par Lightweight Charts (`ts` à convertir en secondes) |
| `POST /analysis/volatility`, `GET /analysis/results?symbol&kind&limit` | cône de volatilité, avec `confidence`, `reliability` et `explanation` ; résultats passés de l'utilisateur |
| `GET /risk/summary?symbol&timeframe&window` | risque d'un actif : volatilité, drawdown, alertes |
| `GET /alerts?timeframe&window` | alertes en cours sur les actifs : `warning`, `critical` (seul usage du rouge), `stale` |

## 4. Prix en direct : `/ws/prices`

Le cookie de session part avec la poignée de main. Une origine étrangère est
refusée (403), une session absente ou terminée ferme avec le code **4401**.

Messages du client :

```json
{ "type": "subscribe", "symbols": ["BTCEUR", "ETHEUR"] }
{ "type": "unsubscribe", "symbols": ["ETHEUR"] }
```

Messages du serveur :

```json
{ "type": "status", "feed": "live" }
{ "type": "subscriptions", "symbols": ["BTCEUR"] }
{ "type": "price", "symbol": "BTCEUR", "price": 91234.5, "ts": "2026-12-03T18:00:00Z", "source": "binance", "open_24h": 90100.0 }
{ "type": "error", "code": "unknown_symbol", "message": "..." }
```

- `status` à l'ouverture puis à chaque changement ; `unavailable` : le flux du
  fournisseur est coupé, les prix affichés vieillissent (afficher l'état
  « périmé », règle produit 4).
- Au plus un prix par seconde et par symbole. Garder le prix au `ts` le plus
  récent. Variation sur 24 h : `price / open_24h - 1`.
- Codes d'erreur : `invalid_message`, `unknown_symbol`, `too_many_symbols`
  (50 symboles au plus par connexion).
- Sur une fermeture 4401, appeler `GET /users/me` : 200, rouvrir le flux ;
  401, renvoyer vers la connexion. Sur une coupure réseau, se reconnecter avec
  un délai croissant.

## 5. Proposé pour la bêta : gilet pare-balles en paper trading (#174, #211)

**À valider avant de coder.** La bêta ne passe aucun ordre réel (règle
produit 2 : analyse, puis paper trading, puis réel encadré ; MT5 viendra
après). Le trader déclare un capital fictif, ouvre des positions simulées au
prix du marché, et le gilet contrôle chaque position **avant** qu'elle soit
prise.

### 5.1 Le compte simulé

| Route | Rôle |
|---|---|
| `GET /portfolio/account` | capital déclaré, devise, et l'état du jour (ci-dessous) |
| `PUT /portfolio/account` | `{ "capital": 10000 }` ; refusé (409) tant qu'une position est ouverte |

```json
{
  "capital": 10000.0, "currency": "EUR", "equity": 10120.5,
  "realized_pnl": 150.0, "unrealized_pnl": -29.5,
  "today": { "date": "2026-12-19", "trades": 3, "loss_pct": 0.8, "open_positions": 1 }
}
```

- `equity` = capital + gains réalisés + gains latents.
- **La journée** va de minuit à minuit, heure de Paris (testeurs en France).
- **La perte du jour** (`loss_pct`) = perte réalisée par les positions fermées
  aujourd'hui + perte latente des positions ouvertes, en % de l'`equity` au
  début de la journée. Choix prudent : une perte latente compte déjà.

### 5.2 Les règles du trader

Chaque limite a une **valeur** et un **mode** choisi par le trader :
`warn` (avertir) ou `block` (bloquer).

| `kind` | Valeur | Contrôle |
|---|---|---|
| `max_risk_per_trade_pct` | % de l'equity | perte si le stop est touché : `|entrée - stop| × quantité` |
| `max_daily_loss_pct` | % de l'equity du début de journée | perte du jour, après cette position si son stop est touché |
| `max_daily_trades` | nombre | positions ouvertes aujourd'hui, celle-ci comprise |
| `max_open_positions` | nombre | positions ouvertes en même temps, celle-ci comprise |

| Route | Rôle |
|---|---|
| `GET /risk/rules` | règles en vigueur et changements en attente |
| `PUT /risk/rules/{kind}` | `{ "value": 2, "mode": "block" }` |
| `DELETE /risk/rules/{kind}` | retirer une limite |

**Durcir est immédiat, assouplir attend 24 h** (règle produit 6) :
- durcir = baisser la valeur, passer de `warn` à `block`, ajouter une limite ;
- assouplir = monter la valeur, passer de `block` à `warn`, retirer une limite ;
  la réponse donne `effective_at` (dans 24 h) et la règle actuelle reste en
  vigueur jusque-là. Un nouveau changement remplace celui en attente.

```json
[
  { "kind": "max_daily_loss_pct", "value": 2.0, "mode": "block",
    "pending": { "value": 3.0, "mode": "block", "effective_at": "2026-12-20T18:00:00Z" } }
]
```

Sans règle définie, le gilet n'intervient pas. Le front propose des valeurs
de départ (celles de la maquette : 1 % par trade, 3 % par jour, 8 trades).

### 5.3 Le contrôle d'une position : `POST /risk/check`

Le front l'appelle pendant que le trader prépare sa position, pour afficher
le verdict **avant** le clic. Rien n'est ouvert.

```json
{ "symbol": "BTCEUR", "side": "long", "quantity": 0.05, "stop_price": 88000, "target_price": 98000 }
```

```json
{
  "decision": "block",
  "entry_price": 91234.5, "price_ts": "2026-12-19T18:00:00Z",
  "amount_at_risk": 161.7, "risk_pct": 1.6, "reward_risk_ratio": 2.1,
  "violations": [
    { "kind": "max_risk_per_trade_pct", "mode": "block", "limit": 1.0, "value": 1.6,
      "message": "Cette position risque 1,6 % de votre capital, votre limite est 1 %." }
  ]
}
```

- `decision` : `ok` (aucune limite dépassée), `warn` (seulement des limites en
  mode avertir), `block` (au moins une limite en mode bloquer).
- **Sans stop**, le risque n'est pas borné : `max_risk_per_trade_pct` est
  dépassée d'office (`value` à `null`, message explicite).
- `entry_price` : dernier prix du flux en direct. Flux coupé ou prix de plus
  de 60 s : 503, `code` = `price_unavailable` (on ne contrôle pas sur un prix
  périmé).
- Couleurs : `block` en `risk-critical`, `warn` en avertissement (règle
  produit 3).

### 5.4 Les positions simulées

| Route | Rôle |
|---|---|
| `POST /portfolio/positions` | ouvrir : le corps de `/risk/check`, plus `"acknowledge_warnings": true` si le trader a vu les avertissements |
| `GET /portfolio/positions?status=open\|closed&limit` | ses positions, les plus récentes d'abord, avec le gain latent des ouvertes |
| `POST /portfolio/positions/{id}/close` | fermer au prix du moment |

À l'ouverture, le serveur refait le contrôle (le prix a pu bouger) :
- `block` : **409**, `code` = `risk_blocked`, le contrôle complet dans
  `details` ; rien n'est ouvert. Le gilet n'a pas de bouton « passer outre » :
  pour prendre la position, le trader assouplit sa règle, et attend 24 h.
- `warn` sans `acknowledge_warnings` : **409**, `code` = `risk_warning`, le
  contrôle dans `details`. Le front montre les avertissements, puis renvoie la
  demande avec `acknowledge_warnings: true` si le trader confirme.
- sinon : **201**, la position ouverte au prix du moment.

```json
{
  "id": 42, "symbol": "BTCEUR", "side": "long", "quantity": 0.05,
  "entry_price": 91234.5, "stop_price": 88000.0, "target_price": 98000.0,
  "opened_at": "2026-12-19T18:00:01Z", "status": "open",
  "current_price": 91500.0, "pnl": 13.3, "pnl_pct": 0.3,
  "closed_at": null, "exit_price": null
}
```

Pas de clôture automatique au stop ou à l'objectif dans cette première
version : le trader ferme lui-même. Prévu ensuite (le worker surveillera les
prix).

### 5.5 Le journal

`GET /risk/checks?limit` : chaque contrôle fait à l'ouverture d'une position
(décision, limites dépassées, avertissements acceptés ou non), le plus récent
d'abord. Avec `GET /portfolio/positions?status=closed`, c'est le journal des
trades, et la matière de l'analyse du comportement (#197).

### 5.6 Les données de chacun (#211)

- Règles, compte, positions, contrôles et résultats d'analyse appartiennent à
  un utilisateur ; les bougies et les actifs sont communs.
- Chaque route ne lit et n'écrit que les données de l'utilisateur connecté.
  L'identifiant d'une donnée d'un autre utilisateur répond **404**, jamais 403 :
  on ne confirme pas qu'elle existe.
- Supprimer un compte supprime ses données personnelles.

### 5.7 Plus tard (#197, Jules)

- **L'évaluation de position** (score de risque, points positifs et négatifs,
  confiance) et **l'analyse du comportement** (surtrading, revenge trading,
  positions trop grosses) : formats proposés dans #197, à valider par Jules.
  Elles s'ajouteront à la réponse de `/risk/check` et à une route
  `GET /risk/behavior`.

## 6. Le front d'Aurel : chaque appel et sa réponse

Le front de `feat/sprint-frontend-aurel` tourne sur des données simulées
(`useAppStore.ts`). Ses appels réseau, et ce que l'API propose :

| Appel du front | Réponse |
|---|---|
| `GET /dashboard/overview` | Pas de route unique : le front compose avec `GET /market/assets`, `GET /alerts`, `GET /risk/summary`, `GET /portfolio/account` et le WebSocket |
| `GET /markets/{id}/candles?tf=` | `GET /market/candles?symbol=&timeframe=` |
| `POST /portfolio/positions`, `POST /portfolio/positions/{id}/close` | Partie 5.4 (même chemin) |
| `GET /analytics?period=` | Pour la bêta : calculé par le front depuis `GET /portfolio/positions?status=closed` |
| `PUT /settings/risk` (onglet Risque & Limites) | Partie 5.2, une limite à la fois |
| `PUT /user/preferences`, `PUT /settings/{section}` (apparence, unité de temps par défaut), `/settings/tickers-order`, `/markets/{id}/favorite` | **Dans le navigateur** (`localStorage`) pour la bêta : rien à stocker côté serveur |
| `/alerts/{id}/read`, `/alerts/read-all`, `/alerts/active/{id}/dismiss`, `/notifications/*` | Hors bêta. Les alertes de `GET /alerts` sont recalculées à chaque appel : « lu » se garde dans le navigateur |
| `/settings/security/2fa`, `/settings/security/api-keys/*`, `/settings/connections/*` | Hors bêta : pas de 2FA, pas de clé d'API d'exchange (aucun ordre réel) |
| `/education/*` | Hors bêta : contenu statique dans le front si besoin |
| Profil : `username`, `currency`, `timezone`, `avatarColor` | Le compte n'a qu'un e-mail ; devise EUR ; heure de Paris |
| Réglages du risque sans équivalent : `defaultStopLoss`, `autoStopLoss`, `overtradingDetection`, `tradeConfirmation`, `aiRiskSensitivity` | Hors gilet pour la bêta. `tradeConfirmation` est toujours vrai (le clic du trader), `overtradingDetection` viendra avec #197 |

Écarts à corriger côté front pour la bêta :
- **montants en EUR**, pas en USD (les paires suivies sont en euros) ;
- **un seul affichage**, Intermédiaire (#185) ;
- **CSS avec les variables de `tokens.css`**, sans Tailwind (règle du dépôt) ;
- les noms de champs en `snake_case`, ou une conversion à un seul endroit
  (`api/client.ts`).
