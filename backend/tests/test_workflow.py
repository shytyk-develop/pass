"""The workflow file itself: its scripts run here in a real shell on real repositories.

The agent is not here. Its place is taken by a function that changes the project, or by a patch that no
honest first job would hand over.
"""
import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from app.agent_setup import WORKFLOW
from app.claude_run import ASK_OPENAI_JOB, reason_in
from app.models import AgentRun
from app.providers import API_KEY, PROVIDERS, SUBSCRIPTION

DOC = yaml.safe_load(WORKFLOW)
JOBS = DOC["jobs"]
PATH = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"
STAMP = "2026-01-01T10:02:03.1234567Z "
BRANCH = "pass/req-1"
COMMANDS = "_actions/google-github-actions/run-gemini-cli/v0.1.22/.github/commands"

needs_jq = pytest.mark.skipif(not shutil.which("jq"), reason="jq is not installed")


def step(job: str, name: str) -> dict:
    return next(s for s in JOBS[job]["steps"] if name in s.get("name", s.get("uses", "")))


def shell(script: str, cwd: Path, **env: str) -> subprocess.CompletedProcess:
    """As GitHub runs a step that does not name its shell."""
    env = {"PATH": PATH, "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1", **DOC["env"], **env}
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=env, capture_output=True, text=True)


def git(cwd: Path, *args: str, **kwargs) -> str:
    who = ["-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "init.defaultBranch=trunk"]
    env = {"PATH": PATH, "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1"}
    done = subprocess.run(["git", *who, *args], cwd=cwd, env=env, capture_output=True, check=True, **kwargs)
    return done.stdout.decode(errors="surrogateescape")


FAKE_TOKEN = "ghp_" + "a1B2" * 9


class Runner:
    """Both jobs on a repository with a draft branch. Nothing in one job sees the other's folder."""

    def __init__(self, folder: Path, files: dict[str, str]) -> None:
        self.folder = folder
        self.origin = folder / "origin.git"
        first = folder / "first"
        git(folder, "init", "-q", "--bare", str(self.origin))
        git(folder, "init", "-q", str(first))
        for name, text in files.items():
            (first / name).parent.mkdir(parents=True, exist_ok=True)
            (first / name).write_text(text)
        git(first, "add", "-A", "-f")
        git(first, "commit", "-q", "-m", "start")
        git(first, "push", "-q", str(self.origin), f"HEAD:refs/heads/{BRANCH}")
        self.base = git(first, "rev-parse", "HEAD").strip()

    def clone(self, job: str) -> tuple[Path, Path]:
        work, temp = self.folder / job / "work", self.folder / job / "_temp"
        temp.mkdir(parents=True)
        git(self.folder, "clone", "-q", "--branch", BRANCH, str(self.origin), str(work))
        return work, temp

    def agent(self, change, provider: str = "claude") -> tuple[subprocess.CompletedProcess, Path | None]:
        """The first job, with `change` for the agent. Returns the patch that it hands over, if any."""
        work, temp = self.clone("agent")
        commands = self.folder / "agent" / COMMANDS
        commands.mkdir(parents=True)
        (commands / "review.toml").write_text("prompt = 'the action’s own'\n")
        env = {
            "RUNNER_TEMP": str(temp),
            "GITHUB_WORKSPACE": str(work),
            "GITHUB_OUTPUT": str(temp / "output"),
            "PROVIDER": provider,
        }
        assert shell(step("agent", "Remember the start")["run"], work, **env).returncode == 0
        assert (temp / "output").read_text() == f"base={self.base}\n"
        change(work)
        done = shell(step("agent", "Pack the changes")["run"], work, **env)
        packed = "patch=yes" in (temp / "output").read_text()
        return done, temp / "pass.patch" if packed else None

    def save(self, patch: Path | str | bytes) -> subprocess.CompletedProcess:
        """The second job."""
        work, temp = self.clone("save")
        (temp / "pass-changes").mkdir()
        data = patch.read_bytes() if isinstance(patch, Path) else patch
        data = data.encode() if isinstance(data, str) else data
        (temp / "pass-changes" / "pass.patch").write_bytes(data)
        return shell(
            step("save", "Save changes")["run"],
            work,
            RUNNER_TEMP=str(temp),
            BRANCH=BRANCH,
            GITHUB_ACTOR="octocat",
            GITHUB_ACTOR_ID="1",
        )

    @property
    def pushed(self) -> bool:
        return git(self.origin, "rev-parse", BRANCH).strip() != self.base

    def tree(self) -> dict[str, str]:
        """path → mode of what is in the draft branch now."""
        lines = git(self.origin, "ls-tree", "-r", "-z", BRANCH).split("\0")
        return {line.split("\t", 1)[1]: line[:6] for line in lines if line}

    def read(self, name: str) -> str:
        return git(self.origin, "show", f"{BRANCH}:{name}")


@pytest.fixture
def runner(tmp_path) -> Runner:
    return Runner(
        tmp_path,
        {
            "index.html": "<h1>Hello</h1>\n",
            "old.txt": f"an example that was there: {FAKE_TOKEN}\nsecond line\n",
            ".github/workflows/deploy.yml": "on: push\n",
        },
    )


def reason(done: subprocess.CompletedProcess) -> tuple[str, str | None]:
    """The reason that a job gives, and the file it names."""
    assert done.returncode != 0
    word, *file = done.stdout.splitlines()[-1].removeprefix("pass-reason: ").split(" ")
    return word, base64.b64decode(file[0]).decode() if file else None


# --- An honest change gets through --------------------------------------------------------


def test_every_kind_of_change_arrives(runner):
    names = ["with space.txt", "привет.txt", "tab\there.txt", "line\nbreak.txt", 'quote".txt', "-dash.txt"]

    def change(work: Path) -> None:
        (work / "index.html").write_bytes(b"<h1>Bye</h1>\r\nno newline at the end")
        (work / "old.txt").unlink()
        (work / "image.png").write_bytes(bytes(range(256)) * 20)
        (work / "run.sh").write_text("#!/bin/sh\n")
        (work / "run.sh").chmod(0o755)
        (work / "empty.txt").touch()
        for name in names:
            (work / name).write_text(name)

    done, patch = runner.agent(change)
    assert done.returncode == 0, done.stderr
    saved = runner.save(patch)
    assert saved.returncode == 0, saved.stdout + saved.stderr
    tree = runner.tree()
    assert set(tree) == {
        "index.html", "image.png", "run.sh", "empty.txt", ".github/workflows/deploy.yml", *names
    }  # fmt: skip
    assert tree["run.sh"] == "100755" and tree["image.png"] == "100644"
    assert runner.read("index.html") == "<h1>Bye</h1>\r\nno newline at the end"
    log = git(runner.origin, "log", "-1", "--format=%an|%ae|%s|%P", BRANCH).strip()
    who = "octocat|1+octocat@users.noreply.github.com"
    assert log == f"{who}|pass: apply requested changes|{runner.base}"


@pytest.mark.parametrize("provider", [p.id for p in PROVIDERS])
def test_no_changes_no_patch(runner, provider):
    done, patch = runner.agent(lambda work: None, provider)
    assert done.returncode == 0 and patch is None
    assert JOBS["save"]["if"] == "needs.agent.outputs.patch == 'yes'"


def test_git_of_the_project_is_not_trusted(runner):
    """An agent that writes files can write Git's settings too, and those can start programs."""

    def change(work: Path) -> None:
        (work / "index.html").write_text("new\n")
        with (work / ".git" / "config").open("a") as config:
            config.write(f'[core]\n\tfsmonitor = "touch {work.parent}/started; false"\n')
            config.write(f'[diff]\n\texternal = "touch {work.parent}/started; false"\n')
        (work / ".gitattributes").write_text("*.html filter=evil\n")
        hook = work / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {work.parent}/started\n")
        hook.chmod(0o755)

    done, patch = runner.agent(change)
    assert done.returncode == 0 and runner.save(patch).returncode == 0
    assert runner.read("index.html") == "new\n"
    assert not (runner.folder / "agent" / "started").exists()


# --- Files of the action itself -----------------------------------------------------------


def the_action(work: Path) -> None:
    """What run-gemini-cli puts into the project on its own."""
    (work / ".gemini" / "commands").mkdir(parents=True, exist_ok=True)
    shutil.copy(work.parent / COMMANDS / "review.toml", work / ".gemini" / "commands")
    (work / "gemini-artifacts").mkdir()
    for name in ("stdout", "stderr", "telemetry"):
        (work / "gemini-artifacts" / f"{name}.log").write_text("{}\n")


def test_files_of_the_action_are_not_the_agents(runner):
    def change(work: Path) -> None:
        the_action(work)
        (work / "index.html").write_text("new\n")

    done, patch = runner.agent(change, "gemini")
    assert done.returncode == 0, done.stderr
    assert runner.save(patch).returncode == 0
    assert set(runner.tree()) == {"index.html", "old.txt", ".github/workflows/deploy.yml"}


def test_the_action_alone_is_no_change(runner):
    done, patch = runner.agent(the_action, "gemini")
    assert done.returncode == 0 and patch is None


def test_the_action_over_a_file_of_the_project(tmp_path):
    """The project has a command of the same name. The action overwrites it, and it stays as it was."""
    runner = Runner(tmp_path, {".gemini/commands/review.toml": "mine\n", "a.txt": "a\n"})

    def change(work: Path) -> None:
        the_action(work)
        (work / "a.txt").write_text("b\n")

    done, patch = runner.agent(change, "gemini")
    assert done.returncode == 0 and runner.save(patch).returncode == 0
    assert runner.read(".gemini/commands/review.toml") == "mine\n" and runner.read("a.txt") == "b\n"


@pytest.mark.parametrize(
    "file",
    [
        ".gemini/commands/review.toml",  # the action's own, changed afterwards
        ".gemini/commands/mine.toml",
        ".gemini/settings.json",
        "gemini-artifacts/notes.txt",
    ],
)
def test_the_agents_own_files_there_are_refused(runner, file):
    def change(work: Path) -> None:
        the_action(work)
        (work / file).write_text("changed by the agent\n")

    done, patch = runner.agent(change, "gemini")
    assert done.returncode == 0
    assert reason(runner.save(patch)) == ("agent_settings", file) and not runner.pushed


def test_nobody_else_may_leave_such_files(runner):
    done, patch = runner.agent(the_action, "openai")
    assert reason(runner.save(patch))[0] == "agent_settings" and not runner.pushed


# --- Patches that must not get through ----------------------------------------------------


def new_file(name: str, mode: str = "100644", line: str = "x") -> str:
    return (
        f"diff --git a/{name} b/{name}\nnew file mode {mode}\n--- /dev/null\n+++ b/{name}\n"
        f"@@ -0,0 +1 @@\n+{line}\n"
    )


RENAMED = """diff --git a/{0} b/{1}
similarity index 100%
rename from {0}
rename to {1}
"""
SUBMODULE = """diff --git a/lib b/lib
new file mode 160000
--- /dev/null
+++ b/lib
@@ -0,0 +1 @@
+Subproject commit 1111111111111111111111111111111111111111
"""
BECOMES_LINK = """diff --git a/index.html b/index.html
deleted file mode 100644
--- a/index.html
+++ /dev/null
@@ -1 +0,0 @@
-<h1>Hello</h1>
diff --git a/index.html b/index.html
new file mode 120000
--- /dev/null
+++ b/index.html
@@ -0,0 +1 @@
+/etc/passwd
\\ No newline at end of file
"""
THROUGH_LINK = new_file("out", "120000", "/tmp") + new_file("out/evil.txt")


@pytest.mark.parametrize(
    "patch, word, file",
    [
        (new_file("link", "120000", "/etc/passwd"), "link", "link"),
        (BECOMES_LINK, "link", "index.html"),
        (SUBMODULE, "link", "lib"),
        (new_file("../evil.txt"), "outside", "../evil.txt"),
        (new_file("a/../../evil.txt"), "outside", "a/../../evil.txt"),
        (new_file("/etc/evil.txt"), "outside", "/etc/evil.txt"),
        (new_file(".git/config"), "git_file", ".git/config"),
        (new_file(".GIT/hooks/pre-push", "100755"), "git_file", ".GIT/hooks/pre-push"),
        (new_file("sub/.git/config"), "git_file", "sub/.git/config"),
        (new_file(".github/workflows/evil.yml"), "workflow_file", ".github/workflows/evil.yml"),
        (new_file(".GitHub/Workflows/evil.yml"), "workflow_file", ".GitHub/Workflows/evil.yml"),
        (
            RENAMED.format(".github/workflows/deploy.yml", "deploy.yml"),
            "workflow_file",
            ".github/workflows/deploy.yml",
        ),
        (RENAMED.format("index.html", ".github/workflows/a.yml"), "workflow_file", ".github/workflows/a.yml"),
        (new_file(".claude/settings.json"), "agent_settings", ".claude/settings.json"),
        (new_file(".codex/config.toml"), "agent_settings", ".codex/config.toml"),
        (new_file(".gemini/settings.json"), "agent_settings", ".gemini/settings.json"),
        (new_file("web/.agents/skills/a.md"), "agent_settings", "web/.agents/skills/a.md"),
        (new_file(".mcp.json"), "agent_settings", ".mcp.json"),
        (new_file("ok.txt") + new_file(".claude/a"), "agent_settings", ".claude/a"),
        (new_file("git~1/config"), "broken_patch", None),
        (new_file("index.html"), "broken_patch", None),  # it exists already
        ("not a patch at all", "broken_patch", None),
        ("", "broken_patch", None),
        ("x" * 5_242_881, "too_large", None),
        ("".join(new_file(f"{n}.txt") for n in range(501)), "too_many_files", None),
        (new_file("a.js", line=f"key = '{FAKE_TOKEN}'"), "secret_found", "a.js"),
    ],
)
def test_harmful_patches_are_refused(runner, patch, word, file):
    done = runner.save(patch)
    assert reason(done) == (word, file) and not runner.pushed
    assert "a1B2" not in done.stdout + done.stderr


def test_nothing_is_written_through_a_link(runner, tmp_path):
    done = runner.save(THROUGH_LINK)
    assert done.returncode != 0 and not runner.pushed
    assert not Path("/tmp/evil.txt").exists()


def test_as_many_files_as_allowed(runner):
    done = runner.save("".join(new_file(f"{n}.txt") for n in range(500)))
    assert done.returncode == 0 and runner.pushed


def test_a_large_change_does_not_leave_the_first_job(runner):
    done, patch = runner.agent(lambda work: (work / "big.bin").write_bytes(os.urandom(5_300_000)))
    assert reason(done) == ("too_large", None) and patch is None


def test_a_moved_branch_is_not_overwritten(runner):
    done, patch = runner.agent(lambda work: (work / "index.html").write_text("new\n"))
    work, _ = runner.clone("somebody")
    git(work, "commit", "-q", "--allow-empty", "-m", "somebody else")
    git(work, "push", "-q", "origin", f"HEAD:{BRANCH}")
    now = git(runner.origin, "rev-parse", BRANCH)
    save, _ = runner.clone("save")  # what the job checks out is the commit it was made from
    git(save, "checkout", "-q", runner.base)
    temp = runner.folder / "save" / "_temp"
    (temp / "pass-changes").mkdir()
    shutil.copy(patch, temp / "pass-changes" / "pass.patch")
    env = {"RUNNER_TEMP": str(temp), "BRANCH": BRANCH, "GITHUB_ACTOR": "o", "GITHUB_ACTOR_ID": "1"}
    assert shell(step("save", "Save changes")["run"], save, **env).returncode != 0
    assert git(runner.origin, "rev-parse", BRANCH) == now


# --- Nothing secret is saved --------------------------------------------------------------

SECRETS = [
    *(prefix + "a1B2" * 9 for prefix in ("sk-ant-", "ghp_", "gho_", "ghs_", "ghu_", "github_pat_")),
    *(prefix + "a1B2_-" * 12 for prefix in ("sk-proj-", "sk-svcacct-", "sk-admin-")),
    "sk-" + "a1B2" * 5 + "T3BlbkFJ" + "a1B2" * 5,
    "AIza" + "a1B2_-9" * 5,
    "AQ.Ab" + "a1B2_-" * 8,
]


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("line", ['const key = "{}";', "{}", "KEY={}"])
def test_a_secret_stops_both_jobs(runner, secret, line):
    text = line.format(secret)
    done, patch = runner.agent(lambda work: (work / "new.js").write_text(f"x\n{text}\n"))
    assert reason(done) == ("secret_found", "new.js") and patch is None
    saved = runner.save(new_file("новый файл.js", line=text))
    assert reason(saved) == ("secret_found", "новый файл.js") and not runner.pushed
    for output in (done, saved):
        assert "a1B2" not in output.stdout + output.stderr


@pytest.mark.parametrize("how", ["binary", "gitattributes", "file name", "empty file", "ignored by diff"])
def test_a_secret_cannot_hide(runner, how):
    def change(work: Path) -> None:
        if how == "binary":
            (work / "a.bin").write_bytes(b"\x00\xff\xfe " + SECRETS[0].encode() + b"\x00")
        elif how in ("file name", "empty file"):
            (work / f"{SECRETS[1]}.txt").write_text("x\n" if how == "file name" else "")
        else:
            rule = "-diff" if how == "gitattributes" else "binary"
            (work / ".gitattributes").write_text(f"*.js {rule}\n")
            (work / "a.js").write_text(SECRETS[3])

    done, patch = runner.agent(change)
    word, file = reason(done)
    assert word == "secret_found" and patch is None
    assert "a1B2" not in done.stdout + done.stderr + (file or "")


@pytest.mark.parametrize(
    "name, text",
    [
        ("new.js", "keys start with sk-ant-, sk-proj- or ghp_, as ghp_…\n"),
        ("old.txt", "second line\n"),  # takes a token out
        ("old.txt", f"an example that was there: {FAKE_TOKEN}\n2\n"),
        ("a.css", ".helpdesk-admin-dashboard-navigation-item {}\n.task-proj-overview-with-long-name {}\n"),
        ("a.js", "t(FAQ.AbcdefghijklmnopqrstuvwxyzAbcdefgh)\n"),
    ],
)
def test_other_changes_are_saved(runner, name, text):
    done, patch = runner.agent(lambda work: (work / name).write_text(text))
    assert done.returncode == 0, done.stdout + done.stderr
    assert runner.save(patch).returncode == 0 and runner.pushed


# --- What Pass sends ----------------------------------------------------------------------

GOOD = {"BRANCH": "pass/req-1a", "MODEL": "gpt-6.2-sol", "EFFORT": "high", "HAS_KEY": "true"}


@pytest.mark.parametrize(
    "bad, output",
    [
        ({}, None),
        ({"EFFORT": ""}, None),
        *[({"MODEL": m.id}, None) for p in PROVIDERS for m in p.models],
        ({"HAS_KEY": "false"}, "pass-reason: no_key"),
        ({"BRANCH": "main"}, "::error::Invalid branch name"),
        ({"BRANCH": "pass/req-1\nx"}, "::error::Invalid branch name"),
        ({"MODEL": ""}, "::error::Invalid model name"),
        ({"MODEL": "--yolo"}, "::error::Invalid model name"),
        ({"MODEL": "sonnet --max-turns 999"}, "::error::Invalid model name"),
        ({"MODEL": "sonnet\n--max-turns 999"}, "::error::Invalid model name"),
        ({"MODEL": "$(id)"}, "::error::Invalid model name"),
        ({"MODEL": "a" * 65}, "::error::Invalid model name"),
        ({"EFFORT": 'high"'}, "::error::Invalid effort"),
        ({"EFFORT": "High"}, "::error::Invalid effort"),
    ],
)
def test_the_format_is_checked_first(tmp_path, bad, output):
    done = shell(step("agent", "Check what Pass asks for")["run"], tmp_path, **(GOOD | bad))
    assert (done.returncode, done.stdout.strip()) == ((1, output) if output else (0, ""))
    assert JOBS["agent"]["steps"][0] == step("agent", "Check what Pass asks for")


def test_inputs_reach_a_shell_only_as_variables():
    for job in JOBS.values():
        for s in job["steps"]:
            assert "${{" not in s.get("run", "")
    assert "${{" not in DOC["env"]["CHECK_FOR_SECRETS"]


# --- Who gets what ------------------------------------------------------------------------


def secrets_in(value) -> set[str]:
    return set(re.findall(r"secrets\.(\w+)", json.dumps(value)))


def test_the_agent_cannot_write_to_the_repository():
    assert DOC["permissions"] == {}
    assert {name: job["permissions"] for name, job in JOBS.items()} == {
        "agent": {"contents": "read"},
        "save": {"contents": "write"},
        "ask_openai": {},
        "questions": {},
        "google": {},
        "answers": {},
        "research": {},
        "review": {"contents": "read"},
    }
    assert step("agent", "actions/checkout")["with"]["persist-credentials"] is False


def test_every_step_sees_only_its_own_key():
    action = {"claude": "claude-code-action", "openai": "codex-action", "gemini": "run-gemini-cli"}
    for provider in PROVIDERS:
        s = step("agent", action[provider.id])
        assert s["if"] == f"inputs.provider == '{provider.id}'"
        assert secrets_in(s) - {"GITHUB_TOKEN"} == {k.secret for k in provider.keys}
        assert secrets_in(s.get("env", {})) == set()
    others = [s for s in JOBS["agent"]["steps"] if "uses" not in s]
    for s in others:
        for expression in re.findall(r"secrets\.\w+(.{6})", json.dumps(s)):
            assert expression == " != ''"  # only whether it is there
    assert secrets_in(JOBS["save"]) == set()
    assert secrets_in(JOBS["ask_openai"]) == {"OPENAI_API_KEY"}


def test_the_paid_key_of_claude_has_to_be_chosen():
    given = step("agent", "claude-code-action")["with"]
    for secret, auth in (("claude_code_oauth_token", SUBSCRIPTION), ("anthropic_api_key", API_KEY)):
        name = next(k.secret for k in PROVIDERS[0].keys if k.auth == auth)
        assert given[secret] == f"${{{{ inputs.auth == '{auth}' && secrets.{name} || '' }}}}"
    # `on` is a word for true in YAML.
    assert DOC[True]["workflow_dispatch"]["inputs"]["auth"]["default"] == SUBSCRIPTION


def test_the_file_knows_every_provider_and_no_model():
    inputs = DOC[True]["workflow_dispatch"]["inputs"]
    assert inputs["provider"]["options"] == [p.id for p in PROVIDERS]
    assert inputs["model"]["type"] == inputs["effort"]["type"] == "string"
    for m in (m for p in PROVIDERS for m in p.models):
        assert not re.search(rf"\b{re.escape(m.id)}\b", WORKFLOW)


def test_claude_stays_in_the_project():
    args = step("agent", "claude-code-action")["with"]["claude_args"]
    flags = dict(line.split(" ", 1) for line in args.splitlines() if line.startswith("--"))
    assert flags["--model"] == "${{ inputs.model }}"
    assert "${{ inputs.effort && format('--effort {0}', inputs.effort) || '' }}" in args
    assert flags["--tools"] == "Read,Edit,Write,Glob,Grep"
    denied = flags["--disallowedTools"].strip('"').split(",")
    assert denied == ["Bash", "WebFetch", "WebSearch", "Read(./.git/**)"]
    assert json.loads(flags["--settings"].strip("'"))["permissions"] == {
        "blockReadsOutsideWorkingDirectories": True,
        "blockWritesOutsideWorkingDirectories": True,
    }
    # Read without a path would open every file on the runner.
    assert "--allowedTools" not in flags


def test_codex_stays_in_the_project(tmp_path):
    import tomllib

    env = {"RUNNER_TEMP": str(tmp_path), "GITHUB_WORKSPACE": "/home/runner/work/a/a"}
    assert shell(step("agent", "Keep Codex")["run"], tmp_path, **env).returncode == 0
    config = tomllib.loads((tmp_path / "codex-home" / "config.toml").read_text())
    assert config == {
        "approval_policy": "never",
        "web_search": "disabled",
        "projects": {"/home/runner/work/a/a": {"trust_level": "untrusted"}},
        "permissions": {
            "pass": {
                "extends": ":workspace",
                "filesystem": {
                    ":root": "deny", ":minimal": "read", ":tmpdir": "deny", ":slash_tmp": "deny"
                },
            }
        },
    }  # fmt: skip
    given = step("agent", "codex-action")["with"]
    assert (given["permission-profile"], given["safety-strategy"]) == ("pass", "drop-sudo")
    # After Codex the machine is not trusted: nothing that follows gets a key.
    steps = JOBS["agent"]["steps"]
    after = steps[steps.index(step("agent", "codex-action")) + 1 :]
    for s in after:
        assert not secrets_in(s) or s["if"] == "inputs.provider == 'gemini'"


@needs_jq
@pytest.mark.parametrize("effort", ["", "xhigh"])
def test_gemini_stays_in_the_project(tmp_path, effort):
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "sudo"
    fake.write_text(f'#!/bin/sh\ncase "$1" in tee) cat > {tmp_path}/settings.json;; esac\n')
    fake.chmod(0o755)
    script = step("agent", "Keep Gemini")["run"]
    env = {"PATH": f"{tmp_path}/bin:{PATH}", "MODEL": "gemini-4-neon", "EFFORT": effort}
    done = shell(script, tmp_path, **env)
    assert done.returncode == 0, done.stderr
    settings = json.loads((tmp_path / "settings.json").read_text())
    assert settings["tools"] == {
        "core": ["read_file", "list_directory", "glob", "grep_search", "write_file", "replace"]
    }
    assert settings["hooksConfig"] == settings["skills"] == settings["admin"]["mcp"] == {"enabled": False}
    assert settings["advanced"] == {"ignoreLocalEnv": True}
    if effort:
        [override] = settings["modelConfigs"]["customOverrides"]
        assert override["match"] == {"model": "gemini-4-neon"}
        thinking = override["modelConfig"]["generateContentConfig"]["thinkingConfig"]
        assert thinking == {"thinkingLevel": "XHIGH"}
    else:
        assert "modelConfigs" not in settings


# --- Why a run failed ---------------------------------------------------------------------


def words(output: str, provider: str, model: str) -> tuple[str, str | None]:
    """What the server makes of the line that a step has printed."""
    found = reason_in(
        "".join(f"{STAMP}{line}\n" for line in output.splitlines()),
        AgentRun(provider=provider, model=model),
        API_KEY,
    )
    return found.text, found.key_problem


@needs_jq
@pytest.mark.parametrize(
    "messages, word",
    [
        ([{"type": "assistant", "error": "rate_limit"}, {"type": "result"}], "rate_limit"),
        ([{"type": "assistant", "error": "model_not_found"}], "model_not_found"),
        ([{"type": "result", "subtype": "error_max_turns"}], "error_max_turns"),
        ([], "unknown"),
        (None, "unknown"),
    ],
)
def test_why_claude_stopped(messages, word, tmp_path):
    if messages is not None:
        (tmp_path / "claude-execution-output.json").write_text(json.dumps(messages))
    script = step("agent", "why Claude stopped")["run"]
    assert shell(script, tmp_path, RUNNER_TEMP=str(tmp_path)).stdout == f"pass-reason: {word}\n"


def google(code: int, status: str, message: str = "x", **more) -> str:
    return json.dumps({"error": {"code": code, "message": message, "status": status, **more}})


QUOTA = "You exceeded your current quota, please check your plan and billing details. limit: {}, model: a"


@pytest.mark.parametrize(
    "error, part, problem",
    [
        (google(400, "INVALID_ARGUMENT", details=[{"reason": "API_KEY_INVALID"}]), "didn’t accept", "rejected"),
        (google(401, "UNAUTHENTICATED"), "didn’t accept", "rejected"),
        (google(403, "PERMISSION_DENIED", "Your API key was reported as leaked."), "didn’t accept", "rejected"),
        (google(403, "PERMISSION_DENIED", "There is a billing issue"), "billing", None),
        (google(402, "FAILED_PRECONDITION", "Prepay credits are depleted"), "billing", None),
        (google(429, "RESOURCE_EXHAUSTED", QUOTA.format(20)), "limit is used up", None),
        (google(429, "RESOURCE_EXHAUSTED", QUOTA.format(0)), "isn’t available for your API key", None),
        (google(404, "NOT_FOUND"), "Gemini 4 Neon isn’t available", None),
        (google(503, "UNAVAILABLE"), "temporarily", None),
        (google(500, "INTERNAL"), "temporarily", None),
        ('{"error": {"type": "FatalTurnLimitedError", "message": "x", "code": 53}}', "too big", None),
        ("Something else went wrong", "Couldn’t find out why Gemini stopped", None),
        ("", "Couldn’t find out why Gemini stopped", None),
    ],
)
def test_why_gemini_stopped(tmp_path, error, part, problem):
    done = shell(step("agent", "why Gemini stopped")["run"], tmp_path, ERROR=error)
    assert done.returncode == 0, done.stderr
    text, found = words(done.stdout, "gemini", "gemini-4-neon")
    assert part in text and found == problem, done.stdout


@needs_jq
@pytest.mark.parametrize(
    "status, body, part, problem",
    [
        ("401", {"code": "invalid_api_key"}, "didn’t accept", "rejected"),
        ("429", {"code": "credit_balance_exhausted"}, "billing", None),
        ("429", {"code": None, "type": "insufficient_quota"}, "billing", None),
        ("429", {"code": "project_spend_limit_exceeded"}, "billing", None),
        ("429", {"code": "rate_limit_exceeded"}, "limit is used up", None),
        ("404", {"code": "model_not_found"}, "GPT-6.2 Sol isn’t available", None),
        ("503", {"code": "server_is_overloaded"}, "temporarily", None),
        ("500", "<html>", "temporarily", None),
        ("000", None, "temporarily", None),
        ("403", {"code": "unsupported_country_region_territory"}, "Couldn’t find out", None),
        ("200", {}, "Couldn’t find out why Codex stopped", None),
    ],
)
def test_why_codex_stopped(tmp_path, status, body, part, problem):
    """curl is replaced: it answers as OpenAI would, and writes down what it was asked."""
    answer = body if isinstance(body, str) else json.dumps({"error": body} if body else {"id": "a"})
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "curl"
    fake.write_text(
        "#!/bin/bash\n"
        f'printf "%s\\n" "$@" > {tmp_path}/args; cat > {tmp_path}/sent\n'
        'while [ $# -gt 0 ]; do case "$1" in -o) out=$2;; --config) cat "$2" > '
        f"{tmp_path}/config;; esac; shift; done\n"
        + (f"cat > \"$out\" <<'END'\n{answer}\nEND\n" if body is not None else "")
        + f"printf {status}\n"
        + ("exit 6\n" if status == "000" else "")
    )
    fake.chmod(0o755)
    key = "sk-proj-" + "a1B2" * 9
    env = {"PATH": f"{tmp_path}/bin:{PATH}", "RUNNER_TEMP": str(tmp_path), "MODEL": "gpt-6.2-sol"}
    done = shell(step("ask_openai", "tiny request")["run"], tmp_path, OPENAI_API_KEY=key + "\n", **env)
    assert done.returncode == 0, done.stderr
    text, found = words(done.stdout, "openai", "gpt-6.2-sol")
    assert part in text and found == problem, done.stdout
    assert json.loads((tmp_path / "sent").read_text())["model"] == "gpt-6.2-sol"
    assert (tmp_path / "config").read_text() == f'header = "Authorization: Bearer {key}"\n'
    assert key not in (tmp_path / "args").read_text() + done.stdout + done.stderr


def test_openai_is_asked_on_a_clean_machine():
    job = JOBS["ask_openai"]
    assert job["name"] == ASK_OPENAI_JOB
    assert job["if"] == "failure() && needs.agent.outputs.ask_openai == 'true'"
    assert not any("uses" in s for s in job["steps"])
    stopped = step("agent", "Codex stopped")
    assert stopped["if"] == "failure() && steps.codex.outcome == 'failure'"
