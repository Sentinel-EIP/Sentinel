# Schéma de communication backend ↔ Expert Advisor MT5

Comment le serveur Sentinel et l'Expert Advisor (EA) « Sentinel Bridge » se parlent.
Issue : #179. EA minimal : #164.

- **Décidé** : les réponses de Jules du 25/12 et du 27/12 dans #179, et la fiche projet.
- **Noms de champs** : ceux du contrat v0.2 (`contracts/trading.py`, Sentinel-Lab#6,
  encore en relecture). Les champs propres au pont portent le signe †.
- **À confirmer par Jules** : la partie 9. En attendant sa réponse, le serveur est codé avec
  la solution proposée pour chaque question.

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
| Identifiants | entiers de 64 bits, `BIGINT` en base. `position_id` est `POSITION_IDENTIFIER`, **pas** `POSITION_TICKET` : le ticket peut changer pendant la vie de la position, l'identifiant jamais. C'est aussi la valeur de `DEAL_POSITION_ID` |
| Quantités | `quantity` est **toujours en unités de l'actif de base** (0.05 = 0,05 BTC), comme dans le contrat. Seul l'EA connaît les lots, et c'est lui qui convertit (partie 6) |
| Champs | tous obligatoires, `null` compris. MT5 écrit `0` pour « pas de stop » : l'EA envoie `null`. Un champ manquant ou inconnu est refusé (422) : une faute de frappe dans un nom se voit tout de suite, au lieu d'un stop ignoré en silence |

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
    "account_ref": "5b1c0e…", "account_type": "demo", "margin_mode": "hedging",
    "trade_allowed": true
  },
  "closed_since": "2027-01-10T23:00:00Z",
  "positions": [
    { "position_id": 501234567, "symbol": "BTCUSD", "broker_symbol": "BTCUSD.m",
      "side": "long", "quantity": 0.05, "mode": "real", "entry_price": 91234.5,
      "opened_at": "2027-01-15T14:02:11Z", "stop_price": 88000.0, "target_price": 98000.0,
      "closed_at": null, "exit_price": null, "close_reason": null, "pnl": null,
      "currency": "USD", "from_sentinel": true }
  ],
  "closed_positions": [],
  "quotes": [
    { "broker_symbol": "BTCUSD.m", "bid": 91230.1, "ask": 91236.9, "account_rate": 1.0,
      "ts": "2027-01-15T14:30:01Z" }
  ],
  "symbols": null,
  "results": []
}
```

| Champ | Contenu |
|---|---|
| `instance_id`† | tiré au hasard au démarrage de l'EA : repère deux EA lancés avec le même jeton |
| `account` | `AccountState` du contrat, plus `account_type`† (`demo`, `real`, `contest`), `margin_mode`† (`hedging`, ou `netting` pour les deux autres modes de MT5), `trade_allowed`† (trading automatique autorisé dans MT5) et `account_ref`† |
| `account.account_ref`† | empreinte SHA-256 de « numéro de compte + serveur du courtier », 64 caractères hexadécimaux. Le numéro ne quitte pas la machine, mais le serveur voit que le compte a changé : mélanger les pertes de deux comptes rendrait le gilet faux |
| `positions` | **toutes** les positions ouvertes du compte, 300 au plus (`Position` du contrat), même celles prises hors de Sentinel : le gilet a besoin de l'exposition totale. `from_sentinel`† : numéro magique de Sentinel. `symbol` : le serveur ne s'y fie pas, il part de `broker_symbol` |
| `closed_since`† | la valeur reçue dans la réponse précédente, `null` au premier cycle. Elle dit depuis quand `closed_positions` est complet : sans elle, « aucune fermeture » et « pas encore demandé » se ressemblent |
| `closed_positions`† | les fermetures depuis `closed_since`, les plus anciennes d'abord, **100 au plus** (le reste suit aux cycles suivants). Une fermeture déjà acceptée (réponse 200) n'est pas renvoyée, sauf si `closed_since` recule. Sans elles, la perte du jour serait fausse |
| `closed_positions[].close_id`† | `DEAL_TICKET` de la fermeture. Tous les types de sortie comptent : `DEAL_ENTRY_OUT`, `DEAL_ENTRY_INOUT` (retournement) et `DEAL_ENTRY_OUT_BY` (position fermée par une position opposée). **Une fermeture partielle est une entrée à elle seule**, avec la quantité fermée et son `pnl` ; la position reste dans `positions` avec la quantité restante |
| `quotes`† | prix des actifs de la fenêtre « Observation du marché » de MT5, **ceux des positions ouvertes d'abord** : 200 en tout. Le serveur ignore un prix nul (actif sans cotation depuis le démarrage), sans refuser le message |
| `broker_symbol` | le nom exact chez le courtier, 64 caractères au plus : `EURUSD+`, `S&P500`, `Volatility 75 Index`… |
| `quotes[].account_rate`† | ce que vaut, dans la devise du compte, 1 unité de la devise de cotation : `1.0` pour BTCUSD sur un compte en dollars, environ `0.92` sur un compte en euros. Sans lui, la perte serait comptée dans la mauvaise devise. `OrderCalcProfit` rend sa valeur « in the account currency » |
| `symbols`† | au premier cycle et quand la liste change, `null` sinon (partie 6) |
| `results`† | résultats d'ordres pas encore confirmés par le serveur (partie 5) |

Une fermeture, ici partielle (0,02 sur 0,05 BTC), dans `closed_positions` :

```json
{ "close_id": 700998877, "position_id": 501234567, "symbol": "BTCUSD",
  "broker_symbol": "BTCUSD.m", "side": "long", "quantity": 0.02, "mode": "real",
  "entry_price": 91234.5, "opened_at": "2027-01-15T14:02:11Z", "stop_price": 88000.0,
  "target_price": 98000.0, "closed_at": "2027-01-15T14:29:58Z", "exit_price": 90100.0,
  "close_reason": "manual", "pnl": -22.9, "currency": "USD", "from_sentinel": true }
```

`pnl` est en devise du compte, frais déduits (contrat) : `DEAL_PROFIT + DEAL_SWAP +
DEAL_COMMISSION + DEAL_FEE`, avec la part de commission payée à l'ouverture.

Le serveur repère lui-même un stop ou un objectif modifié (`PositionModified`), en
comparant deux états successifs.

### Ce que le serveur répond

```json
{
  "server_time": "2027-01-15T14:30:01Z",
  "poll_interval_ms": 1000,
  "closed_since": "2027-01-10T23:00:00Z",
  "send_symbols": false,
  "acked_results": [],
  "orders": [
    { "client_order_id": "S-7QF2M9XKR4TD", "symbol": "BTCUSDC", "broker_symbol": "BTCUSD.m",
      "side": "long", "type": "market", "quantity": 0.05, "price": null,
      "stop_price": 88000.0, "target_price": 98000.0, "mode": "real",
      "created_at": "2027-01-15T14:30:00Z", "expires_at": "2027-01-15T14:30:30Z" }
  ]
}
```

- `orders` : des `OrderRequest` du contrat, plus `expires_at`†. Vide presque toujours. `symbol`
  est le nom de l'actif dans Sentinel ; l'EA envoie l'ordre sur `broker_symbol`.
- `client_order_id` : 20 caractères au plus. L'EA le met dans le commentaire de l'ordre
  MT5 (31 caractères utilisables, à vérifier par Jules : la documentation ne donne pas la
  limite). C'est un identifiant court **choisi par le serveur**, à ne pas confondre avec
  celui que le front envoie au serveur contre le double clic (`docs/API.md` 5.4) : un UUID
  fait 36 caractères et ne tiendrait pas dans ce commentaire. Le serveur garde la
  correspondance entre les deux. Il est tiré au hasard : un simple numéro (`S-42`)
  reviendrait après une remise à zéro de la base, et l'EA l'ignorerait comme déjà traité.
- `closed_since`† : au premier cycle, le lundi à minuit (heure de Paris), pour la limite de
  perte de la semaine. Le serveur le fait ensuite avancer, en gardant 5 minutes de marge :
  une fermeture envoyée deux fois n'est comptée qu'une fois (`close_id`). Il **peut
  reculer** : si une position a disparu sans sa fermeture, le serveur redemande tout depuis
  l'ouverture de cette position. L'EA renvoie alors aussi les fermetures déjà acceptées, et
  relit l'historique de MT5 (`HistorySelect`) à chaque cycle, sans se fier à une copie.
- Une date dans le futur est refusée (422) : MT5 donne l'heure du courtier, souvent en
  avance de deux ou trois heures. Oublier de la convertir rangerait les pertes du soir dans
  la journée du lendemain.
- Une position n'est fermée pour Sentinel que si ses fermetures couvrent **toute** la quantité
  ouverte. Tant qu'il en manque une, même partielle, aucun ordre n'est accepté : la perte
  n'est pas encore connue.
- **L'EA lit l'historique d'abord, les positions ensuite.** Dans l'autre ordre, une position
  fermée entre les deux lectures apparaît ouverte et fermée à la fois. Le serveur attend alors
  le message suivant.
- L'EA attend que MT5 ait chargé ses positions et son historique avant le premier envoi.
- `send_symbols`† : `true`, le serveur n'a pas (ou plus) la liste des actifs.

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

   Puis il convertit la quantité en lots (partie 6).
5. Il écrit l'identifiant dans son fichier, **puis** envoie l'ordre au courtier.
6. Il met le résultat dans `results` à chaque cycle, jusqu'à le voir dans
   `acked_results`.

```json
{ "client_order_id": "S-7QF2M9XKR4TD", "status": "filled",
  "order_id": 700112233, "position_id": 501234567, "price": 91236.9, "quantity": 0.05,
  "ts": "2027-01-15T14:30:02Z",
  "rejected_by": null, "reason": null, "message": null, "retcode": 10009 }
```

- `quantity` : la quantité **réellement exécutée**, en unités. Si l'arrondi au pas du
  courtier l'a changée, c'est celle-là que le serveur enregistre.
- Le résultat et la position qu'il a ouverte partent dans le même cycle.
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

- `reason`, pour un garde-fou de l'EA : `real_account`†, `too_many_orders`†,
  `order_expired`†, ou `invalid_volume` au-dessus du lot maximum. **À ajouter au contrat**
  (partie 9, question 6).

**Ne jamais deviner un résultat.** La documentation de MQL5 le dit : `OrderSend()` qui rend
`true` « is not a sign of successful execution of a trade operation ». L'EA lit donc `retcode` :

| `retcode` | Ce que répond l'EA |
|---|---|
| 10009 (`DONE`), 10010 (`DONE_PARTIAL`) | `filled`, avec la quantité et le prix de l'exécution (`DEAL_VOLUME`, `DEAL_PRICE`) et son `DEAL_POSITION_ID`. **Numéro d'exécution (`deal`) à 0 : ligne suivante.** La documentation prévient que le serveur ne le remplit que s'il le connaît déjà |
| 10008 (`PLACED`), 10012 (`TIMEOUT`), 10031 (`CONNECTION`), ou aucun code | **rien pour l'instant** : l'ordre a pu partir. Il cherche le commentaire dans les positions et l'historique à chaque cycle, et ne répond que s'il le trouve |
| un refus clair (tableau ci-dessus) | `rejected` |

Répondre `rejected` sur un délai dépassé serait dangereux : le trader recommencerait, et aurait
peut-être deux positions.

**Quand le résultat n'arrive pas.** À l'expiration, plus 10 secondes de marge, le serveur
passe la demande en « état inconnu » (état interne, hors contrat) et l'app écrit :
« Vérifiez dans MT5 avant de recommencer ». Un résultat qui arrive plus tard est accepté
et corrige l'état. Si l'EA redémarre avec un identifiant noté mais sans résultat, il
cherche ce commentaire dans les positions et l'historique, et ne renvoie jamais l'ordre.

**Journal.** Chaque étape va dans `audit_logs` : la demande, le contrôle affiché, la
confirmation, la remise à l'EA, la réponse du courtier.

**Coupures.** Côté serveur, un réglage coupe l'envoi d'ordres sans arrêter la remontée de
l'état ; il est **coupé par défaut**. Tout compte qui n'est pas démo est refusé, et **aucun
réglage ne l'autorise** : l'ouvrir après l'avis juridique demandera une PR relue. L'EA
refuse lui aussi tout compte qui n'est pas démo.

## 6. Actifs et lots

**C'est l'EA qui convertit** (décision de Jules du 27/12, #179). Le serveur, le contrat, le
gilet et le trader ne comptent qu'en unités de l'actif de base.

| Sens | Calcul de l'EA |
|---|---|
| Envoyer un ordre | `lots = quantity / SYMBOL_TRADE_CONTRACT_SIZE`, arrondi **vers le bas** au `SYMBOL_VOLUME_STEP`, entre `SYMBOL_VOLUME_MIN` et `SYMBOL_VOLUME_MAX` |
| Remonter une position, une fermeture ou un résultat | `quantity = lots × SYMBOL_TRADE_CONTRACT_SIZE` |

- **Vers le bas, jamais au plus proche** : 0,057 BTC au pas de 0,01 donne 0,05, pas 0,06.
  Arrondir vers le haut dépasserait le risque que le trader a accepté et que le gilet a
  contrôlé. Attention aux nombres à virgule : `0.29 / 0.01` vaut `28.999…`, qu'un arrondi vers
  le bas naïf ramène à 28. Ajouter une petite marge (`1e-9`) avant d'arrondir.
- Sous le minimum : l'EA n'envoie rien et répond `rejected_by: broker`,
  `reason: invalid_volume`.

`symbols` donne, pour chaque actif, de quoi proposer au trader une quantité que le courtier
acceptera. Les volumes y sont **en lots**, tels que MT5 les donne ; le serveur les multiplie
par `contract_size` pour l'app :

```json
{ "broker_symbol": "BTCUSD.m", "contract_size": 1.0,
  "volume_min": 0.01, "volume_max": 10.0, "volume_step": 0.01, "digits": 2 }
```

- Le serveur relie `broker_symbol` à l'actif de Sentinel : `BTCUSD`, `BTCUSD.m` ou `BTCUSDT`
  pour `BTCUSDC`. Un actif sans correspondance compte dans l'exposition et dans les pertes,
  mais on ne peut pas le trader depuis Sentinel.
- **Le prix de Binance ne sert pas à contrôler un ordre réel.** Le courtier cote souvent en
  USD, avec son propre écart : un stop valable sur Binance peut être du mauvais côté chez
  lui. Sans `quotes` récents pour l'actif, pas d'ordre.

## 7. Erreurs

Même forme que le reste de l'API (`API.md`, partie 2).

| Statut | Quand | Ce que fait l'EA |
|---|---|---|
| 401 | jeton inconnu ou révoqué | s'arrête et demande un nouvel appairage |
| 409 `bridge_in_use` | un autre EA utilise déjà ce jeton : `instance_id` différent, vu depuis moins de 10 s | **réessaie pendant 15 s**, puis s'arrête et l'affiche. S'arrêter tout de suite serait une erreur : changer l'unité de temps du graphique redémarre l'EA, qui se gênerait lui-même |
| 409 `stale_message` | un message plus récent est déjà arrivé (l'EA n'a pas attendu la réponse) | l'ignore et continue |
| 422 sur `account` | l'horloge du PC retarde de plus de 5 minutes : les pertes seraient rangées dans la mauvaise journée | affiche « remettez l'heure de l'ordinateur » |
| 409 `account_changed` | le compte MT5 a changé depuis l'appairage (`account_ref`) | s'arrête et l'affiche : pour changer de compte, un nouvel appairage |
| 422 sur `results` | un résultat incomplet ou contradictoire (exécuté, mais sans prix) | **retire ce résultat**, l'écrit dans le journal de MT5 et continue. Sinon, renvoyé chaque seconde, il couperait le pont. L'ordre passe en « état inconnu » |
| 413, autre 422 | corps trop gros ou invalide | l'écrit dans le journal de MT5, continue |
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
- Les routes de l'app (créer le code, lire l'état, révoquer, envoyer un ordre) s'ajoutent à
  `API.md`, partie 8, en même temps que le code. Pas de message WebSocket pour l'instant :
  l'app relit l'état du pont.
- Le code est dans `backend/app/broker/`, avec ses propres tables : une position MT5 ne se
  mélange jamais aux positions simulées. Les réglages des limites sont communs, les pertes
  sont comptées à part.

## 9. À confirmer par Jules

**Tranché le 27/12** : `quantity` en unités partout, c'est l'EA qui convertit (question 1).

Pour les autres, la proposition est celle que suit le code du serveur en attendant :

2. **Fermer ou modifier une position depuis Sentinel ?** Proposé : non pour l'instant. Le
   trader ferme et modifie dans MT5, et Sentinel le voit au cycle suivant. Le prototype
   avait `CLOSE` : faut-il le garder pour la bêta ?
3. **Comptes `netting`** : un ordre inverse y réduit la position au lieu d'en ouvrir une.
   Proposé : comptes `hedging` seulement pour les ordres pendant la bêta, remontée de
   l'état pour les deux.
4. **`mode` d'un compte démo MT5** : le contrat n'a que `simulation` et `real`. Proposé :
   `real` veut dire « passe par MT5 », et `account_type` dit si l'argent est réel.
5. **Lot maximum** dans l'EA : garder les 0,10 du prototype ?
6. **`rejected_by` = `sentinel` pour un garde-fou de l'EA** : le contrat le réserve au
   gilet. Proposé : le garder, et ajouter au contrat les raisons `real_account`,
   `too_many_orders` et `order_expired`.
7. **Jeton dans `MQL5/Files` sur Mac** : à tester avec Manu.
   **Et après une reconnexion** : comment l'EA sait-il que MT5 a fini de charger
   l'historique ? S'il envoie une liste incomplète, le serveur ne peut pas toujours le voir.
8. **Cinq précisions trouvées en codant le serveur** (partie 4). Sans elles, le gilet serait
   faux dans des cas courants :
   - `position_id` = `POSITION_IDENTIFIER`, car le ticket peut changer ;
   - `close_id`, une entrée par fermeture : une fermeture partielle à perte compte tout de
     suite dans la perte du jour ;
   - `closed_since` renvoyé par l'EA : au premier cycle, le serveur sait que l'historique
     manque encore, et n'accepte aucun ordre ;
   - `account_rate` : un compte en euros qui trade BTCUSD ;
   - `account_ref` : deux comptes MT5 ne se mélangent pas.
