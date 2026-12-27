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

# rclone, which the archive tests need: the release file is compared with toolchain.lock before it is opened, and only the program is kept.
FROM base AS rclone
ADD --checksum=sha256:dbee7ccd7a5d617e4ed4cd4555c16669b511abfe8d31164f61be35ac9e999bd2 \
    https://github.com/rclone/rclone/releases/download/v1.74.3/rclone-v1.74.3-linux-amd64.zip /tmp/rclone.zip
RUN --mount=type=bind,source=toolchain.lock,target=/tmp/toolchain.lock set -eu; no() { echo "refused: $1" >&2; exit 1; }; \
    want=$(python -c 'import tomllib; r = tomllib.load(open("/tmp/toolchain.lock", "rb"))["rclone"]; print(r["size"], r["sha256"], r["version"])'); \
    v=${want##* }; got="$(stat -c %s /tmp/rclone.zip) $(sha256sum < /tmp/rclone.zip | cut -d' ' -f1)"; \
    [ "$got $v" = "$want" ] || no "rclone isn't the file in toolchain.lock"; \
    python -c 'import sys, zipfile; sys.stdout.buffer.write(zipfile.ZipFile("/tmp/rclone.zip").read(sys.argv[1]))' "rclone-v$v-linux-amd64/rclone" > /usr/local/bin/rclone; \
    chmod 0755 /usr/local/bin/rclone; \
    [ "$(/usr/local/bin/rclone version | head -n 1)" = "rclone v$v" ] || no "the program isn't rclone $v"

# The code, with every date set to the commit's. BuildKit's rewrite-timestamp only moves later dates back to it, so a file or folder
# older than the commit would keep its own date, and the digest would depend on the age of the checkout.
FROM base AS source
ARG SOURCE_DATE_EPOCH
COPY --chown=0:0 --chmod=0755 . /opt/strathe
RUN find /opt/strathe -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +

FROM base AS final
# git, which the tests need, and all that it brings in: exactly the packages in toolchain.lock, from Debian's archive as it was on
# the date there. apt checks Debian's signature (only the lists' expiry is off, as they are old), then each file is compared with
# the lock before anything is installed. What apt leaves behind holds the time of the build, so it is removed.
RUN --mount=type=bind,source=toolchain.lock,target=/tmp/toolchain.lock set -eu; no() { echo "refused: $1" >&2; exit 1; }; \
    at=$(sed -n 's/^snapshot = "\([0-9]\{8\}T[0-9]\{6\}Z\)"$/\1/p' /tmp/toolchain.lock); [ -n "$at" ] || no "no snapshot in toolchain.lock"; \
    sed -n '/^packages = \[$/,/^\]$/ s/^  "\(.*\)",$/\1/p' /tmp/toolchain.lock | sort > /tmp/wanted; [ -s /tmp/wanted ] || no "no packages in toolchain.lock"; \
    for part in "debian/$at trixie" "debian/$at trixie-updates" "debian-security/$at trixie-security"; do \
      echo "deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.pgp] https://snapshot.debian.org/archive/$part main"; \
    done > /tmp/snapshot.list; \
    apt() { DEBIAN_FRONTEND=noninteractive apt-get -q -o Dir::Etc::sourcelist=/tmp/snapshot.list -o Dir::Etc::sourceparts=/dev/null \
      -o Acquire::Retries=5 -o APT::Update::Error-Mode=any "$@"; }; \
    pins=$(awk '{ print $1 "=" $2 }' /tmp/wanted); rm -f /var/cache/apt/archives/*.deb; \
    apt update; \
    apt install -y --no-install-recommends --no-remove --download-only $pins; \
    for f in /var/cache/apt/archives/*.deb; do \
      echo "$(dpkg-deb -f "$f" Package) $(dpkg-deb -f "$f" Version) $(stat -c %s "$f") $(sha256sum < "$f" | cut -d' ' -f1)"; \
    done | sort > /tmp/got; \
    cmp /tmp/wanted /tmp/got || no "the packages aren't those in toolchain.lock"; \
    apt install -y --no-install-recommends --no-remove --no-download $pins; \
    rm -rf /tmp/snapshot.list /tmp/wanted /tmp/got /var/lib/apt/lists/* /var/cache/apt/* /var/log/apt /var/log/*.log \
      /var/cache/ldconfig/aux-cache /var/cache/debconf/*-old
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
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY --from=source /opt/strathe /opt/strathe
WORKDIR /opt/strathe
USER 10001:10001
CMD ["python"]
