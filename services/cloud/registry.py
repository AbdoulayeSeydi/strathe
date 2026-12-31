"""submission.py's Registry: the labels of one image in Artifact Registry (plan section 2c, A-103; T0-11Y).

    Registry(fetch, repository)     fetch is call.fetcher(Settings.request_timeout), repository such as us-central1-docker.pkg.dev/P/R/NAME

The digest names the manifest's exact bytes, the manifest names its config's, and the labels are in the config. Both are checked by their
SHA-256, so nothing rests on who sent them. The registry may answer a blob with another address; that one is asked once, without our token.
Every failure of `fetch` passes as it is, except that a 404 is Refused: the image was named by T1's report, so it has to be there.

Pages, read on 30 Dec 2026: https://github.com/opencontainers/distribution-spec/blob/main/spec.md (pulling manifests and blobs),
https://github.com/opencontainers/image-spec, manifest.md and config.md (config, Labels), and
https://docs.cloud.google.com/artifact-registry/docs/docker/authentication (an access token opens the registry to Docker).

Only a real call can show:
- that Artifact Registry takes the access token as `Authorization: Bearer`. Its page has only Docker's own login, by name and password;
- whether it answers a blob itself or with another address, and that the reader's role is enough for both."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable

from services.task.gcs import Refused
from services.task.storage import Missing

MANIFESTS = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")
CONFIGS = ("application/vnd.oci.image.config.v1+json", "application/vnd.docker.container.image.v1+json")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
REPOSITORY = re.compile(r"([a-z0-9-]+-docker\.pkg\.dev)/([a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*){2,})")


def _need(ok, what: str) -> None:
    if not ok:
        raise Refused(f"the registry: {what}")


class Registry:
    def __init__(self, fetch: Callable[..., Any], repository: str):
        m = REPOSITORY.fullmatch(repository)
        if m is None:
            raise ValueError("not a repository of Artifact Registry")
        self._fetch, self._name, self._url = fetch, repository, f"https://{m[1]}/v2/{m[2]}"

    def _json(self, path: str, digest: str, headers: dict) -> dict:
        """What this digest names, checked by it."""
        try:
            status, given, data = self._fetch("GET", f"{self._url}/{path}/{digest}", headers=headers)
            if path == "blobs" and status in (301, 302, 303, 307, 308):
                there = given.get("Location")
                _need(isinstance(there, str) and there.startswith("https://"), "it names no other address")
                status, _, data = self._fetch("GET", there, token=False)
        except Missing:
            raise Refused(f"the registry: 404 ({path})") from None
        _need(status == 200, f"{status} ({path})")
        _need(f"sha256:{hashlib.sha256(data).hexdigest()}" == digest, f"what it gave isn't what the digest names ({path})")
        try:
            answer = json.loads(data)
        except (ValueError, RecursionError):
            answer = None
        _need(isinstance(answer, dict), f"that isn't an image ({path})")
        return answer

    def labels(self, image: str) -> dict[str, str]:
        """Of exactly this image@digest, which must be one of our repository."""
        name, _, digest = image.partition("@")
        _need(name == self._name and DIGEST.fullmatch(digest), "the image isn't one of our repository, named by its digest")
        config: Any = self._json("manifests", digest, {"Accept": ", ".join(MANIFESTS)}).get("config")
        _need(isinstance(config, dict) and config.get("mediaType") in CONFIGS and isinstance(config.get("digest"), str) and DIGEST.fullmatch(config["digest"]),
              "that is no single image")                 # an index has no config
        inner = self._json("blobs", config["digest"], {}).get("config")
        labels = inner.get("Labels") if isinstance(inner, dict) else None
        if labels is None:                              # an image without labels
            return {}
        _need(isinstance(labels, dict) and all(isinstance(x, str) for x in labels.values()), "its labels have another form")
        return labels
