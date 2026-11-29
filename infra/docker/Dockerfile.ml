# Image lourde (PyTorch). Separee du backend pour ne pas la rebuild a chaque
# modification d'une route API. Memes principes que Dockerfile.backend :
#   builder : venv /opt/venv, torch CPU + dependances runtime (ml/uv.lock)
#             (toutes les deps ont des wheels ou sont en pur Python)
#   dev     : builder + extras [dev], hot-reload
#   prod    : python slim + venv runtime + code ; ni outil de dev, ni compilateur,
#             ni curl, ni pip ; utilisateur non-root
# Sans compilateur C++, torch.compile est indisponible (dev comme prod) : a
# reintroduire dans une etape dediee le jour ou il servira.

# ---------------------------------------------------------------- builder
FROM python:3.11-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
# torch CPU (evite ~2 Go de CUDA), hors de uv.lock. Couche separee : elle ne
# change pas quand les dependances changent.
RUN uv venv /opt/venv \
 && uv pip install --python /opt/venv torch --index-url https://download.pytorch.org/whl/cpu
WORKDIR /tmp/ml
COPY ml/pyproject.toml ml/uv.lock ./
# Versions exactes de uv.lock ; --inexact garde torch, installe a part.
# torch amene setuptools (et wheel) : inutiles a l'execution, porteurs de CVE.
RUN uv sync --locked --inexact --no-install-project \
 && uv pip uninstall --python /opt/venv setuptools wheel

# -------------------------------------------------------------------- dev
FROM builder AS dev
RUN uv sync --locked --inexact --extra dev --no-install-project
ENV PYTHONPATH=/app HF_HOME=/models/hf
WORKDIR /app
COPY ml/ ./
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", "--reload"]

# ------------------------------------------------------------------- prod
FROM python:3.11-slim AS prod
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONPATH=/app \
    HF_HOME=/models/hf
COPY --from=builder /opt/venv /opt/venv
# Meme raison que Dockerfile.backend : correctifs Debian, et pip, setuptools et
# wheel retires du Python systeme.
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
