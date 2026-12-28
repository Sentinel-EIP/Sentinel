# Contrat front-back

Le contrat entre le front (React) et l'API (FastAPI) : ce que le front peut
appeler, ce qu'il reçoit, et comment réagir aux erreurs. Issue : #182.

- **Partie 1 à 4 : en place.** Les routes existent sur `dev`, avec leurs tests.
- **Partie 5 : en place.** Le gilet pare-balles en paper trading (#174, #211).
- **Partie 6 : ce que le front d'Aurel appelle aujourd'hui**
  (`feat/sprint-frontend-aurel`) et la réponse à chaque appel.
- **Partie 7 : des paires en USDC pour la bêta**, et pourquoi.
- **Partie 8 : MetaTrader 5** (#179), vu par l'application. Les échanges entre le serveur et
  l'Expert Advisor sont dans `PONT-MT5.md`.

## Source de vérité

Les schémas exacts (champs, types, valeurs permises) sont générés par FastAPI
depuis le code :

- `http://localhost:8000/docs` en dev (Swagger). Les routes du gilet y ont des
  exemples prêts à envoyer, pour un capital de 10 000 (menu « Examples ») ;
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
| Prix, quantités, montants | nombres JSON. Montants en **devise de cotation** de l'actif : **USDC** pour la bêta (`BTCUSDC`, `ETHUSDC`, `SOLUSDC`, décision du 20/12 ci-dessous), affiché « $ » (1 USDC ≈ 1 $). |
| Pourcentages | en pourcent : `2.5` veut dire 2,5 % |
| Symbole | `^[A-Z0-9]{2,20}$`, par exemple `BTCUSDC` |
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
{ "error": { "code": "not_found", "message": "Aucune bougie 1h pour ETHUSDC" } }
```

Le front décide d'après le statut HTTP et `code`. `message` est lisible, en
français, mais ne sert pas à la logique.

| Statut | `code` | Quand |
|---|---|---|
| 401 | `unauthorized` | pas de session, session terminée, identifiants faux |
| 403 | `forbidden` | origine refusée, route admin sans être admin |
| 404 | `not_found` | ressource inconnue, **ou qui appartient à un autre utilisateur** |
| 409 | `conflict` | e-mail déjà utilisé, historique trop court pour une analyse, capital pas encore déclaré, capital changé avec une position ouverte, position déjà fermée, stop déjà touché |
| 422 | `validation_error` | paramètres invalides, avec `details` : `[{ "loc": [...], "message": "...", "type": "..." }]` |
| 429 | — | trop de tentatives sur `/auth/*` ou sur le changement de mot de passe (10 par minute et par adresse IP, avec une marge de 10 d’un coup), réponse du proxy |
| 409 | `risk_blocked`, `risk_warning` | refus du gilet, avec le contrôle complet dans `details` (partie 5.4) |
| 503 | `service_unavailable` | service d'analyse injoignable |
| 503 | `price_unavailable` | pas de prix du moment (partie 5.3) |
| 500 | `internal_error` | erreur imprévue, sans détail interne |

## 3. Routes en place

Toutes demandent une session, sauf `/health*`, `/auth/*` et `/bridge/*` (réservé à
l'Expert Advisor de MetaTrader, partie 8). Les routes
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
{ "type": "subscribe", "symbols": ["BTCUSDC", "ETHUSDC"] }
{ "type": "unsubscribe", "symbols": ["ETHUSDC"] }
```

Messages du serveur :

```json
{ "type": "status", "feed": "live" }
{ "type": "subscriptions", "symbols": ["BTCUSDC"] }
{ "type": "price", "symbol": "BTCUSDC", "price": 91234.5, "ts": "2026-12-03T18:00:00Z", "source": "binance", "open_24h": 90100.0 }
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

## 5. Le gilet pare-balles de la bêta, en paper trading (#174, #211)

**Décidé le 20/12**, codé dans #174 et #211. La bêta commence en simulation (décision du
29/11 : simulation pour tous, réel par MT5 quand le pont sera prêt, #179). Le
trader déclare son capital, ouvre des positions simulées au prix du marché, et
le gilet contrôle chaque position **avant** qu'elle soit prise.

**Référence : la maquette du MVP** (dépôt Maquette, PR #43, #44, #58 et #60,
validées par Jules). Les règles ci-dessous reprennent les siennes (ses 3 limites,
modes et valeurs par défaut, risque d'un trade, limites du jour « atteintes »,
garde-fou anti-contournement), pour que le vrai produit se comporte comme la
maquette que les testeurs ont vue. Les écarts voulus sont signalés.

**Un champ inconnu est refusé** (422, avec son nom dans `details`) dans toutes les demandes
de cette partie. Ignoré, un `stopPrice` envoyé à la place de `stop_price` ouvrirait une
position sans stop, sans que personne le voie.

### 5.1 Le compte simulé

| Route | Rôle |
|---|---|
| `GET /portfolio/account` | capital déclaré, devise, et l'état du jour (ci-dessous) |
| `PUT /portfolio/account` | `{ "capital": 10000 }` ; refusé (409) tant qu'une position est ouverte |

```json
{
  "capital": 10000.0, "currency": "USDC", "equity": 10120.5,
  "realized_pnl": 150.0, "unrealized_pnl": -29.5,
  "today": { "date": "2026-12-19", "trades": 3, "loss_pct": 0.8, "open_positions": 1 },
  "week": { "start": "2026-12-14", "loss_pct": 2.1 },
  "pending": null,
  "at_stake": 161.7
}
```

- **Tant que le capital n'est pas déclaré** : `GET /portfolio/account` répond 404,
  contrôler ou ouvrir une position répond 409 (`conflict`). `GET /risk/rules`
  répond quand même, avec les valeurs par défaut.
- **Monter son capital assouplit les limites en %** : avec 10 fois plus de
  capital, une perte de 3 % devient 0,3 %. Une hausse attend donc le minuit
  suivant, comme tout assouplissement, et `pending` dit laquelle et quand
  (`{ "capital": 100000, "effective_at": "2026-12-19T23:00:00Z" }`). Pour la perte de la
  semaine, elle ne compte qu'à partir du lundi suivant (5.2). Exception :
  tant que le trader n'a jamais ouvert de position, elle est immédiate, pour
  corriger une erreur de saisie. Une nouvelle demande remplace celle en attente.
- **Une baisse est toujours immédiate**, et fait monter la perte en %. Si une limite de perte
  est alors touchée, le blocage tient jusqu'à minuit, ou lundi pour la semaine : faire
  confirmer une forte baisse évite qu'un zéro oublié bloque le trader.
- `equity` = capital + gains réalisés + gains latents (affichage seulement).
- `at_stake` : le « montant en jeu » de la maquette (#58) : la perte si tous
  les stops des positions ouvertes étaient touchés, au prix du moment. Sans
  stop, avec un stop ignoré (5.4), ou une fois le stop dépassé, toute la position compte.
- Les gains latents affichés utilisent le **dernier prix connu**, même si le flux
  est coupé (`status` de `/ws/prices` le dit), sinon la dernière clôture d'une heure.
  Ni l'un ni l'autre pour une position ouverte : 503 `price_unavailable`, jamais un gain
  compté pour zéro. Vaut aussi pour `GET` et `PUT /risk/rules`, qui donnent l'état du jour.
- Capital accepté : de 0,01 à 1 milliard (sinon 422).
- Les nombres ne sont pas arrondis (`3.5000000000000004`) : le front arrondit à l'affichage.
- **Les limites se calculent sur le `capital` déclaré**, fixe, comme dans la
  maquette : un gain latent ne doit pas faire monter le risque permis.
- **La journée** va de minuit à minuit, heure de Paris (**décidé le 20/12**).
  Écart voulu avec la maquette, où le fuseau se règle : un fuseau fixe
  supprime d'un coup le contournement par changement de fuseau (maquette #44).
  Le choix du fuseau reviendra plus tard, sans priorité (#319).
- **Trades du jour** (`trades`) : positions prises aujourd'hui. Fermer une
  position ne « rend » pas son trade.
- **Perte du jour** (`loss_pct`) : résultat des positions fermées aujourd'hui
  + perte latente des positions ouvertes, en % du capital (**décidé le
  20/12**). Un gain latent ne compte pas : il peut disparaître, il n'efface
  donc ni une perte déjà réalisée (**précisé le 24/12**), ni la perte latente
  d'une autre position : −400 et +400 en cours font 400 de perte (**précisé le
  25/12**). `unrealized_pnl`, lui, reste la somme de toutes les positions. Écart voulu avec la maquette, qui ne compte que le
  réalisé : sinon on évite la limite en gardant une position perdante ouverte.
- **Perte de la semaine** (`week.loss_pct`, ajoutée le 26/12) : le même calcul, sur les
  positions fermées depuis lundi 0 h, heure de Paris (`week.start`). À montrer au trader à
  côté de sa limite : un blocage de plusieurs jours ne doit pas être une surprise.

### 5.2 Les règles du trader

Chaque limite a une **valeur** et un **mode** choisi par le trader :
`warn` (avertir) ou `block` (bloquer).

| `kind` | Valeur | Mode par défaut | Dépassée quand |
|---|---|---|---|
| `max_risk_per_trade_pct` | % du capital (1) | `warn` | le risque de **cette** position dépasse la limite |
| `max_daily_trades` | nombre (8) | `block` | les trades du jour ont **atteint** la limite (8 sur 8 : le 9e est refusé) |
| `max_daily_loss_pct` | % du capital (3) | `block` | la perte du jour a **atteint** la limite |
| `max_weekly_loss_pct` | % du capital (6) | `block` | la perte de la semaine a **atteint** la limite |
| `max_total_exposure_pct` | % du capital (100) | `block` | la valeur des positions ouvertes, **avec celle-ci**, dépasse la limite |
| `require_stop` | 1 = activé, 0 = arrêté (0) | `block` | cette position n'a pas de stop, ou un stop du mauvais côté du prix |

**Un blocage par la perte du jour tient jusqu'à minuit, celui de la semaine jusqu'au
lundi suivant**, même si la perte repasse ensuite sous la limite (le prix remonte, un
trade gagnant est fermé) : la limite sert à s'arrêter une fois touchée.

**Il est retenu même si personne n'a ouvert Sentinel à ce moment-là** (#354). Exemple :
perte de 320 $ à 14 h, remontée à 200 $ à 14 h 10 ; le trader qui revient à 15 h est
bloqué. Chaque seconde, le serveur vérifie les traders qui ont une position en perte :
- avec les prix du moment seulement. Flux coupé, seule la perte déjà réalisée peut
  déclencher un blocage ; un actif sans prix récent ne compte pas, les autres si. Un actif
  retiré du suivi compte à son dernier prix connu (5.4) ;
- en mode `warn`, rien n'est retenu : l'avertissement suit la perte du moment ;
- une pointe de moins d'une seconde peut passer inaperçue : les prix arrivent une fois
  par seconde.

Le front n'a rien de plus à faire : `blocking` et `blocked_until` de `GET /risk/rules` le
disent.

La perte latente d'une position gardée ouverte compte **chaque jour** et **chaque
semaine**. Si elle atteint la limite à elle seule, le blocage revient après minuit (ou
lundi) tant que la position reste ouverte : le message de la limite le dit.

Ces limites existent toujours, avec leurs valeurs par défaut entre parenthèses
(celles de la maquette, sauf la perte de la semaine, l'exposition totale et le stop
obligatoire, qu'elle n'a pas) ; le trader les règle, dans ces bornes (hors bornes : 422) :

| `kind` | Minimum | Maximum | Pas |
|---|---|---|---|
| `max_risk_per_trade_pct` | 0.5 | 5 | 0.5 |
| `max_daily_trades` | 1 | 30 | 1 |
| `max_daily_loss_pct` | 1 | 10 | 0.5 |
| `max_weekly_loss_pct` | 1 | 20 | 0.5 |
| `max_total_exposure_pct` | 10 | 200 | 10 |
| `require_stop` | 0 | 1 | 1 |

**Perte de la semaine** (`max_weekly_loss_pct`, ajoutée le 26/12) : sans elle, perdre
3 % chaque jour ne bloque que jusqu'à minuit, et fait 15 % en cinq jours. Avec un capital
de 10 000 $ et la limite par défaut, le trader s'arrête à 600 $ de perte depuis lundi.
- La semaine va du lundi 0 h au lundi suivant 0 h, heure de Paris.
- **L'assouplir attend le lundi suivant**, pas minuit : sinon on l'assouplit le soir et on
  continue à perdre le lendemain. La durcir s'applique tout de suite : sous sa perte du
  moment, elle bloque aussitôt jusqu'à lundi. Le front peut prévenir avant, avec
  `week.loss_pct`.
- Rien n'oblige à la garder au-dessus de celle du jour : la première atteinte bloque.
- **Déclarer plus de capital ne l'élargit pas avant lundi** : elle se calcule sur le capital
  du début de la semaine, ou sur le capital en vigueur s'il est plus petit. Sinon, passer de
  10 000 à 20 000 $ le mardi soir ferait tomber une perte de 600 $ de 6 à 3 % dès mercredi.
  `week.loss_pct` et le message en tiennent compte.

**Stop obligatoire** (`require_stop`, ajouté le 26/12) : arrêté par défaut. Le trader
qui l'active s'engage à mettre un stop sur chaque position. Sans lui, une petite
position sans stop passe sans rien dire : 50 $ sur un capital de 10 000 $, c'est
0,5 % en jeu. Dans la violation, `limit` vaut 1 et `value` 0.
- L'activer durcit : tout de suite, dans le mode demandé. L'arrêter assouplit : au
  minuit suivant.
- Arrêté, son mode ne compte pas : passer de `0 / block` à `1 / warn` avertit tout
  de suite, et ne bloque jamais.
- Les positions déjà ouvertes sans stop ne sont pas touchées.

Les autres réglages de la page « Risque » de la maquette (stop par défaut,
stop automatique, alerte de surtrading, confirmation des trades) sont des
préférences d'affichage : ils restent dans le front pour la bêta.

**Risque d'une position** = `|entrée - stop| × quantité`. **Sans stop, avec un
stop égal à l'entrée ou du mauvais côté**, il ne limite aucune perte : toute
la position est à risque (`quantité × entrée`), comme dans la maquette.

**Exposition totale** (ajoutée le 25/12) = `quantité × prix du moment`, additionnée sur
les positions ouvertes et celle à ouvrir. Achats et ventes s'additionnent. Sans
elle, un stop collé au prix rendait le risque presque nul et laissait passer une
position de mille fois le capital. À 100 %, on ne tient pas plus que son capital.
Si le prix fait monter l'exposition au-delà de la limite, rien n'est fermé : seule
une nouvelle position est refusée.

| Route | Rôle |
|---|---|
| `GET /risk/rules` | toutes les limites en vigueur, leur état du jour et les changements en attente |
| `PUT /risk/rules/{kind}` | `{ "value": 2, "mode": "block" }` |

`reached` : la limite **du jour ou de la semaine** est atteinte, quel que soit son mode. `blocking` : elle
l'est en mode `block`, plus aucune position ne s'ouvre avant `blocked_until`. Toujours
`false` pour une limite qui juge chaque position : `/risk/check` le dit. Flux coupé, ces
champs suivent le dernier prix connu et peuvent changer au retour des prix.

**Le garde-fou anti-contournement (décidé le 20/12) : durcir s'applique tout
de suite, assouplir s'applique au minuit suivant** (heure de Paris), blocage
ou non. Pour `max_weekly_loss_pct`, au lundi suivant.
- durcir = baisser un seuil, passer de `warn` à `block`, activer le stop obligatoire ;
- assouplir = monter un seuil, passer de `block` à `warn` ; la réponse donne
  `pending.effective_at`, et la règle en vigueur tient jusque-là. Un nouveau
  changement remplace celui en attente ; revenir à la valeur en vigueur
  l'annule ;
- un changement qui fait les deux (baisser le seuil et passer en `warn`)
  durcit tout de suite ce qui durcit, et met le reste en attente : de 3 %
  `block` à 2 % `warn`, la règle devient 2 % `block` tout de suite, et
  `pending` = 2 % `warn` au minuit suivant. Dans l'autre sens, de 6 % `warn` à
  10 % `block`, elle devient 6 % `block` : avec 7 % de perte, elle bloque aussitôt.

Pourquoi cette règle plutôt que celle de la maquette : la maquette ne diffère
un changement que **pendant un blocage**. Elle laisse un trou, noté par sa
PR #44 : assouplir le matin, puis atteindre la limite l'après-midi. La règle
« assouplir = demain » ferme ce trou, rejoint la règle produit 6 de
CONTRIBUTING (assouplir n'est jamais immédiat), garde le texte de la maquette
(« Changement appliqué demain »), et tient en une phrase. La maquette différait
aussi les baisses pendant un blocage, à cause d'un champ qui appliquait chaque
frappe (taper « 10 » passait par « 1 ») : l'API ne reçoit que la valeur
validée, ce cas n'existe pas.

```json
[
  { "kind": "max_daily_trades", "value": 8, "mode": "block",
    "reached": true, "blocking": true, "blocked_until": "2026-12-19T23:00:00Z",
    "pending": { "value": 10, "mode": "block", "effective_at": "2026-12-19T23:00:00Z" } }
]
```

### 5.3 Le contrôle d'une position : `POST /risk/check`

Le front l'appelle pendant que le trader prépare sa position, pour afficher
le verdict **avant** le clic. Rien n'est ouvert. Le corps de l'ouverture (5.4) est accepté
tel quel : `acknowledge_warnings` et `client_order_id` sont sans effet ici.

```json
{ "symbol": "BTCUSDC", "side": "long", "quantity": 0.05, "stop_price": 88000, "target_price": 98000 }
```

```json
{
  "decision": "block",
  "entry_price": 91234.5, "price_ts": "2026-12-19T18:00:00Z",
  "amount_at_risk": 161.7, "risk_pct": 1.6, "reward_risk_ratio": 2.1, "stop_issue": null,
  "violations": [
    { "kind": "max_risk_per_trade_pct", "mode": "warn", "limit": 1.0, "value": 1.6,
      "unblocks_at": null,
      "message": "Cette position risque 1,62 % de votre capital, votre limite est 1 %." },
    { "kind": "max_daily_trades", "mode": "block", "limit": 8, "value": 8,
      "unblocks_at": "2026-12-19T23:00:00Z",
      "message": "Vous avez pris 8 trades aujourd'hui, votre limite est 8." }
  ]
}
```

- `decision` : `ok` (aucune limite dépassée), `warn` (seulement des limites en
  mode avertir), `block` (au moins une limite en mode bloquer).
- `unblocks_at` (demandé dans #197) : l'heure de déblocage d'une limite du jour (le
  minuit suivant) ou de la semaine (lundi 0 h) en mode `block`. `null` en mode `warn`, et pour
  `max_risk_per_trade_pct`, `max_total_exposure_pct` et `require_stop` : aucune heure ne
  lève ce blocage, il faut réduire la position (ou en fermer une autre, pour
  l'exposition), ou mettre un stop.
- `stop_issue` : `null`, `missing` (pas de stop) ou `wrong_side` (stop égal à
  l'entrée ou du mauvais côté) ; dans les deux derniers cas, `amount_at_risk`
  vaut toute la position.
- `reward_risk_ratio` : gain visé / perte acceptée. `null` sans objectif,
  sans stop valable, ou avec un objectif du mauvais côté de l'entrée.
- `entry_price` : dernier prix du flux en direct. Flux coupé ou prix de plus
  de 60 s : 503, `code` = `price_unavailable` (on ne contrôle pas sur un prix
  périmé). Vaut aussi pour les actifs des positions déjà ouvertes : leur perte
  latente compte dans la perte du jour. Actif non suivi : 404.
- Montant en jeu de 1 000 milliards ou plus : 422 sur `quantity` (il ne tient pas
  en base).
- `quantity` est en **unités de l'actif** (`0.05` = 0,05 BTC), jamais en lots, de
  0,00000001 à 1 million. `stop_price` et `target_price` : de 0,00000001 à 1 milliard.
  Ces montants sont arrondis à 8 décimales **avant** le contrôle, comme en base.
- Couleurs : `block` en `risk-critical`, `warn` en avertissement (règle
  produit 3).

### 5.4 Les positions simulées

| Route | Rôle |
|---|---|
| `POST /portfolio/positions` | ouvrir : le corps de `/risk/check`, plus `"acknowledge_warnings": true` si le trader a vu les avertissements, et un `client_order_id` contre le double clic (ci-dessous) |
| `GET /portfolio/positions?status=open\|closed&limit` | ses positions, les plus récentes d'abord, avec le gain latent des ouvertes |
| `PATCH /portfolio/positions/{id}` | changer ou retirer le stop ou l'objectif d'une position ouverte |
| `POST /portfolio/positions/{id}/close` | fermer au prix du moment |

À l'ouverture, le serveur refait le contrôle (le prix a pu bouger) :
- `block` : **409**, `code` = `risk_blocked`, le contrôle complet dans
  `details` ; rien n'est ouvert. Le gilet n'a pas de bouton « passer outre »
  (maquette : « Ajouter » désactivé, avec la raison). Une limite du jour ou de la semaine
  tient jusqu'à `unblocks_at` ; une limite sur la position elle-même (`unblocks_at` à `null`) se lève en
  réduisant la position ou en lui mettant un stop.
- `warn` sans `acknowledge_warnings` : **409**, `code` = `risk_warning`, le
  contrôle dans `details`. Le front montre les avertissements, puis renvoie la
  demande avec `acknowledge_warnings: true` si le trader confirme
  (maquette : « Prendre quand même »).
- sinon : **201**, la position ouverte au prix du moment.

**Un double clic n'ouvre qu'une position** (#356). Le front choisit un identifiant pour
chaque position à ouvrir et le met dans le corps : `client_order_id`, un UUID (même nom
que dans le contrat v0.2 de Sentinel-Lab).

```json
{ "symbol": "BTCUSDC", "side": "long", "quantity": 0.05, "stop_price": 88000,
  "client_order_id": "c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10" }
```

- **Le même identifiant renvoyé rend la position déjà ouverte** (201), sans nouveau
  contrôle, sans trade de plus et sans ligne de plus au journal. C'est vrai même si elle a
  été fermée depuis, si son stop a changé ou si les prix sont coupés : lire `status`.
- **Côté front** : un identifiant par formulaire, créé à son ouverture
  (`crypto.randomUUID()`, disponible en https et sur localhost). Garder le même tant que la
  position n'est pas ouverte : second clic, coupure réseau, avertissement à confirmer, stop
  corrigé après un refus. En créer un nouveau pour la position suivante.
- Un refus (409) ou une erreur ne consomme pas l'identifiant.
- Le même identifiant avec un autre contenu (actif, sens, quantité, stop ou objectif) : 422
  sur `client_order_id`. Rendre la première position ferait croire au trader qu'il a ouvert
  ce qu'il vient de saisir. `acknowledge_warnings` ne compte pas.
- **Ce 422 veut dire qu'une position a déjà été ouverte** avec cet identifiant. Exemple : la
  réponse s'est perdue, puis le trader a corrigé sa quantité. Relire `/portfolio/positions`
  et la lui montrer, au lieu de lui laisser croire que rien n'est ouvert.
- Sans identifiant, chaque demande ouvre une position : deux clics en ouvrent deux.

**Une sortie n'est jamais bloquée par le gilet** : fermer une position marche
même pendant un blocage (maquette #43). Il faut seulement un prix du moment
(sinon 503 `price_unavailable`). Position déjà fermée : 409. Fermer porte sur toute la
position, sans corps : pas de fermeture partielle dans cette version, et un champ envoyé
(`quantity`, par exemple) est refusé (422).

**Changer le stop ou l'objectif** (`PATCH /portfolio/positions/{id}`), sur une position
ouverte :

```json
{ "stop_price": 1100, "target_price": null }
```

- Un champ **absent** ne change pas, `null` **retire** le niveau. Il en faut au moins un des
  deux. N'envoyer que le niveau modifié : un stop renvoyé tel qu'il est affiché (950,12 pour
  950,126) compte comme un stop éloigné.
- Réponse : **200** et la position, au format ci-dessous. Une valeur déjà en place n'est pas
  un changement : 200 aussi. Position inconnue ou d'un autre trader : 404, déjà fermée : 409.
- Un niveau **ignoré** depuis l'ouverture (du mauvais côté du prix d'entrée) n'est pas en
  place, même si la position l'affiche : le renvoyer tel quel le met vraiment en place.
- Un nouveau niveau se compare au **prix du moment**, pas au prix d'entrée. S'il est déjà
  atteint : 422, car la position se fermerait aussitôt. Un stop peut donc passer au-dessus du
  prix d'entrée d'un achat, pour protéger un gain. Il faut un prix du moment (sinon 503),
  sauf pour retirer un objectif. Éloigner ou retirer un stop demande aussi celui des autres
  positions ouvertes, comme une ouverture.
- **Resserrer ou ajouter un stop, et tout changement d'objectif, sont toujours permis**, même
  pendant un blocage et même si le risque reste au-dessus de la limite.
- **Éloigner ou retirer un stop repasse par le gilet**, car la position peut alors perdre plus :
  risque par trade, stop obligatoire, perte du jour et de la semaine. Ni le nombre de trades
  ni l'exposition : ce n'est pas un nouveau trade. Refus : les mêmes **409** qu'à l'ouverture,
  `risk_blocked`, ou `risk_warning` à confirmer avec `"acknowledge_warnings": true`. Rien ne
  change alors, objectif compris.
- **Un stop déjà touché ne s'éloigne plus et ne se retire plus** : 409 `conflict`. La position
  se ferme dans la seconde ; si son actif est retiré du suivi, c'est au trader de la fermer.
- Dans les `details` de ce refus, le risque se calcule depuis le prix d'entrée, donné dans
  `entry_price` : 0 si le stop protège encore un gain, toute la position s'il est retiré.
  `price_ts` est l'heure du prix du moment.
- Chaque changement garde l'ancienne et la nouvelle valeur (table `position_changes`,
  `PositionModified` du contrat v0.2). Aucune route ne les lit dans cette version, et le
  journal (5.5) ne garde que les ouvertures.

Exemple : achat d'une unité à 1 000 avec un stop à 950, donc 50 en jeu. Le capital est de
10 000, la limite de 1 % par trade (100), en mode avertir. Le prix est monté à 1 200.

| Nouveau stop | Réponse |
|---|---|
| 1 100 | 200 : resserré, il protège un gain de 100 |
| 920 | 200 : éloigné, mais les 80 en jeu restent sous la limite |
| 850 | 409 `risk_warning` : 150 en jeu, soit 1,5 % |
| `null` | 409 `risk_warning` : toute la position est en jeu, soit 10 % |
| 1 250 | 422 : au-dessus du prix, la position se fermerait aussitôt |

**Actif retiré du suivi** (paire arrêtée par la plateforme, changement de devise) : il
n'aura plus de prix en direct. Ses positions se ferment au dernier prix connu, sinon à la
dernière clôture d'une heure, et ce prix sert aussi au calcul de la perte du jour et à un
changement de stop. On ne peut plus en ouvrir (404).

```json
{
  "id": 42, "symbol": "BTCUSDC", "side": "long", "quantity": 0.05,
  "entry_price": 91234.5, "stop_price": 88000.0, "target_price": 98000.0,
  "opened_at": "2026-12-19T18:00:01Z", "status": "open", "mode": "simulation",
  "current_price": 91500.0, "pnl": 13.3, "pnl_pct": 0.3,
  "closed_at": null, "exit_price": null, "close_reason": null
}
```

- `pnl` : latent si la position est ouverte (`null` sans prix connu), réalisé si
  elle est fermée ; `pnl_pct` est en % de la valeur de la position à l'entrée.
- `close_reason` : `manual` (le trader a fermé), `stop_loss` ou `take_profit` (fermeture
  automatique, ci-dessous). `stop_out` est prêt en base (contrat v0.2 de Sentinel-Lab).

- `mode` : toujours `simulation` ici. Les positions MT5 ont leur propre route
  (`GET /mt5/positions`, partie 8.3).
- **Correspondance avec la `Position` du contrat v0.2** de Sentinel-Lab (#138) : mêmes
  noms, sauf `id` ici et `position_id` là-bas. Pour une position **ouverte**, le contrat
  veut `pnl` à `null` (l'API y met le gain latent). Il demande aussi `currency`, que
  l'API donne une seule fois, dans `/portfolio/account`.
- `status` absent : toutes les positions. `limit` : 50 par défaut, de 1 à 500.
- Ordres au marché seulement : pas d'ordre limite dans cette version (la
  maquette ouvre d'ailleurs un ordre limite tout de suite, à l'entrée saisie).
- **Fermeture automatique** : chaque seconde, le serveur ferme les positions simulées dont
  le stop ou l'objectif est atteint. Achat : stop si le prix est inférieur ou égal, objectif
  s'il est supérieur ou égal ; l'inverse pour une vente.
  - `exit_price` est le **prix du moment**, pas celui du stop : si le prix saute de 88 100 à
    87 900, un stop à 88 000 sort à 87 900, comme chez un courtier.
  - La perte compte dans la perte du jour et peut déclencher le blocage (5.2).
  - Prix en direct coupé ou actif retiré du suivi : rien ne se ferme tout seul. Au retour des
    prix, la position se ferme au prix du moment si le niveau est encore dépassé.
  - Un stop ou un objectif placé **à l'ouverture** du mauvais côté du prix d'entrée est ignoré :
    il serait atteint aussitôt. Changé depuis, il a été comparé au prix du moment : il ferme la
    position, même au-delà du prix d'entrée. Un achat à 1 000 dont le stop est remonté à 1 100
    sort donc en gain, avec `close_reason` = `stop_loss`.
  - Une position peut donc se fermer sans action du trader : le front relit
    `/portfolio/positions` régulièrement, et une fermeture à la main peut répondre 409
    (« Position déjà fermée »).
- **Pas de trade passé à noter à la main dans cette version (décidé le
  20/12).** La maquette a « Ajouter une position » pour noter un trade pris
  ailleurs. Écarté pour la bêta : l'analyse du comportement repose sur des
  trades dont Sentinel connaît l'heure et le prix exacts ; un trade saisi à la
  main ne se vérifie pas et fausserait l'analyse. L'historique réel viendra du
  pont MT5 (#179), qui le lit chez le courtier.

### 5.5 Le journal

`GET /risk/checks?limit` : chaque contrôle fait à l'ouverture d'une position
(décision, limites dépassées, avertissements acceptés ou non), le plus récent
d'abord. `limit` : 50 par défaut, de 1 à 500, comme pour les positions. Chaque ligne a
`id`, `created_at`, `symbol`, `side`, `quantity`, `entry_price`, `stop_price`,
`target_price`, `decision`, `amount_at_risk`, `risk_pct` et `violations` (comme en 5.3),
`acknowledged_warnings`, et `position_id` : `null` si la position n'a pas été ouverte.

Avec `GET /portfolio/positions?status=closed`, c'est le journal des
trades, et la matière de l'analyse du comportement (#197).

### 5.6 Les données de chacun (#211)

- Règles, compte, positions, contrôles et résultats d'analyse appartiennent à
  un utilisateur ; les bougies et les actifs sont communs.
- Chaque route ne lit et n'écrit que les données de l'utilisateur connecté.
  L'identifiant d'une donnée d'un autre utilisateur répond **404**, jamais 403 :
  on ne confirme pas qu'elle existe.
- Supprimer un compte supprime ses données personnelles.

### 5.7 L'analyse du comportement : `GET /risk/behavior` (#337)

Les comportements à risque des **7 derniers jours**, l'alerte la plus récente
d'abord. Aucune alerte : `{ "alerts": [] }`. Format validé dans #197.

```json
{
  "alerts": [
    { "kind": "revenge_trading", "severity": "warning", "at": "2026-12-19T18:05:00Z",
      "position_ids": [41, 42],
      "evidence": { "size_ratio": 2.5, "minutes_after_loss": 4.0 },
      "message": "Position de 2,5 fois votre taille habituelle, 4 minutes apres une perte." }
  ]
}
```

| `kind` | Quand | `evidence` | `position_ids` |
|---|---|---|---|
| `revenge_trading` | taille d'au moins 2 fois l'habitude, dans les 15 minutes après une perte | `size_ratio`, `minutes_after_loss` | la position perdante, puis la nouvelle |
| `oversized_position` | la même taille, sans perte juste avant | `size_ratio` | la position |
| `overtrading` | la limite `max_daily_trades` du trader est atteinte **aujourd'hui** | `trades`, `limit` | les trades du jour |

- **Taille** d'une position : sa valeur à l'entrée, `quantité × prix`.
- **Taille habituelle** : la médiane des 20 trades pris avant elle (tout ce qui
  existe à partir de 5). Moins de 5 trades avant : pas d'alerte de taille.
- Une perte est une position **fermée** en perte ; une perte latente n'en est pas une.
- Une position ne donne qu'une alerte de taille : revanche, sinon trop grosse.
- Le surtrading ne porte que sur le jour en cours : les limites des jours passés
  ne sont pas conservées.
- `severity` : `critical` (rouge) seulement pour une limite atteinte en mode
  `block` ; `warning` pour le reste.
- Seuils réglables sur le serveur : `REVENGE_SIZE_RATIO`,
  `REVENGE_WINDOW_MINUTES`, `OVERSIZED_SIZE_RATIO`.

### 5.8 L'évaluation de la position, dans `POST /risk/check` (#336)

La réponse de `/risk/check` (5.3) porte aussi une évaluation, calculée par des
règles fixes. Elle aide à décider, elle ne bloque rien : le verdict reste
`decision`. Format validé dans #197, critères, poids et codes décidés dans #336.

```json
{
  "risk_score": 46, "confidence": null, "reliability": null, "model_version": "eval-0.1",
  "pros": [
    { "code": "has_stop", "message": "Un stop limite la perte" },
    { "code": "stop_outside_noise", "message": "Stop hors du bruit habituel du marche" },
    { "code": "good_reward_risk", "message": "Gain vise de 2,09 fois le risque" }
  ],
  "cons": [
    { "code": "risk_above_limit", "message": "Risque de 1,62 % du capital, pour une limite de 1 %" }
  ]
}
```

(Exemple de 5.3, avec un ATR de 900 et une volatilité de 50 % par an. `amount_at_risk` et
`reward_risk_ratio`, prévus par #197, sont déjà dans la réponse.)

`risk_score` va de 0 (faible) à 100 (fort). C'est la somme de quatre critères :

| Critère | Poids | Calcul |
|---|---|---|
| Risque de la position | 40 | proportionnel : 0 sans risque, 40 dès la limite `max_risk_per_trade_pct` du trader |
| Stop | 25 | 25 sans stop valable, ou avec un stop à moins d'1 ATR du prix ; 0 sinon |
| Gain/risque | 20 | 0 à partir de 2, 20 à 1 ou moins, proportionnel entre les deux ; 20 s'il est inconnu (pas d'objectif) |
| Volatilité du moment | 15 | proportionnel : 15 dès 120 % par an |

| `pros` | Quand | `cons` | Quand |
|---|---|---|---|
| `risk_within_limit` | risque dans la limite du trader | `risk_above_limit` | risque au-dessus |
| `has_stop` | stop du bon côté du prix | `no_stop` | stop absent, égal au prix ou du mauvais côté |
| `stop_outside_noise` | stop à 1 ATR ou plus | `stop_inside_noise` | stop à moins d'1 ATR |
| `good_reward_risk` | gain/risque de 2 ou plus | `poor_reward_risk` | gain/risque sous 1 |
| | | `high_volatility` | volatilité de 80 % par an ou plus (seuil d'avertissement de `/alerts`) |
| | | `near_daily_loss_limit` | 80 % de la limite de perte du jour consommés, ou plus |

- **Sans données de marché suffisantes** (moins de 31 bougies d'une heure, ou des
  bougies périmées) : `risk_score` vaut `null`, et les codes `stop_*_noise` et
  `high_volatility` sont absents. Les autres points restent.
- **ATR** : amplitude moyenne des 14 dernières bougies d'une heure. **Volatilité** :
  celle du cône (`POST /analysis/volatility`), sur les mêmes 500 bougies, calculée
  par le backend pour répondre même si le service ML est arrêté.
- `confidence` et `reliability` : `null` tant que Sentinel-Lab ne les a pas
  mesurées (règle produit 5). Le front ne doit pas afficher de chiffre à la place.
- `near_daily_loss_limit` est un avertissement : il ne compte pas dans le score.
- **Proposé, à confirmer par Jules** (absent de #336) : les seuils de 80 % (perte du jour
  et volatilité), les 15 points dès 120 % par an, les 20 points sans objectif, les bougies
  d'une heure pour l'ATR, et `confidence` à `null`.
- Les 409 de l'ouverture (5.4) gardent le contrôle seul, sans l'évaluation.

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
| `/alerts/{id}/read`, `/alerts/read-all`, `/alerts/active/{id}/dismiss`, `/notifications/*` | Les notifications sont dans le MVP (fiche projet du 1/12). Pour la bêta, le front les **déduit** de l'état renvoyé par l'API (limite atteinte, position ouverte, alertes de `GET /alerts`) ; « lu » se garde dans le navigateur. Pas de centre de notifications côté serveur, ni d'e-mail |
| `/settings/security/2fa`, `/settings/security/api-keys/*`, `/settings/connections/*` | Hors bêta : pas de 2FA, pas de clé d'API d'exchange (aucun ordre réel) |
| `/education/*` | Hors bêta : contenu statique dans le front si besoin |
| Profil : `username`, `currency`, `timezone`, `avatarColor` | Le compte n'a qu'un e-mail ; devise USDC, affichée « $ » (partie 7) ; heure de Paris |
| Réglages du risque sans équivalent : `defaultStopLoss`, `autoStopLoss`, `overtradingDetection`, `tradeConfirmation`, `aiRiskSensitivity` | Hors gilet pour la bêta. `tradeConfirmation` est toujours vrai (le clic du trader), `overtradingDetection` : `GET /risk/behavior` (partie 5.7) |

Écarts à corriger côté front pour la bêta :
- **la devise** : la bêta passe aux paires **USDC**, affichées en « $ »
  (partie 7) : le front et la maquette gardent leurs dollars ;
- **un seul affichage**, Intermédiaire (#185) ;
- **le style** : CLAUDE.md interdit Tailwind et Radix dans les composants ;
  le front d'Aurel et la maquette les utilisent, et la fiche projet du 1/12
  les annonce encore. Demandé à Aurel et Jules de trancher (#320) ;
- les noms de champs en `snake_case`, ou une conversion à un seul endroit
  (`api/client.ts`).

## 7. Décision : des paires en USDC pour la bêta (20/12)

Les prix de la bêta passent de `BTCEUR`, `ETHEUR`, `SOLEUR` à `BTCUSDC`,
`ETHUSDC`, `SOLUSDC`, affichés en « $ ». Avant de stocker la moindre position :
changer ensuite obligerait à convertir les positions et le journal.

| Paire chez Binance (relevé du 20/12) | Volume sur 24 h | Historique depuis | Accessible aux testeurs européens |
|---|---|---|---|
| `BTCUSDC` | 170 M$ | décembre 2018 | oui (USDC est conforme à MiCA) |
| `BTCEUR` (avant le 20/12) | 3 M$ | janvier 2020 | oui |
| `BTCUSDT` | 815 M$ | 2017 | **non** : Binance a retiré les paires USDT de son marché au comptant pour l'Espace économique européen fin mars 2025 (MiCA) |

Les arguments :
- **Des prix plus justes** : 55 fois plus de volume que l'euro. Le prix d'une
  paire peu échangée bouge par à-coups, et c'est sur ce prix que le gilet
  contrôle et que les positions simulées s'ouvrent.
- **Plus d'historique pour l'IA** (Sentinel-Lab) : depuis 2018 au lieu de 2020.
- **Le dollar est la devise du produit** : la maquette et le front affichent
  des dollars, et les marchés de la cible (forex, or, ETF sur MT5 chez Station
  X) se cotent surtout en dollars.
- **Pas l'USDT**, pourtant la plus liquide : un testeur européen ne peut plus
  l'échanger au comptant sur Binance. Le prix de référence doit être celui
  d'une paire que le trader peut réellement prendre.
- Le prix reste celui d'un stablecoin : 1 USDC vaut environ 1 $, pas
  exactement. Le libellé peut dire « USDC » là où la précision compte.

Fait dans #323 : une migration des actifs suivis (et une nouvelle collecte de
l'historique), sans changement de logique.

## 8. MetaTrader 5, vu par l'application (#179)

Le trader relie son MetaTrader à son compte Sentinel par l'Expert Advisor « Sentinel
Bridge ». Ce que l'Expert Advisor et le serveur s'échangent est dans `PONT-MT5.md` : le front
n'appelle jamais `/bridge/*`.

### 8.1 Relier un MetaTrader

| Route | Rôle |
|---|---|
| `POST /mt5/pairing-code` | un code à saisir dans MetaTrader : **201** |
| `GET /mt5/bridge` | l'état du pont et du compte (8.2) |
| `DELETE /mt5/bridge` | déconnecter MetaTrader : **204**, même si rien n'était relié |

```json
{ "code": "K7QF-2M9X", "expires_at": "2027-01-15T14:40:00Z" }
```

- Le code vaut 10 minutes et sert une seule fois. En demander un autre annule le précédent.
- Il n'a ni 0, ni O, ni 1, ni I, ni L. Majuscules, tiret et espaces ne comptent pas.
- Le front affiche le code, puis relit `GET /mt5/bridge` : `paired_at` change quand
  MetaTrader est relié.
- **Un seul MetaTrader par compte.** Le nouveau remplace l'ancien au moment où il utilise le
  code, pas avant : demander un code ne coupe rien.
- Le jeton du pont ne passe jamais par le front.
- Relier et déconnecter vont dans le journal d'actions (`GET /users/me/activity`) :
  `mt5_paired`, `mt5_revoked`.

### 8.2 L'état du compte : `GET /mt5/bridge`

```json
{
  "paired": true, "paired_at": "2027-01-15T14:31:12Z",
  "connected": true, "last_seen_at": "2027-01-15T14:35:07Z", "history_complete": true,
  "orders_enabled": false,
  "account": { "account_type": "demo", "margin_mode": "hedging", "trade_allowed": true,
               "currency": "USD", "balance": 10000.0, "equity": 9985.2 }
}
```

- MetaTrader parle chaque seconde. Le front relit cette route pour suivre le compte en
  direct ; il n'y a pas de message WebSocket pour l'instant.
- `connected` : `false` après plus de 10 secondes sans nouvelles. Afficher « MT5
  déconnecté » ; `account` garde le dernier état connu pendant une journée.
- `history_complete` : `false` pendant les premières secondes, tant que les pertes de la
  semaine ne sont pas toutes arrivées. Il peut le redevenir une seconde ou deux quand une
  position se ferme et que son résultat tarde : aucun ordre n'est alors accepté.
- `orders_enabled` : `false`, l'envoi d'ordres est coupé sur ce serveur (partie 8.6). Ne pas
  montrer le bouton « Envoyer ».
- `account` : `null` si rien n'est relié. Les montants sont dans la devise du compte, qui
  n'est pas forcément le dollar. `balance` : positions fermées seulement ; `equity` : avec
  les gains et pertes en cours.
- **Changer de compte MT5 demande un nouvel appairage.** Relier de nouveau le même compte
  garde son historique : cela ne remet pas la perte du jour à zéro.

### 8.3 Les positions MT5 : `GET /mt5/positions?status=open|closed&limit`

Toutes celles du compte, prises depuis Sentinel ou directement dans MetaTrader, les plus
récentes d'abord. **Elles ne se mélangent jamais aux positions simulées** (partie 5) : ni les
listes, ni le capital, ni les pertes.

```json
[
  { "position_id": 501234567, "broker_symbol": "BTCUSD.m", "symbol": "BTCUSDC",
    "side": "long", "quantity": 0.05, "entry_price": 91234.5,
    "stop_price": 88000.0, "target_price": 98000.0, "from_sentinel": true,
    "status": "open", "opened_at": "2027-01-15T14:02:11Z",
    "current_price": 91230.1, "pnl": -0.22, "currency": "USD",
    "closed_at": null, "exit_price": null, "close_reason": null }
]
```

- `symbol` : l'actif de Sentinel, `null` s'il ne le suit pas (`EURUSD`).
- `quantity` : en unités de l'actif, jamais en lots. Position ouverte : ce qui reste après
  une fermeture partielle. Fermée : tout ce qui a été fermé.
- `current_price` : le prix du **courtier** auquel elle se fermerait (celui de vente pour un
  achat). Il diffère un peu de celui de Binance.
- `pnl` : dans la devise du compte. Latent si elle est ouverte ; fermée, c'est le résultat
  donné par le courtier, frais déduits.
- Un stop déplacé dans MetaTrader apparaît à la seconde suivante. L'ancien est gardé pour
  l'analyse du comportement.
- On ferme et on modifie une position dans MetaTrader, pas depuis Sentinel.

### 8.4 Le gilet sur MT5 : `GET /mt5/limits`

Les **limites sont celles du trader**, réglées une seule fois pour la simulation et pour MT5
(`PUT /risk/rules/{kind}`, partie 5.2). Les **pertes sont comptées à part** : perdre 2 % en
simulation et 2 % sur MT5 n'atteint pas une limite de 3 %.

```json
{
  "capital": 10000.0, "currency": "USD", "history_complete": true,
  "today": { "date": "2027-01-15", "trades": 3, "loss_pct": 0.8, "open_positions": 1 },
  "week": { "start": "2027-01-11", "loss_pct": 2.1 },
  "rules": [ { "kind": "max_daily_loss_pct", "value": 3, "mode": "block", "reached": false,
               "blocking": false, "blocked_until": null, "pending": null } ]
}
```

`rules` a le format de `GET /risk/rules`, avec l'état de MT5. Les règles de calcul sont celles
de la partie 5.2. Ce qui change :

- **`capital` est le solde du compte au début de la journée**, à Paris. Rien à déclarer.
  Perdre ne réduit pas cette base : 300 $ perdus sur 10 000 $ font 3 %, pas 3,09 %. La limite
  de la semaine se calcule sur le solde du lundi.
- **Un dépôt attend le lendemain** (le lundi suivant pour la semaine) : sinon, verser de
  l'argent effacerait une limite touchée. Un retrait compte tout de suite. C'est la règle du
  capital simulé. Un dépôt fait pendant que MetaTrader était fermé attend aussi, si le compte
  perd déjà au premier message du jour : son heure est inconnue.
- **`history_complete` à `false` : une fermeture récente n'est pas encore arrivée.** Les
  pertes affichées sont alors un minimum : le dire dans l'interface (« pertes en cours de
  calcul »). Une limite déjà atteinte par les pertes connues bloque sans attendre la suite.
- **Les prix sont ceux du courtier**, et tous les montants sont dans la devise du compte.
  Marché fermé (le week-end pour l'euro), une position ouverte est comptée au dernier prix
  connu : sinon, l'euro empêcherait de trader le bitcoin tout le week-end.
- **Tous les trades du compte comptent**, même pris directement dans MetaTrader. Une
  fermeture partielle à perte compte tout de suite.
- **Un blocage est retenu à chaque message de MetaTrader**, même si personne n'a ouvert
  Sentinel, et tient jusqu'à minuit (ou lundi). MetaTrader fermé, Sentinel ne voit rien : les
  pertes déjà réalisées sont rattrapées à la reconnexion, une perte passagère non.
- **Relier un autre compte MT5 ne lève pas un blocage.** Ses pertes, elles, se comptent à part.
- **Sentinel ne bloque que les ordres envoyés depuis Sentinel.** Rien n'empêche le trader
  d'en passer un directement dans MetaTrader : le dire dans l'interface.

404 : aucun message reçu depuis une journée. 503 `price_unavailable` : MetaTrader n'a pas
envoyé le prix d'une position ouverte.

### 8.5 Contrôler un ordre : `POST /mt5/check`

Pendant que le trader prépare son ordre. N'envoie rien.

```json
{ "broker_symbol": "BTCUSD.m", "side": "long", "quantity": 0.05,
  "stop_price": 88000, "target_price": 98000 }
```

La réponse est celle de `POST /risk/check` : le contrôle (5.3) et l'évaluation (5.8), en
devise du compte. `entry_price` est le prix du courtier : celui d'achat pour `long`, celui de
vente pour `short`. `quantity` est en unités de l'actif, jamais en lots.

| Statut | `code` | Quand |
|---|---|---|
| 404 | `not_found` | Sentinel ne suit pas cet actif |
| 409 | `mt5_disconnected` | rien de relié, ou plus de 10 secondes sans nouvelles |
| 409 | `mt5_syncing` | les pertes de la semaine ne sont pas encore toutes connues : réessayer |
| 409 | `conflict` | le compte MT5 est vide |
| 503 | `price_unavailable` | le courtier n'a pas de prix de moins de 60 s : marché fermé, ou actif absent de la fenêtre « Observation du marché » |

### 8.6 Envoyer un ordre : `POST /mt5/orders`

**Comptes de démonstration seulement.** L'envoi est coupé par défaut
(`MT5_ORDERS_ENABLED=false`), et aucun réglage ne l'ouvre pour de l'argent réel. Sentinel ne
trade jamais seul : chaque ordre part d'un clic du trader.

```json
{ "broker_symbol": "BTCUSD.m", "side": "long", "quantity": 0.057,
  "stop_price": 88000, "target_price": 98000, "acknowledge_warnings": false,
  "client_order_id": "c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10" }
```

Le serveur refait le contrôle (8.5) au prix du courtier, puis répond **201** et l'ordre.
**Ce 201 ne veut pas dire « exécuté »** : MetaTrader reçoit l'ordre à son message suivant,
donc une à deux secondes plus tard. Relire `GET /mt5/orders/{client_order_id}` chaque seconde
jusqu'à un état final.

```json
{
  "client_order_id": "c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10",
  "broker_symbol": "BTCUSD.m", "symbol": "BTCUSDC", "side": "long", "quantity": 0.057,
  "stop_price": 88000.0, "target_price": 98000.0, "entry_price": 91236.9,
  "status": "filled",
  "created_at": "2027-01-15T14:30:00Z", "expires_at": "2027-01-15T14:30:30Z",
  "position_id": 501234567, "filled_quantity": 0.05, "filled_price": 91240.2,
  "filled_at": "2027-01-15T14:30:02Z",
  "rejected_by": null, "reason": null, "message": null
}
```

| `status` | Sens | Final ? | Ce que l'app affiche |
|---|---|---|---|
| `waiting` | pas encore remis à MetaTrader | non | « Envoi… » |
| `sent` | remis, résultat attendu | non | « Envoyé au courtier… » |
| `filled` | exécuté ; `position_id` se retrouve dans `/mt5/positions` | oui | la position |
| `rejected` | refusé : `rejected_by`, `reason` et parfois `message` | oui | la raison |
| `expired` | jamais remis en 30 secondes : **rien n'est parti** | oui | « Ordre non envoyé », on peut recommencer |
| `unknown` | remis, mais sans réponse 10 secondes après l'expiration | presque | **« Vérifiez dans MetaTrader avant de recommencer »** |

- **`unknown` ne veut dire ni oui ni non.** L'ordre a pu être exécuté. Sentinel ne le renvoie
  jamais. Si la réponse arrive plus tard, l'état devient `filled` ou `rejected`.
- `filled_quantity` peut être **plus petite** que `quantity` : MetaTrader arrondit vers le bas
  au pas du courtier (0,057 devient 0,05, jamais 0,06). `GET /mt5/symbols` donne ce pas.
- `entry_price` est le prix du contrôle, `filled_price` celui du courtier : ils diffèrent
  souvent un peu.
- `reason` : `market_closed`, `invalid_volume`, `insufficient_margin`, `unknown_symbol` ou
  `broker_error` pour le courtier ; `risk_limit`, `real_account`, `too_many_orders`,
  `order_expired` ou `invalid_volume` pour un garde-fou de Sentinel (`rejected_by` vaut alors
  `sentinel`). `risk_limit` : la limite de perte a été touchée entre le clic et l'envoi.

**Un double clic n'envoie qu'un ordre.** `client_order_id` est **obligatoire** : un UUID par
formulaire, comme en simulation (5.4). Le même identifiant rend le même ordre, sans en envoyer
un deuxième ; avec un autre contenu, 422. Un refus (409) ne le consomme pas. Un ordre
`expired`, `rejected` ou `unknown` l'a consommé : prendre un nouvel identifiant pour un nouvel
essai.

Les erreurs de 8.5, plus :

| Statut | `code` | Quand |
|---|---|---|
| 409 | `risk_blocked`, `risk_warning` | comme en simulation (5.4), le contrôle dans `details` |
| 409 | `mt5_order_pending` | un ordre est déjà en cours : un seul à la fois, sinon le gilet jugerait le deuxième sans compter le premier |
| 409 | `mt5_orders_disabled` | l'envoi est coupé sur ce serveur |
| 409 | `mt5_not_demo` | compte réel ou de concours |
| 409 | `mt5_netting` | le compte fusionne les positions d'un même actif |
| 409 | `mt5_trading_off` | le trading algorithmique est coupé dans MetaTrader |
| 422 | `validation_error` | stop ou objectif du mauvais côté du prix : le courtier le refuserait |

**Les autres routes**

- `GET /mt5/orders?limit` : les ordres envoyés depuis Sentinel, les plus récents d'abord.
  `limit` : 50 par défaut, de 1 à 500.
- `GET /mt5/orders/{client_order_id}` : un ordre. **404 : Sentinel ne l'a jamais enregistré,
  rien n'est parti** (utile si la réponse au clic s'est perdue).
- `GET /mt5/symbols` : les actifs que Sentinel suit et que ce courtier propose, avec les
  quantités acceptées, **en unités**, et le dernier prix (`null` s'il manque) :

```json
[ { "broker_symbol": "BTCUSD.m", "symbol": "BTCUSDC", "quantity_min": 0.01,
    "quantity_max": 10.0, "quantity_step": 0.01, "digits": 2,
    "bid": 91230.1, "ask": 91236.9, "price_ts": "2027-01-15T14:30:01Z" } ]
```

**Pas dans cette version** : ordres limites, fermer une position ou déplacer un stop depuis
Sentinel. Tout cela se fait dans MetaTrader, et Sentinel le voit à la seconde suivante.
