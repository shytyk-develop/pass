"""A fake GitHub that also makes audits: runs of a few jobs, one after the other, that leave files. And runs that ask AI
assistants, with a job for each of them. What Olostep would say is in `ordered` and `engines`."""
from __future__ import annotations

import copy
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import httpx

from tests.fake_web import Body
from tests.git_github import GitGitHub

QUESTIONS, GOOGLE, RESEARCH, REVIEW = "Questions", "Google", "Research", "Code review"
FILES = {
    QUESTIONS: ("pass-questions", "questions.json"), GOOGLE: ("pass-google", "google.json"),
    RESEARCH: ("pass-research", "research.json"), REVIEW: ("pass-report", "report.json"),
}  # fmt: skip
ENGINES = ("overview", "aimode", "chatgpt")
ASKS = "Ask the assistants"


def asks(engine: str) -> str:
    return f"AI answers ({engine})"


# What happens on GitHub, a step each time that Pass asks about the run.
ALL_WELL = ["", "Research in_progress", "Research success", "Code review in_progress", "Code review success", "end"]


def packed(content, name: str = "research.json", how: int = zipfile.ZIP_DEFLATED) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", how) as archive:
        archive.writestr(name, content if isinstance(content, (str, bytes)) else json.dumps(content))
    return file.getvalue()


def said(question: dict, status: str = "absent", **changes) -> dict:
    """One answer of an assistant, as the script writes it down."""
    own = [{"url": "https://cafe.example.dev/menu", "title": "Menu", "cited": True}] if status == "cited" else []
    return {
        "id": question["id"], "text_asked": question["text"], "state": "answered", "site": status, "in_sources": bool(own),
        "similar": False, "searched": True, "text": f"An answer to {question['text']}", "cut": False,
        "sources": [*own, {"url": "https://guide.example/best", "title": "The best", "cited": True}], "more_sources": 0, "hidden": 0,
    } | changes  # fmt: skip


class AuditGitHub(GitGitHub):
    def __init__(self, folder) -> None:
        super().__init__(folder)
        self.plans: list[list[str]] = []  # used up first, one for each start and each repetition
        self.answer_plans: list[list[str]] = []  # the same for the runs about AI answers
        self.answers: dict[str, object] = {}  # job → what is in its file, or the bytes of the archive
        self.artifacts: dict[int, dict] = {}
        self.deleted: list[str] = []
        self.reruns: list[str] = []
        self.rerun_answers: list[httpx.Response] = []
        self.late = 0  # so many times the files are not in the list yet
        self.away = 0  # so many questions about a run get no answer
        self.on_event = None  # called with each event, before Pass hears of it
        self.audit_started_at = datetime.now(timezone.utc)
        self.asked: list[dict] = []  # what each run about AI answers was told: its settings
        self.ordered: list[str] = []  # the assistants that were paid for, once for each time
        self.cancel_with: dict | None = None  # what a run that takes batches back leaves instead
        self.engines: dict[str, list] = {}  # assistant → what its jobs leave, used up first. None: no file

    @property
    def audits(self) -> list[dict]:
        return [body for body in self.dispatches if body.get("mode") == "audit"]

    def _jobs(self, run_id: int, inputs: dict) -> list[dict]:
        if inputs["mode"] == "answers":
            return [self._job(run_id * 10 + i, asks(engine)) for i, engine in enumerate(json.loads(inputs["olostep"])["engines"])]
        on = {QUESTIONS: inputs.get("questions_task"), GOOGLE: inputs.get("olostep"), RESEARCH: inputs["research_task"], REVIEW: inputs["task"] != "none"}
        titles = [t for t in FILES if t in (RESEARCH, REVIEW) or inputs.get("olostep")]
        jobs = [self._job(run_id * 10 + i, title) for i, title in enumerate(titles)]
        return [job if on[job["name"]] else job | {"status": "completed", "conclusion": "skipped", "off": True} for job in jobs]

    def _answers(self, run: dict, title: str):
        """What the script leaves. It pays for a batch only if it has to send one."""
        engine = title.partition("(")[2].rstrip(")")
        settings = json.loads(run["inputs"]["olostep"])
        questions = json.loads(run["inputs"]["questions"])["questions"]
        batch = ((settings.get("known") or {}).get("batches") or {}).get(engine, {}).get("batch")
        if settings["action"] == "send" and not batch:
            self.ordered.append(engine)
            batch = f"b-{engine}-{len(self.ordered)}"
        plan = self.engines.get(engine)
        made = plan.pop(0) if plan else "ready"
        if made is None:
            return None
        if settings["action"] == "cancel":
            made = self.cancel_with or {"state": "stopped", "canceled": 2, "running": 1, "done": 0}
        now = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        base = {"state": "ready", "why": None, "batch": batch, "asked_at": now, "credits": 3 * len(questions), "seconds": 30, "answers": []}
        if isinstance(made, str):
            made = {
                "ready": lambda: {"answers": [said(q) for q in questions]},
                "waiting": lambda: {"state": "waiting", "credits": None, "seconds": None},
            }[made]()
        return {
            "version": 1, "country": settings["country"], "language": settings["language"], "site": "cafe.example.dev",
            "questions": [{"id": q["id"], "text": q["text"]} for q in questions],
            "engines": {engine: base | (made(questions) if callable(made) else made)},
        }  # fmt: skip

    def _job(self, number: int, title: str) -> dict:
        return {
            "id": number, "name": title, "status": "queued", "conclusion": None, "started_at": None,
            "completed_at": None, "steps": [],
        }  # fmt: skip

    def _begin(self, run: dict) -> None:
        well = ALL_WELL if run["inputs"]["mode"] == "audit" and len(run["jobs"]) == 2 else ["", *(f"{j['name']} success" for j in run["jobs"] if j["status"] != "completed"), "end"]
        if run["inputs"]["mode"] == "answers":
            plans = self.answer_plans
        else:
            plans = self.plans
        run["events"] = list(plans.pop(0) if plans else well)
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
                if title.startswith("AI") or title == GOOGLE:
                    job["steps"] = [{"name": ASKS if title != GOOGLE else "Ask Google", "status": "in_progress", "conclusion": None}]
                return
            started = datetime.fromisoformat(job["started_at"]) if job["started_at"] else now
            minutes = {"timeout": 20}.get(what, 3)
            conclusion = {"timeout": "cancelled"}.get(what, what)
            job |= {
                "status": "completed", "conclusion": conclusion, "started_at": f"{started:%Y-%m-%dT%H:%M:%SZ}",
                "completed_at": f"{started + timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%SZ}",
            }  # fmt: skip
            if title == GOOGLE and self.answers.get(GOOGLE):  # it has asked, also if it failed after that
                job["steps"] = [{"name": "Ask Google", "status": "completed", "conclusion": what}]
            leaves = what == "success" or bool(job["steps"])
            if title.startswith("AI") and what == "success":
                job["steps"] = [{"name": ASKS, "status": "completed", "conclusion": what}]
            name, inside = FILES.get(title) or (f"pass-answers-{title.partition('(')[2].rstrip(')')}", "answers.json")
            answer = self._answers(run, title) if title.startswith("AI") and leaves else self.answers.get(title) if leaves else None
            if callable(answer):
                answer = answer()
            if answer is not None:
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
            case "POST", ["actions", "workflows", "pass-agent.yml", "dispatches"] if body["inputs"].get("mode") in ("audit", "answers"):
                if self.dispatch_answers:
                    answer = self.dispatch_answers.pop(0)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
                branch = body["inputs"]["branch"]
                assert body["ref"] == "trunk" and body["return_run_details"] is True
                assert branch.startswith(f"pass/{body['inputs']['mode']}-") and not self.has(branch)
                assert not any(r["branch"] == branch for r in self.runs.values())  # never twice
                assert all(isinstance(value, str) for value in body["inputs"].values())
                self.dispatches.append(body["inputs"])
                run = self.start_run(branch) | {"run_attempt": 1, "inputs": body["inputs"]}
                run["jobs"] = self._jobs(run["id"], body["inputs"])
                if body["inputs"]["mode"] == "answers":
                    self.asked.append(json.loads(body["inputs"]["olostep"]))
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
                on = [j["name"] for j in run["jobs"] if not j.get("off")]
                bad = [j["name"] for j in run["jobs"] if j["conclusion"] != "success" and j["name"] in on]
                first = on[0] if not named and how == "rerun" else named or bad[0]
                again = on[on.index(first):]  # each needs the one before it
                run["jobs"] = [self._job(j["id"] + 1000, j["name"]) if j["name"] in again else j for j in run["jobs"]]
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
