# Image du service ML. Separee du backend : les dependances des futurs modeles
# (PyTorch...) ne doivent ni alourdir l'image de l'API ni ralentir ses rebuilds.
# Aujourd'hui, seul le cone de volatilite existe (numpy) : pas de torch tant
# qu'aucun modele ne s'en sert. Memes principes que Dockerfile.backend :
#   builder : venv /opt/venv avec les seules dependances runtime (ml/uv.lock)
#   dev     : builder + extra [dev], hot-reload
#   prod    : python slim + venv runtime + code ; ni outil de dev, ni compilateur,
#             ni curl, ni pip ; utilisateur non-root

# ---------------------------------------------------------------- builder
FROM python:3.11-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /tmp/ml
COPY ml/pyproject.toml ml/uv.lock ./
# Versions exactes de uv.lock (--locked echoue s'il n'est plus a jour). Le projet
# n'est pas installe : le code vit dans /app, rendu importable par PYTHONPATH.
RUN uv sync --locked --no-install-project

# -------------------------------------------------------------------- dev
FROM builder AS dev
RUN uv sync --locked --extra dev --no-install-project
ENV PYTHONPATH=/app
WORKDIR /app
COPY ml/ ./
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", "--reload"]

# ------------------------------------------------------------------- prod
FROM python:3.11-slim AS prod
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONPATH=/app
COPY --from=builder /opt/venv /opt/venv
# Meme raison que Dockerfile.backend : correctifs Debian, et pip, setuptools et
# wheel retires du Python systeme. Le venv cree par uv n'en contient pas.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && /usr/local/bin/python -m pip uninstall -y -q pip setuptools wheel \
 && useradd -m -u 10002 sentinelml \
 && mkdir -p /models && chown -R sentinelml /models
WORKDIR /app
COPY ml/ ./
USER 10002:10002
EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
