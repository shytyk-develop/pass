"""A fake GitHub that also makes audits: runs of two jobs, one after the other, that leave files."""
from __future__ import annotations

import copy
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import httpx

from tests.fake_web import Body
from tests.git_github import GitGitHub

RESEARCH, REVIEW = "Research", "Code review"
FILES = {RESEARCH: ("pass-research", "research.json"), REVIEW: ("pass-report", "report.json")}
# What happens on GitHub, a step each time that Pass asks about the run.
ALL_WELL = ["", "Research in_progress", "Research success", "Code review in_progress", "Code review success", "end"]


def packed(content, name: str = "research.json", how: int = zipfile.ZIP_DEFLATED) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", how) as archive:
        archive.writestr(name, content if isinstance(content, (str, bytes)) else json.dumps(content))
    return file.getvalue()


class AuditGitHub(GitGitHub):
    def __init__(self, folder) -> None:
        super().__init__(folder)
        self.plans: list[list[str]] = []  # used up first, one for each start and each repetition
        self.answers: dict[str, object] = {}  # job → what is in its file, or the bytes of the archive
        self.artifacts: dict[int, dict] = {}
        self.deleted: list[str] = []
        self.reruns: list[str] = []
        self.rerun_answers: list[httpx.Response] = []
        self.late = 0  # so many times the files are not in the list yet
        self.away = 0  # so many questions about a run get no answer
        self.on_event = None  # called with each event, before Pass hears of it
        self.audit_started_at = datetime.now(timezone.utc)

    @property
    def audits(self) -> list[dict]:
        return [body for body in self.dispatches if body.get("mode") == "audit"]

    def _job(self, number: int, title: str) -> dict:
        return {
            "id": number, "name": title, "status": "queued", "conclusion": None, "started_at": None,
            "completed_at": None, "steps": [],
        }  # fmt: skip

    def _begin(self, run: dict) -> None:
        run["events"] = list(self.plans.pop(0) if self.plans else ALL_WELL)
        run["status"], run["conclusion"] = "queued", None

    def _happen(self, run: dict, event: str) -> None:
        if self.on_event:
            self.on_event(event)
        title, _, what = event.rpartition(" ")
        now = datetime.now(timezone.utc)
        if event == "end":
            for job in run["jobs"]:
                if job["status"] != "completed":
                    job |= {"status": "completed", "conclusion": "skipped"}
            bad = [j["conclusion"] for j in run["jobs"] if j["conclusion"] not in ("success", "skipped")]
            run["status"], run["conclusion"] = "completed", (bad or ["success"])[0]
        elif title:
            run["status"] = "in_progress"
            job = next(j for j in run["jobs"] if j["name"] == title)
            if what == "in_progress":
                job |= {"status": what, "started_at": f"{now:%Y-%m-%dT%H:%M:%SZ}"}
                return
            started = datetime.fromisoformat(job["started_at"]) if job["started_at"] else now
            minutes = {"timeout": 20}.get(what, 3)
            conclusion = {"timeout": "cancelled"}.get(what, what)
            job |= {
                "status": "completed", "conclusion": conclusion, "started_at": f"{started:%Y-%m-%dT%H:%M:%SZ}",
                "completed_at": f"{started + timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%SZ}",
            }  # fmt: skip
            if what == "success" and title in self.answers:
                name, inside = FILES[title]
                answer = self.answers[title]
                if callable(answer):
                    answer = answer()
                number = 70 + len(self.artifacts) + len(self.deleted)
                self.artifacts[number] = {
                    "id": number, "name": name, "expired": False, "created_at": f"{now:%Y-%m-%dT%H:%M:%S.%fZ}",
                    "run": run["id"], "data": answer if isinstance(answer, bytes) else packed(answer, inside),
                }  # fmt: skip

    def _advance(self, run: dict) -> None:
        if "events" not in run:
            super()._advance(run)
        elif run["events"]:
            self._happen(run, run["events"].pop(0))

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "files.example":
            assert "authorization" not in request.headers  # the token is for GitHub only
            found = self.artifacts[int(request.url.path.strip("/"))]
            return httpx.Response(200, stream=Body(found["data"]))
        return await super().__call__(request)

    def _run_api(self, request: httpx.Request, path: str, body: dict) -> httpx.Response | None:
        match request.method, path.split("/"):
            case "POST", ["actions", "workflows", "pass-agent.yml", "dispatches"] if body["inputs"].get("mode") == "audit":
                if self.dispatch_answers:
                    answer = self.dispatch_answers.pop(0)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
                branch = body["inputs"]["branch"]
                assert body["ref"] == "trunk" and body["return_run_details"] is True
                assert branch.startswith("pass/audit-") and not self.has(branch)
                assert not any(r["branch"] == branch for r in self.runs.values())  # never twice
                assert all(isinstance(value, str) for value in body["inputs"].values())
                self.dispatches.append(body["inputs"])
                run = self.start_run(branch) | {"run_attempt": 1}
                run["jobs"] = [self._job(run["id"] * 10 + i, title) for i, title in enumerate(FILES)]
                if not body["inputs"]["research_task"]:
                    run["jobs"][0] |= {"status": "completed", "conclusion": "skipped"}
                self.runs[run["id"]] = run
                self._begin(run)
                if self.answer_lost:
                    lost, self.answer_lost = self.answer_lost, None
                    raise lost
                return httpx.Response(200, json={"workflow_run_id": run["id"], "html_url": run["html_url"]})
            case "GET", ["actions", "runs", number] if "events" in self.runs[int(number)] and self.away:
                self.away -= 1
                return httpx.Response(502, text="Bad gateway")
            case "GET", ["actions", "runs", number, "jobs"] if "events" in self.runs[int(number)]:
                return httpx.Response(200, json={"jobs": copy.deepcopy(self.runs[int(number)]["jobs"])})
            case "POST", ["actions", "runs", number, ("cancel" | "force-cancel") as how] if "events" in self.runs[int(number)]:
                run = self.runs[int(number)]
                self.cancels.append((run["id"], how))
                if run["status"] == "completed":
                    return httpx.Response(409, json={"message": "Cannot cancel a completed run"})
                going = [f"{j['name']} cancelled" for j in run["jobs"] if j["status"] != "completed"]
                run["events"] = [*going, "end"]
                return httpx.Response(202, json={})
            case ("POST", ["actions", "runs", number, ("rerun" | "rerun-failed-jobs") as how]) | (
                "POST", ["actions", "jobs", number, "rerun" as how]
            ):
                if self.rerun_answers:
                    return self.rerun_answers.pop(0)
                one = path.split("/")[1] == "jobs"
                run = self.runs[int(number)] if not one else next(
                    r for r in self.runs.values() if any(j["id"] == int(number) for j in r["jobs"])
                )  # fmt: skip
                assert run["status"] == "completed"
                named = next((j["name"] for j in run["jobs"] if one and j["id"] == int(number)), None)
                self.reruns.append(named or how)
                run["run_attempt"] += 1
                kept = {j["name"] for j in run["jobs"] if j["conclusion"] == "success"} if named or how != "rerun" else set()
                kept -= {named}
                if RESEARCH not in kept and run["jobs"][0]["conclusion"] != "skipped":
                    kept = set()  # the review needs the research
                run["jobs"] = [j if j["name"] in kept else self._job(j["id"] + 1000, j["name"]) for j in run["jobs"]]
                self._begin(run)
                return httpx.Response(201, json={})
            case "GET", ["actions", "runs", number, "artifacts"]:
                found = [a for a in self.artifacts.values() if a["run"] == int(number)]
                if self.late and found:
                    self.late, found = self.late - 1, []
                shown = [{k: v for k, v in a.items() if k != "data"} for a in found]
                return httpx.Response(200, json={"total_count": len(shown), "artifacts": shown})
            case "GET", ["actions", "artifacts", number, "zip"]:
                return httpx.Response(302, headers={"Location": f"https://files.example/{number}?sig=x"})
            case "DELETE", ["actions", "artifacts", number]:
                self.deleted.append(self.artifacts.pop(int(number))["name"])
                return httpx.Response(204)
        return super()._run_api(request, path, body)
