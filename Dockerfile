# syntax=docker/dockerfile:1
#
# ReuseCode container image.
#
# The runtime workspace is /work (analysis/, memory/, project/, REUSE_PLAN.md).
# No secret is baked into the image: the GitHub Sprites Connector gateway URL
# (and any optional token) is supplied at runtime as an environment variable,
# e.g. via `fly secrets set`.
#
# By default this image runs the web chat on 0.0.0.0:8080. Other CLI commands
# can be passed as command overrides, e.g.:
#   docker run --rm reusecode verify
#   docker run --rm reusecode run "an idea" --offline
#   docker run --rm reusecode web --engine builtin --offline

FROM python:3.12-slim

# Unbuffered output, no .pyc files, lean installs. REUSECODE_ROOT points the
# agent at the documented, writable runtime workspace.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    REUSECODE_ROOT=/work

# Install uv (pip is the simplest path and avoids extra network surprises).
RUN pip install --no-cache-dir uv

# Application source lives in /app; the runtime workspace is /work.
WORKDIR /app

# Copy only the packaging metadata first so dependency layers cache well.
COPY pyproject.toml README.md ./
# The package itself (hatchling wheel target = "reusecode").
COPY reusecode ./reusecode

# Editable install into the system interpreter, including the `agent` extra.
# This also installs the `reusecode` console script.
RUN uv pip install --system -e ".[agent]"

# Create the runtime workspace and a non-root user that owns it.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /work \
    && chown -R appuser:appuser /work /app

USER appuser

# Default workspace so the agent's /work root is writable.
WORKDIR /work

EXPOSE 8080

ENTRYPOINT ["reusecode"]
# Built-in web/API service by default; override with `verify` or `run "..."`.
CMD ["web", "--engine", "builtin", "--host", "0.0.0.0", "--port", "8080"]
