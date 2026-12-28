"""Controle d'acces de toutes les routes, lues dans app.routes.

Une route ajoutee est couverte d'office : sans session, elle repond 401 (ou
ferme le WebSocket avec 4401), et une route /admin repond 403 a un compte non
admin. Seules les routes de PUBLIC y echappent, chacune pour une raison ecrite,
par couple (methode, chemin) : une methode ajoutee sur un chemin public est
couverte elle aussi.
Les dependances (session, admin) passent avant la validation des parametres et
du corps : des valeurs factices suffisent.
"""

import re

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from app.api.routes import live
from app.main import app

PUBLIC = {
    ("GET", "/health"): "sonde de vie",
    ("GET", "/health/ready"): "sonde de disponibilite",
    ("POST", "/auth/login"): "connexion",
    ("POST", "/auth/logout"): "sans session, ne fait qu'effacer le cookie",
    ("POST", "/auth/invitation"): "verification d'un jeton d'invitation",
    ("POST", "/auth/register"): "inscription par jeton d'invitation",
    ("POST", "/auth/password/forgot"): "mot de passe oublie",
    ("POST", "/auth/password/reset"): "reinitialisation par jeton",
    ("POST", "/bridge/pair"): "appairage de MetaTrader par un code a usage unique",
    ("GET", "/metrics"): "lu par Prometheus en interne, jamais publie par le proxy",
    ("GET", "/openapi.json"): "documentation de l'API",
    ("GET", "/docs"): "documentation de l'API",
    ("GET", "/docs/oauth2-redirect"): "documentation de l'API",
    ("GET", "/redoc"): "documentation de l'API",
}


def concrete(path: str) -> str:
    """Chemin appelable : chaque parametre {x} remplace par une valeur factice."""
    return re.sub(r"\{[^}]+\}", "1", path)


# Toutes les routes, y compris celles des routeurs inclus (chemin complet).
ROUTES = [
    (r.path, r.methods or set(), r.route)
    for r in iter_route_contexts(app.routes)
    if r.path is not None
]
# HEAD : ajoute par Starlette a cote de GET, et servi par la meme fonction.
ALL_HTTP = {(method, path) for path, methods, _ in ROUTES for method in methods if method != "HEAD"}
HTTP = sorted(ALL_HTTP - set(PUBLIC))
# Aucun WebSocket public.
WEBSOCKETS = sorted(path for path, _, route in ROUTES if isinstance(route, WebSocketRoute))
ADMIN = [(method, path) for method, path in HTTP if path.startswith("/admin")]


def test_liste_publique_a_jour() -> None:
    assert set(PUBLIC) <= ALL_HTTP, "route publique disparue : la retirer de PUBLIC"
    assert ADMIN, "aucune route /admin trouvee"


@pytest.mark.parametrize(("method", "path"), HTTP)
def test_session_exigee(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, concrete(path)).status_code == 401


@pytest.mark.parametrize("path", WEBSOCKETS)
def test_session_exigee_websocket(client: TestClient, path: str) -> None:
    with client.websocket_connect(concrete(path)) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == live.CLOSE_UNAUTHORIZED


@pytest.mark.parametrize(("method", "path"), ADMIN)
def test_admin_exige(
    client: TestClient, logged_in_as_alice: dict[str, str], method: str, path: str
) -> None:
    r = client.request(method, concrete(path), headers=logged_in_as_alice)
    assert r.status_code == 403
