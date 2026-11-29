# Contrat front-back

Brouillon (#180), à valider avec le front avant d'écrire les routes du sprint 3
(#176, #177, #178).

## Source de vérité

Le détail des routes (paramètres, schémas, exemples) est généré par FastAPI :

- `http://localhost:8000/docs` : interface Swagger ;
- `http://localhost:8000/openapi.json` : schéma OpenAPI, utilisable pour générer
  les types TypeScript du front (`openapi-typescript`).

Ce document ne fixe que ce qu'OpenAPI ne dit pas : les conventions, les codes
d'erreur et le WebSocket. Il ne recopie pas les schémas.

## Conventions

| Sujet | Règle |
|---|---|
| Format | JSON, `Content-Type: application/json` |
| Authentification | `Authorization: Bearer <access_token>`, obtenu par `POST /auth/login` |
| Durée du jeton | `expires_in` secondes (60 min). Pas de jeton de rafraîchissement : sur un 401, le front renvoie vers la connexion |
| Dates | ISO 8601 en UTC, avec fuseau (`2026-10-01T05:00:00Z`) |
| Prix et volumes | nombres JSON (`float`) |
| Symbole | `^[A-Z0-9]{2,20}$`, par exemple `BTCEUR` |
| Unité de temps | `1m`, `15m`, `1h`, `4h`, `1d` (les analyses n'acceptent que `1h`, `4h`, `1d`) |
| Listes | tableau JSON direct, ordre précisé par la route (bougies : chronologique) |
| Noms de champs | `snake_case` |

## Erreurs

Toute erreur a la même forme :

```json
{ "error": { "code": "not_found", "message": "Aucune bougie 1h pour ETHEUR" } }
```

`message` est lisible mais ne sert pas à la logique du front : le front se base sur
le statut HTTP et `code`.

| Statut | `code` | Quand |
|---|---|---|
| 401 | `unauthorized` | jeton absent, invalide ou expiré ; identifiants faux |
| 403 | `forbidden` | inscription fermée |
| 404 | `not_found` | symbole jamais collecté, ressource inconnue |
| 409 | `conflict` | nom d'utilisateur pris ; historique trop court pour une analyse |
| 422 | `validation_error` | paramètres invalides, avec `details` (voir ci-dessous) |
| 422 | `unprocessable_entity` | données refusées par le service d'analyse |
| 503 | `service_unavailable` | service d'analyse injoignable |
| 500 | `internal_error` | erreur imprévue, sans détail interne |

Les paramètres invalides restent en 422 (comportement standard de FastAPI) :

```json
{
  "error": {
    "code": "validation_error",
    "message": "Requete invalide",
    "details": [{ "loc": ["query", "limit"], "message": "...", "type": "less_than_equal" }]
  }
}
```

## Routes existantes

Toutes demandent un jeton, sauf `/health*` et `/auth/*`.

| Route | Rôle |
|---|---|
| `GET /health`, `GET /health/ready` | sondes (`ready` : 503 si la base ou le ML manque) |
| `POST /auth/register`, `POST /auth/login` | inscription, connexion |
| `GET /users/me`, `GET /users/me/activity` | compte et journal d'actions |
| `GET /market/symbols` | symboles et unités de temps disponibles, avec première et dernière bougie |
| `GET /market/candles?symbol&timeframe&limit&end` | historique OHLCV |
| `POST /analysis/volatility`, `GET /analysis/results` | cône de volatilité, résultats passés |
| `GET /risk/summary?symbol&timeframe&window`, `GET /alerts` | synthèse de risque, alertes en cours |

## À définir pour le sprint 3

Propositions, à discuter.

### Prix actuel (#176)

`GET /market/price?symbol=BTCEUR`

```json
{ "symbol": "BTCEUR", "price": 61234.5, "ts": "2026-10-01T05:00:00Z" }
```

Dernier prix de clôture connu. 404 si le symbole n'a jamais été collecté.

### Prix en direct par WebSocket (#177)

`GET /ws/prices`. Un navigateur ne peut pas ajouter d'en-tête `Authorization` à
un WebSocket : le jeton part dans le premier message.

Messages du client :

```json
{ "type": "auth", "token": "<access_token>" }
{ "type": "subscribe", "symbols": ["BTCEUR", "ETHEUR"] }
{ "type": "unsubscribe", "symbols": ["ETHEUR"] }
```

Messages du serveur :

```json
{ "type": "price", "symbol": "BTCEUR", "price": 61234.5, "ts": "2026-10-01T05:00:00Z" }
{ "type": "error", "code": "not_found", "message": "Symbole inconnu : XYZEUR" }
```

Mêmes `code` que l'API HTTP. Sans `auth` valide dans les 5 secondes, le serveur
ferme avec le code 4401. Le front se reconnecte en cas de coupure.

### Données absentes ou incomplètes (#178)

- jamais collecté : 404 ;
- trop peu de bougies pour un calcul : 409, avec le nombre trouvé dans `message` ;
- données en retard : la réponse reste 200 et `GET /alerts` signale un niveau
  `stale`.

## Questions pour le front

1. Les types TypeScript générés depuis `openapi.json` vous conviennent-ils, ou
   préférez-vous les écrire à la main ?
2. Le WebSocket : un message par prix, ou des bougies `1m` complètes ?
3. `snake_case` dans le JSON : OK, ou faut-il passer en `camelCase` ?
4. Le format OHLCV de `GET /market/candles` suffit-il pour Lightweight Charts
   (#36, #53) ?
