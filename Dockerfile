# check=skip=SecretsUsedInArgOrEnv
# Multi-stage Docker build for bankstatements-cli
# Stage 1: Builder - installs dependencies
# Stage 2: Production - minimal runtime image

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base

ARG VERSION=dev
ARG BUILD_DATE
ARG VCS_REF

# ============================================================================
# STAGE 1: Builder
# ============================================================================
FROM base AS builder

# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*
# gcc is builder-stage only — never reaches the production image; DL3008 suppressed.

RUN pip install --no-cache-dir --upgrade pip wheel setuptools build

COPY packages/parser-core/ ./packages/parser-core/
COPY packages/parser-cli/ ./packages/parser-cli/

RUN pip install --no-cache-dir ./packages/parser-core
RUN pip install --no-cache-dir ./packages/parser-cli
# hadolint ignore=DL3013
RUN pip install --no-cache-dir --upgrade "msgpack>=1.2.1"

# Expose site-packages via a stable path so the production COPY is version-agnostic
RUN python -c "import sysconfig; print(sysconfig.get_path('purelib'))" | xargs -I{} ln -s {} /pkg

# ============================================================================
# STAGE 2: Production
# ============================================================================
FROM base AS production

# Re-declare so BUILD_DATE is in scope here; referencing it in the apt layer
# busts the build cache per build so apt-get upgrade always re-pulls the latest
# Debian security patches (e.g. perl-base CVE-2026-13221 / CVE-2026-8376) instead
# of reusing a stale cached layer.
ARG BUILD_DATE

# hadolint ignore=DL3008
RUN echo "OS patch layer build: ${BUILD_DATE}" \
    && apt-get update && apt-get upgrade -y --no-install-recommends && apt-get install -y --no-install-recommends \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*
# poppler-utils is runtime-critical; pinning not practical. Mitigated by Trivy CI gate.
# apt-get upgrade ensures OS packages (e.g. openssl) are patched at build time (CVE-2026-31789).

RUN groupadd -r appuser && useradd -r -g appuser -u 1000 appuser

WORKDIR /app

# Copy installed packages using the version-agnostic symlink created in builder.
# Both stages share the same base image so the Python version always matches.
# We use --mount=type=bind to read from the builder's resolved symlink path,
# then cp into the correct versioned site-packages directory.
RUN --mount=type=bind,from=builder,source=/pkg,target=/mnt/pkg \
    python -c "import sysconfig; print(sysconfig.get_path('purelib'))" | \
    xargs -I{} sh -c 'mkdir -p "$1" && cp -a /mnt/pkg/. "$1/"' -- {}
COPY --from=builder /usr/local/bin/bankstatements /usr/local/bin/bankstatements

# hadolint ignore=DL3013
RUN pip install --no-cache-dir --upgrade "setuptools>=78.1.1"

COPY entrypoint.sh .

RUN chmod +x entrypoint.sh && \
    mkdir -p /app/input /app/output /app/logs && \
    chown -R appuser:appuser /app

ENV PYTHONUNBUFFERED=1
ENV DO_NOT_TRACK=1
ENV TELEMETRY_DISABLED=true
ENV ANALYTICS_DISABLED=true
ENV NO_ANALYTICS=1
ENV SENTRY_DSN=""
ENV SEGMENT_WRITE_KEY=""

LABEL org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.title="bankstatements-cli" \
      org.opencontainers.image.description="Bank Statement PDF Processor (CLI)" \
      org.opencontainers.image.source="https://github.com/longieirl/bankstatementprocessor"

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import bankstatements_cli; import bankstatements_core" || exit 1

USER appuser

ENTRYPOINT ["/app/entrypoint.sh"]
