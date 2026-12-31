"""submission.py's Builds: one build of this project as Cloud Build gives it (plan section 2c, A-101, A-103; T0-11Y).

    Builds(ask, project, location)      location is the studies trigger's: "global", or a region

The answer is passed on unchanged, and submission.py checks every field of it. A build that isn't there is Refused, as no build is asked for
that didn't call us itself. Every other failure of `ask` passes as it is.

Page, read on 30 Dec 2026: https://docs.cloud.google.com/build/docs/api/reference/rest/v1/projects.locations.builds/get

Only a real call can show:
- **in which fields a build that a tag started names its tag and its commit** (submission.Studies). Until then every study is refused;
- the trigger's location, which nothing in the repository names, and that a build in "global" is found under that name;
- that the approver's account and the time of the approval are in the answer to a caller that has only cloudbuild.builds.get."""
from __future__ import annotations

import re
from typing import Any, Callable

from services.task.gcs import Refused
from services.task.storage import Missing


class Builds:
    def __init__(self, ask: Callable[..., Any], project: str, location: str):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or not re.fullmatch(r"global|[a-z]+-[a-z]+[0-9]+", location):
            raise ValueError("not a project and a location")
        self._ask, self._url = ask, f"https://cloudbuild.googleapis.com/v1/projects/{project}/locations/{location}/builds/"

    def get(self, build_id: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", build_id, re.ASCII):       # as submission.py has it; anything else could name another resource
            raise Refused("Cloud Build: not a build's ID")
        try:
            answer = self._ask("GET", self._url + build_id)
        except Missing:
            raise Refused("Cloud Build: it has no such build") from None
        if not isinstance(answer, dict):
            raise Refused("Cloud Build: the answer has another form")
        return answer
