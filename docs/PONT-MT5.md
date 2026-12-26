# Schéma de communication backend ↔ Expert Advisor MT5

Comment le serveur Sentinel et l'Expert Advisor (EA) « Sentinel Bridge » se parlent.
Issue : #179. EA minimal : #164. **Rien de ce document n'est encore codé.**

- **Décidé** : les réponses de Jules du 25/12 dans #179, et la fiche projet.
- **Noms de champs** : ceux du contrat v0.2 (`contracts/trading.py`, Sentinel-Lab#6,
  encore en relecture). Les champs propres au pont portent le signe †.
- **À confirmer par Jules** : la partie 9.

## 1. Principes

- **L'EA appelle, le serveur répond.** HTTPS avec `WebRequest`, un seul appel par
  cycle d'**une seconde** : l'état part dans la requête, les demandes d'ordre
  reviennent dans la réponse. Le serveur ne joint jamais la machine du trader.
- **Aucun ordre sans le clic du trader.** Rien de ce que l'EA envoie ne crée un ordre.
- **Aucun identifiant de courtier ne quitte la machine du trader.**
- **Un ordre n'est remis qu'une fois.** Dans le doute, on demande au trader de
  regarder dans MT5 : renvoyer à l'aveugle pourrait ouvrir deux positions.
- **Ordres au marché seulement**, avec stop et objectif (pas de `limit` ni de `stop`
  pendant la bêta, même si le contrat v0.2 les prévoit).

## 2. Conventions

| Sujet | Règle |
|---|---|
| Adresses | `https://<serveur>/api/bridge/...`, à autoriser dans la liste WebRequest de MT5 (sinon erreur 4014) |
| Corps | JSON en UTF-8, 256 Ko au plus, taille comptée en **octets** |
| Connexion | le serveur répond avec `Connection: close` (sinon erreur 1003 côté MQL5) |
| Authentification | `Authorization: Bearer <jeton>`, jamais dans l'URL ; ni cookie, ni en-tête `Origin` |
| Version | `protocol_version`† dans chaque corps, `1` pour ce document |
| Dates | ISO 8601 en UTC. MT5 donne l'heure **du courtier** : l'EA la convertit avec l'écart `TimeTradeServer() - TimeGMT()` |
| Identifiants | `order_id` et `position_id` sont les tickets MT5 : entiers de 64 bits, `BIGINT` en base |
| Quantités | `quantity` est en **lots** entre l'EA et le serveur, en unités de l'actif partout ailleurs (partie 6) |

## 3. Appairage

1. Dans l'app, le trader clique « Connecter MT5 ». Le serveur crée un code à usage
   unique, valable 10 minutes.
2. Le trader saisit ce code dans les paramètres de l'EA, qui l'échange :

`POST /bridge/pair`, sans jeton :

```json
{ "protocol_version": 1, "code": "K7QF-2M9X" }
```

```json
{ "token": "<jeton>", "poll_interval_ms": 1000 }
```

3. L'EA garde le jeton dans un fichier de son dossier `MQL5/Files`. Le serveur n'en
   garde que l'empreinte, comme pour les invitations.

- Un seul pont actif par compte Sentinel : un nouvel appairage révoque l'ancien. Le
  trader peut aussi le révoquer depuis l'app.
- Le jeton n'ouvre que `/bridge/sync`, pour ce compte seulement.
- Code faux, expiré ou déjà utilisé : 401, le même message dans les trois cas. La route
  a la même limite de débit que la connexion (10 par minute et par adresse).

## 4. Le cycle : `POST /bridge/sync`

### Ce que l'EA envoie

```json
{
  "protocol_version": 1,
  "instance_id": "9f2c41d07ab3",
  "account": {
    "mode": "real", "currency": "USD", "balance": 10000.0, "equity": 9985.2,
    "ts": "2027-01-15T14:30:01Z",
    "account_type": "demo", "margin_mode": "hedging", "trade_allowed": true
  },
  "positions": [
    { "position_id": 501234567, "symbol": "BTCUSD", "broker_symbol": "BTCUSD.m",
      "side": "long", "quantity": 0.05, "mode": "real", "entry_price": 91234.5,
      "opened_at": "2027-01-15T14:02:11Z", "stop_price": 88000.0, "target_price": 98000.0,
      "closed_at": null, "exit_price": null, "close_reason": null, "pnl": null,
      "currency": "USD", "from_sentinel": true }
  ],
  "closed_positions": [],
  "quotes": [
    { "broker_symbol": "BTCUSD.m", "bid": 91230.1, "ask": 91236.9, "ts": "2027-01-15T14:30:01Z" }
  ],
  "symbols": null,
  "results": []
}
```

| Champ | Contenu |
|---|---|
| `instance_id`† | tiré au hasard au démarrage de l'EA : repère deux EA lancés avec le même jeton |
| `account` | `AccountState` du contrat, plus `account_type`† (`demo`, `real`, `contest`), `margin_mode`† (`hedging`, `netting`) et `trade_allowed`† (trading automatique autorisé dans MT5) |
| `positions` | **toutes** les positions ouvertes du compte (`Position` du contrat), même celles prises hors de Sentinel : le gilet a besoin de l'exposition totale. `from_sentinel`† : numéro magique de Sentinel |
| `closed_positions`† | les positions fermées depuis `closed_since` (réponse précédente). Sans elles, la perte du jour serait fausse |
| `quotes`† | prix des actifs suivis par Sentinel chez ce courtier |
| `symbols`† | au premier cycle et quand la liste change, `null` sinon (partie 6) |
| `results`† | résultats d'ordres pas encore confirmés par le serveur (partie 5) |

Le serveur repère lui-même un stop ou un objectif modifié (`PositionModified`), en
comparant deux états successifs.

### Ce que le serveur répond

```json
{
  "server_time": "2027-01-15T14:30:01Z",
  "poll_interval_ms": 1000,
  "closed_since": "2027-01-14T23:00:00Z",
  "send_symbols": false,
  "acked_results": [],
  "orders": [
    { "client_order_id": "S-1042", "symbol": "BTCUSD", "broker_symbol": "BTCUSD.m",
      "side": "long", "type": "market", "quantity": 0.05, "price": null,
      "stop_price": 88000.0, "target_price": 98000.0, "mode": "real",
      "created_at": "2027-01-15T14:30:00Z", "expires_at": "2027-01-15T14:30:30Z" }
  ]
}
```

- `orders` : des `OrderRequest` du contrat, plus `expires_at`†. Vide presque toujours.
- `client_order_id` : 20 caractères au plus. L'EA le met dans le commentaire de l'ordre
  MT5, limité à 31 caractères. C'est un identifiant court **choisi par le serveur**, à ne
  pas confondre avec celui que le front envoie au serveur contre le double clic
  (`docs/API.md` 5.4) : un UUID fait 36 caractères et ne tiendrait pas dans ce commentaire.
  Le serveur garde la correspondance entre les deux.
- `closed_since`† : le serveur le fait avancer une fois les fermetures enregistrées. Une
  position envoyée deux fois n'est comptée qu'une fois (`position_id`).

### Signal de vie

Chaque cycle met à jour l'heure du dernier contact. Après plus de **10 secondes** sans
nouvelles, l'app affiche « MT5 déconnecté » et ne propose plus d'envoyer d'ordre.

## 5. Un ordre, du clic à l'exécution

1. Le trader prépare la position ; Sentinel la contrôle et l'évalue (`/risk/check`).
2. Il confirme. **Le serveur refait le contrôle du gilet**, avec les positions, la perte
   du jour et le prix **du courtier**. `block` : rien ne part.
3. Le serveur enregistre la demande, avec une expiration de 30 secondes, et la remet au
   cycle suivant. Il ne la remet jamais une deuxième fois.
4. L'EA vérifie ses propres garde-fous, dans cet ordre :
   - identifiant jamais vu (les identifiants traités sont gardés dans un fichier) ;
   - demande pas expirée : durée restante = `expires_at - server_time`, décomptée avec
     `GetTickCount64()`, car l'horloge du PC peut être fausse ;
   - **compte démo**, tant que le compte réel est coupé ;
   - lot maximum ;
   - **5 ordres par minute** au plus.
5. Il écrit l'identifiant dans son fichier, **puis** envoie l'ordre au courtier.
6. Il met le résultat dans `results` à chaque cycle, jusqu'à le voir dans
   `acked_results`.

```json
{ "client_order_id": "S-1042", "status": "filled",
  "order_id": 700112233, "position_id": 501234567, "price": 91236.9, "quantity": 0.05,
  "ts": "2027-01-15T14:30:02Z",
  "rejected_by": null, "reason": null, "message": null, "retcode": 10009 }
```

- `status` : `filled` ou `rejected` (contrat). Refusé : `order_id`, `position_id`, `price`
  et `quantity` sont `null`.
- `rejected_by` : `broker` si le courtier a refusé, `sentinel` si un garde-fou de l'EA a
  refusé.
- `reason`, pour un refus du courtier, d'après le code retour de MT5 (`retcode`†) :

| `retcode` | `reason` |
|---|---|
| 10018 | `market_closed` |
| 10014 | `invalid_volume` |
| 10019 | `insufficient_margin` |
| actif inconnu | `unknown_symbol` |
| tout autre refus | `broker_error`, avec le texte de MT5 dans `message` |

**Quand le résultat n'arrive pas.** À l'expiration, plus 10 secondes de marge, le serveur
passe la demande en « état inconnu » (état interne, hors contrat) et l'app écrit :
« Vérifiez dans MT5 avant de recommencer ». Un résultat qui arrive plus tard est accepté
et corrige l'état. Si l'EA redémarre avec un identifiant noté mais sans résultat, il
cherche ce commentaire dans les positions et l'historique, et ne renvoie jamais l'ordre.

**Journal.** Chaque étape va dans `audit_logs` : la demande, le contrôle affiché, la
confirmation, la remise à l'EA, la réponse du courtier.

**Coupures.** Côté serveur, un réglage coupe l'envoi d'ordres sans arrêter la remontée de
l'état. Un deuxième, séparé, refuse les comptes réels : il reste fermé jusqu'à l'avis
juridique. L'EA refuse lui aussi tout compte qui n'est pas démo.

## 6. Actifs et lots

`symbols` donne, pour chaque actif du courtier :

```json
{ "broker_symbol": "BTCUSD.m", "contract_size": 1.0,
  "volume_min": 0.01, "volume_max": 10.0, "volume_step": 0.01, "digits": 2 }
```

- **Le serveur fait la conversion** : `lots = quantité / contract_size`. L'EA ne calcule
  rien, il ne voit que des lots ; le trader et le gilet ne voient que des unités.
- Le nombre de lots est arrondi **vers le bas** au `volume_step` : arrondir vers le haut
  dépasserait le risque accepté. Sous `volume_min`, le serveur refuse avant l'envoi.
- Le serveur relie `broker_symbol` au `symbol` de Sentinel. Un actif sans
  correspondance compte dans l'exposition, mais on ne peut pas le trader depuis Sentinel.
- **Le prix de Binance ne sert pas à contrôler un ordre réel.** Le courtier cote souvent en
  USD, avec son propre écart : un stop valable sur Binance peut être du mauvais côté chez
  lui. Sans `quotes` récents pour l'actif, pas d'ordre.

## 7. Erreurs

Même forme que le reste de l'API (`API.md`, partie 2).

| Statut | Quand | Ce que fait l'EA |
|---|---|---|
| 401 | jeton inconnu ou révoqué | s'arrête et demande un nouvel appairage |
| 409 | un autre EA utilise déjà ce jeton (`instance_id` différent, vu depuis moins de 10 s) | s'arrête et l'affiche |
| 413, 422 | corps trop gros ou invalide | l'écrit dans le journal de MT5, continue |
| 426 | `protocol_version` trop ancienne | s'arrête : « mettez à jour le pont » |
| 429, 5xx, pas de réponse | surcharge, redémarrage, coupure | réessaie après 1, 2, 4… 30 s au plus |

Après une coupure, l'EA renvoie l'état du moment et les résultats non confirmés, pas les
cycles manqués.

## 8. Côté serveur

- L'état du moment vit dans Redis, avec une durée de vie. PostgreSQL ne reçoit que les
  changements : ouverture, fermeture, stop modifié, ordre.
- `WebRequest` bloque l'EA pendant l'appel : la réponse doit rester sous 200 ms, donc
  aucun appel extérieur dans `/bridge/sync`.
- nginx : `Connection: close` et la limite de 256 Ko sur `/api/bridge/`, la limite de
  débit sur `/api/bridge/pair`.
- Les routes de l'app (créer le code, lire l'état, révoquer) et le message d'état du
  WebSocket s'ajouteront à `API.md` en même temps que le code.

## 9. À confirmer par Jules

1. **Lots ou unités ?** Proposé : des lots entre l'EA et le serveur, convertis par le
   serveur (partie 6). C'était la question ouverte de Sentinel-Lab#6.
2. **Fermer ou modifier une position depuis Sentinel ?** Tes réponses ne parlent que
   d'ouvrir. Ici, le trader ferme et modifie dans MT5, et Sentinel le voit au cycle
   suivant. Le prototype avait `CLOSE` : faut-il le garder pour la bêta ?
3. **Comptes `netting`** : un ordre inverse y réduit la position au lieu d'en ouvrir une.
   Proposé : comptes `hedging` seulement pour les ordres pendant la bêta, remontée de
   l'état pour les deux.
4. **`mode` d'un compte démo MT5** : le contrat n'a que `simulation` et `real`. Ici, `real`
   veut dire « passe par MT5 », et `account_type` dit si l'argent est réel.
5. **Lot maximum** dans l'EA : garder les 0,10 du prototype ?
6. **`rejected_by` = `sentinel` pour un garde-fou de l'EA** : le contrat le réserve au
   gilet et n'a pas de `reason` adaptée (trop d'ordres, compte réel, demande expirée).
   Ajouter une valeur au contrat, ou utiliser `broker_error` ?
7. **Jeton dans `MQL5/Files` sur Mac** : à tester avec Manu.
