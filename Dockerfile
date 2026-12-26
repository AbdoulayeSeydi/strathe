# syntax=docker.io/docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# The official image (plan §2c, A-047, A-056). The same commit always gives the same digest, so nothing here may depend on
# when or where it is built. Every image is pinned by digest; toolchain.lock holds the same list.
# Build it from a clean checkout of a pushed commit, with the BuildKit in toolchain.lock:
#   docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
#     --build-arg GIT_SHA=$(git rev-parse HEAD) \
#     --build-arg SOURCE_DATE_EPOCH=$(git log -1 --format=%ct) \
#     --build-arg COMMIT_TIME=$(TZ=UTC git log -1 --date=format-local:%Y-%m-%dT%H:%M:%SZ --format=%cd) \
#     --build-arg UV_LOCK_SHA256=$(git show HEAD:uv.lock | sha256sum | cut -d' ' -f1) \
#     --output type=oci,dest=image.tar,rewrite-timestamp=true .

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM docker.io/library/python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS base

FROM base AS build
ARG TARGETPLATFORM GIT_SHA SOURCE_DATE_EPOCH COMMIT_TIME UV_LOCK_SHA256
WORKDIR /opt/strathe
COPY pyproject.toml uv.lock ./
# A missing or wrong label stops the build.
RUN set -eu; no() { echo "refused: $1" >&2; exit 1; }; \
    [ "$TARGETPLATFORM" = linux/amd64 ] || no "the platform must be linux/amd64"; \
    printf %s "$GIT_SHA" | grep -Eqx '[0-9a-f]{40}' || no "GIT_SHA must be a full commit SHA"; \
    printf %s "$SOURCE_DATE_EPOCH" | grep -Eqx '[1-9][0-9]{8,9}' || no "SOURCE_DATE_EPOCH must be the commit's time in seconds"; \
    [ "$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ)" = "$COMMIT_TIME" ] || no "COMMIT_TIME isn't SOURCE_DATE_EPOCH"; \
    printf '%s  uv.lock\n' "$UV_LOCK_SHA256" | sha256sum -c --strict --status || no "UV_LOCK_SHA256 isn't the SHA-256 of uv.lock"
COPY --from=uv /uv /usr/local/bin/uv
# Only the lock's hashed wheels: nothing is resolved or compiled here. The bytecode is checked by content, not by time:
# without PYTHONDONTWRITEBYTECODE, starting Python writes one file (_distutils_hack) with the time of the build in it.
RUN export PYTHONDONTWRITEBYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never \
    && uv sync --frozen --no-build --no-cache --link-mode=copy --no-progress \
    && /opt/venv/bin/python -m compileall -q -f -j 1 --invalidation-mode checked-hash /opt/venv/lib

FROM base AS final
# git, which the tests need, with all it brings in. The packages come from Debian's archive as it was on the date that the base
# image was made from, and apt checks Debian's signature. What apt leaves behind holds the time of the build, so it is removed.
RUN set -eu; at=20261218T000000Z; \
    for part in "debian/$at trixie" "debian/$at trixie-updates" "debian-security/$at trixie-security"; do \
      echo "deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.pgp] https://snapshot.debian.org/archive/$part main"; \
    done > /tmp/snapshot.list; \
    apt() { DEBIAN_FRONTEND=noninteractive apt-get -q -o Dir::Etc::sourcelist=/tmp/snapshot.list -o Dir::Etc::sourceparts=/dev/null \
      -o Acquire::Retries=5 -o APT::Update::Error-Mode=any "$@"; }; \
    apt update; \
    apt install -y --no-install-recommends --no-remove \
      git=1:2.47.3-0+deb13u1 git-man=1:2.47.3-0+deb13u1 libbrotli1=1.1.0-2+deb13u1 libcom-err2=1.47.2-3+b12 \
      libcurl3t64-gnutls=8.14.1-2+deb13u7 liberror-perl=0.17030-1 libexpat1=2.9.0-1~deb13u1 libgdbm-compat4t64=1.24-2 \
      libgnutls30t64=3.8.9-3+deb13u4 libgssapi-krb5-2=1.21.3-5+deb13u2 libidn2-0=2.3.8-2 libk5crypto3=1.21.3-5+deb13u2 \
      libkeyutils1=1.6.3-6 libkrb5-3=1.21.3-5+deb13u2 libkrb5support0=1.21.3-5+deb13u2 libldap2=2.6.10+dfsg-1 \
      libnghttp2-14=1.64.0-1.1+deb13u2 libnghttp3-9=1.8.0-1 libngtcp2-16=1.11.0-1+deb13u1 libngtcp2-crypto-gnutls8=1.11.0-1+deb13u1 \
      libp11-kit0=0.25.5-3 libperl5.40=5.40.1-6+deb13u1 libpsl5t64=0.21.2-1.1+b1 librtmp1=2.4+20151223.gitfa8646d.1-2+b5 \
      libsasl2-2=2.1.28+dfsg1-9 libsasl2-modules-db=2.1.28+dfsg1-9 libssh2-1t64=1.11.1-1+deb13u2 libtasn1-6=4.20.0-2+deb13u1 \
      libunistring5=1.3-2 perl=5.40.1-6+deb13u1 perl-modules-5.40=5.40.1-6+deb13u1; \
    rm -rf /tmp/snapshot.list /var/lib/apt/lists/* /var/cache/apt/* /var/log/apt /var/log/*.log /var/cache/ldconfig/aux-cache /var/cache/debconf/*-old
ARG GIT_SHA COMMIT_TIME UV_LOCK_SHA256
LABEL org.opencontainers.image.revision=$GIT_SHA \
      org.opencontainers.image.created=$COMMIT_TIME \
      strathe.uv-lock-sha256=$UV_LOCK_SHA256
# A job compares STRATHE_GIT_SHA with its manifest: a container can't read its own labels. One BLAS thread, for bitwise runs.
ENV PATH=/opt/venv/bin:$PATH HOME=/home/strathe STRATHE_GIT_SHA=$GIT_SHA \
    OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MLFLOW_DISABLE_TELEMETRY=true
RUN echo 'strathe:x:10001:10001::/home/strathe:/usr/sbin/nologin' >> /etc/passwd \
    && echo 'strathe:x:10001:' >> /etc/group && install -d -o 10001 -g 10001 -m 0755 /home/strathe
COPY --from=build /opt/venv /opt/venv
COPY --chown=0:0 --chmod=0755 . /opt/strathe
WORKDIR /opt/strathe
USER 10001:10001
CMD ["python"]
