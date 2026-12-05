# syntax=docker/dockerfile:1
#
# ReuseCode controller image — runs the web service on a Fly Machine.
#
# This Machine is the controller: it authenticates to the Sprites API with
# SPRITE_TOKEN, dispatches work to the named Sprite, and serves the browser
# chat. All heavy computation (GitHub research, cloning, tests) runs inside
# the Sprite, not here.
#
# No secret is baked into the image. Set SPRITE_TOKEN and GOOGLE_API_KEY as
# Fly Machine secrets before deploying.
#
# Default command: web chat on 0.0.0.0:8080. Override for other sub-commands:
#   docker run --rm reusecode verify
#   docker run --rm reusecode run "an idea"

FROM node:22-alpine AS frontend

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim

# Unbuffered output, no .pyc files, clean pip.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    REUSECODE_ROOT=/work

# Install uv for fast, reproducible installs.
RUN pip install --no-cache-dir uv

WORKDIR /app

# Layer packaging metadata before source so dependency layers cache well.
COPY pyproject.toml README.md ./
COPY reusecode ./reusecode
COPY --from=frontend /reusecode/static ./reusecode/static
RUN chmod -R a+rX /app/reusecode/static

# Install into the system interpreter, including the `agent` extra so both
# the builtin and pydantic-ai web engines are available.
RUN uv pip install --system -e ".[agent]"

# Create the runtime workspace and a least-privilege user that owns it.
# UID 10001 is arbitrary but non-root and outside the standard range.
RUN useradd --create-home --uid 10001 --shell /sbin/nologin appuser \
    && mkdir -p /work \
    && chown -R appuser:appuser /work /app

USER appuser

# Default working directory is the runtime workspace so relative paths work.
WORKDIR /work

EXPOSE 8080

ENTRYPOINT ["reusecode"]
# Built-in web/API service by default.
CMD ["web", "--engine", "builtin", "--host", "0.0.0.0", "--port", "8080"]
