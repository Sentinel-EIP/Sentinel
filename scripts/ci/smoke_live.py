"""Smoke test des prix en direct (/ws/prices), via le proxy, depuis le conteneur api.

    docker compose exec -T -e TOKEN=<cookie de session> api python - < scripts/ci/smoke_live.py

Verifie la poignee de main avec le cookie, le message d'etat et l'abonnement ;
une origine etrangere doit etre refusee (403). L'arrivee d'un prix depend de
Binance, joignable ou non depuis le runner : affichee, jamais bloquante.
"""

import json
import os
import sys

from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

URL = "ws://proxy:8080/ws/prices"
APP = "http://localhost:8080"  # APP_URL de .env.example
COOKIE = f"sentinel_session={os.environ['TOKEN']}"


def main() -> int:
    try:
        with connect(URL, additional_headers={"Cookie": COOKIE, "Origin": "https://pirate.example"}):
            print("origine etrangere acceptee")
            return 1
    except InvalidStatus as exc:
        if exc.response.status_code != 403:
            raise
        print("origine etrangere -> 403")

    with connect(URL, additional_headers={"Cookie": COOKIE, "Origin": APP}, open_timeout=10) as ws:
        status = json.loads(ws.recv(timeout=10))
        print("etat :", status)
        assert status["type"] == "status", status
        ws.send(json.dumps({"type": "subscribe", "symbols": ["BTCUSDC"]}))
        ack = json.loads(ws.recv(timeout=10))
        print("abonnement :", ack)
        assert ack == {"type": "subscriptions", "symbols": ["BTCUSDC"]}, ack
        try:
            print("prix :", json.loads(ws.recv(timeout=20)))
        except TimeoutError:
            print("aucun prix en 20 s (Binance injoignable depuis le runner ?)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
