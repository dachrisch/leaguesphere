FROM python:3.15-slim AS app-builder

# Install build dependencies
RUN apt -y update && \
    apt -y install pkg-config python3-dev build-essential default-libmysqlclient-dev gettext

# Copy uv from official image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies first (without source code for better caching)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-editable --extra prod

# Copy the project into the image
ADD . /app

# Sync the project (installs the local package)
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable --extra prod

# Compile every backend catalog (the project catalog and each app's own
# locale/) and fail on an empty .mo; collect them under /app/locale-bundle so
# the runtime stage can copy them all with one COPY.
RUN set -e; \
    find /app \( -path /app/.venv -o -path '*/.worktrees' \) -prune -o \
        -path '*/locale/*/LC_MESSAGES/django.po' -print | while IFS= read -r po; do \
        mo="${po%.po}.mo"; \
        msgfmt "$po" -o "$mo" || exit 1; \
        test -s "$mo" || exit 1; \
        mkdir -p "/app/locale-bundle/$(dirname "${po#/app/}")" || exit 1; \
        cp "$mo" "/app/locale-bundle/${mo#/app/}" || exit 1; \
    done

# Third-party notices for the Python dependencies that are shipped in the
# runtime image (AGPL-3.0-or-later §6 — the notices travel with the binary
# distribution). Generated in a throwaway venv so pip-licenses itself never
# ends up in the runtime environment.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv /tmp/licences && \
    uv pip install --python /tmp/licences/bin/python pip-licenses==5.5.5 && \
    /tmp/licences/bin/pip-licenses \
        --python /app/.venv/bin/python \
        --format=plain --with-urls \
        --ignore-packages leaguesphere > /app/THIRD_PARTY_LICENSES

FROM python:3.15-slim AS app

LABEL org.opencontainers.image.title="LeagueSphere backend" \
      org.opencontainers.image.source="https://github.com/dachrisch/leaguesphere" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Commit SHA of the source baked into the image, reported by /health/version/.
ARG GIT_SHA=unknown
ENV LEAGUESPHERE_GIT_SHA=${GIT_SHA}
ARG APP_USER="django"
ARG APP_DIR="/app"

RUN apt -y update && \
    apt -y install curl jq default-libmysqlclient-dev

# add user
RUN adduser --disabled-password --home ${APP_DIR} ${APP_USER}

# Copy the virtual environment from builder
COPY --from=app-builder --chown=${APP_USER}:${APP_USER} /app/.venv ${APP_DIR}/.venv

# Copy the application code
COPY --chown=${APP_USER}:${APP_USER} . ${APP_DIR}
# Compiled catalogs for the project locale/ and every app locale/ (the source
# tree above only carries the .po files).
COPY --from=app-builder --chown=${APP_USER}:${APP_USER} /app/locale-bundle/ ${APP_DIR}/
COPY --chown=${APP_USER}:${APP_USER} container/entrypoint.sh /app/entrypoint.sh
COPY --chown=${APP_USER}:${APP_USER} container/entrypoint.demo.sh /app/entrypoint.demo.sh

# Bundled dependency notices (see the build stage above).
COPY --from=app-builder --chown=${APP_USER}:${APP_USER} \
    /app/THIRD_PARTY_LICENSES ${APP_DIR}/THIRD_PARTY_LICENSES

# User uploads (MEDIA_ROOT) are a Docker named volume mounted at
# /app/league_manager/media. Creating the directory owned by APP_USER before
# USER makes Docker initialise a fresh empty volume with that ownership; the
# app runs as non-root and cannot chown a root-owned volume itself. Existing
# root-owned volumes are repaired by the deploy roles (ls_app / ls_demo).
RUN mkdir -p ${APP_DIR}/league_manager/media && \
    chown ${APP_USER}:${APP_USER} ${APP_DIR}/league_manager/media

USER ${APP_USER}
WORKDIR ${APP_DIR}

RUN rm -rf .git/ && chmod 740 /app/entrypoint.sh /app/entrypoint.demo.sh

# Use the virtual environment
ENV PATH="${APP_DIR}/.venv/bin:${PATH}"

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD curl -A healthcheck -H "Accept: application/json" http://localhost:8000/health/?format=json

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
