"""A fake GitHub whose one repository is a real Git repository on this computer.

Commits, trees, comparisons and merges are done by git itself, so the tests of going back to a
version compare real files.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
from pathlib import Path

import httpx

from tests.conftest import FakeGitHub

WORKFLOW = ".github/workflows/pass-agent.yml"
EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
WHO = {
    f"GIT_{who}_{what}": value
    for who in ("AUTHOR", "COMMITTER")
    for what, value in (("NAME", "Octo Cat"), ("EMAIL", "octo@example.com"))
}


class GitGitHub(FakeGitHub):
    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder = folder
        self.pulls: dict[int, dict] = {}
        self.fail_production = False
        self.before_merge = None  # called once, right before GitHub merges
        self.merge_answer_lost = False
        # What Claude does: gets the files of the branch and returns what they should be.
        self.claude = self.anything
        self.known: dict[tuple, str] = {}  # answers about objects, which never change
        self.git("init", "-q", "-b", "trunk", "--template=")

    def anything(self, files: dict[str, str]) -> dict[str, str]:
        return files | {"claude.txt": f"run {len(self.runs)}"}

    # --- The repository ---

    def _ref(self, name: str) -> Path:
        return self.folder / ".git" / "refs" / "heads" / name

    def sha(self, ref: str) -> str | None:
        """The commit of a branch or of a sha. Starting git for this would make the tests slow."""
        if re.fullmatch(r"[0-9a-f]{40}", ref):
            return ref if self._look("cat-file", "-t", ref) == "commit" else None
        file = self._ref(ref)
        return file.read_text().strip() if file.is_file() else None

    def point(self, branch: str, sha: str) -> None:
        self._ref(branch).parent.mkdir(parents=True, exist_ok=True)
        self._ref(branch).write_text(sha + "\n")

    def _look(self, *args: str, strip: bool = True) -> str | None:
        """git's answer about objects given by their full sha. None: there is no such object."""
        if (key := (*args, strip)) not in self.known:
            try:
                self.known[key] = self.git(*args, strip=strip)
            except subprocess.CalledProcessError:
                return None
        return self.known[key]

    def git(self, *args: str, stdin: bytes | None = None, index="index", strip=True) -> str:
        env = os.environ | WHO | {"GIT_INDEX_FILE": str(self.folder / ".git" / index)}
        env |= {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        done = subprocess.run(["git", *args], cwd=self.folder, env=env, input=stdin, capture_output=True)
        if done.returncode:
            raise subprocess.CalledProcessError(done.returncode, args, done.stdout, done.stderr)
        out = done.stdout.decode(errors="surrogateescape")
        return out.rstrip("\n") if strip else out

    def has(self, ref: str) -> bool:
        return self.sha(ref) is not None

    def tree(self, ref: str = "trunk") -> dict[str, tuple[str, str]]:
        """path → mode and sha of every file."""
        lines = self._look("ls-tree", "-r", "-z", self.sha(ref) or self.git("rev-parse", ref)).split("\0")
        found = [re.match(r"(\d+) \w+ (\w+)\t(.*)", line, re.S).groups() for line in lines if line]
        return {path: (mode, sha) for mode, sha, path in found}

    def read(self, ref: str = "trunk") -> dict[str, str]:
        """path → text of every file."""
        files = {k: sha for k, (mode, sha) in self.tree(ref).items() if mode != "160000"}
        return {path: self._look("cat-file", "blob", sha, strip=False) for path, sha in files.items()}

    def write(self, files: dict, modes: dict[str, str] | None = None, onto: str = "") -> str:
        """A tree with these files, and the others of `onto`. None leaves a file out."""
        self.git("read-tree", onto or "--empty", index="tmp-index")
        lines = []
        for path, content in files.items():
            if content is None:
                lines.append(f"0 {'0' * 40}\t{path}")
                continue
            data = content if isinstance(content, bytes) else content.encode(errors="surrogateescape")
            sha = self.git("hash-object", "-w", "--stdin", stdin=data)
            lines.append(f"{(modes or {}).get(path, '100644')} {sha}\t{path}")
        listed = "\0".join(lines).encode()
        self.git("update-index", "-z", "--add", "--index-info", stdin=listed, index="tmp-index")
        return self.git("write-tree", index="tmp-index")

    def commit(self, tree: str, message: str, *parents: str) -> str:
        options = [x for p in parents for x in ("-p", p)]
        return self.git("commit-tree", tree, *options, stdin=message.encode())

    def push(self, message: str, files: dict, branch: str = "trunk") -> str:
        """Somebody commits without Pass: `files` change, None removes one."""
        parents = [self.sha(branch)] if self.has(branch) else []
        sha = self.commit(self.write(files, onto=parents[0] if parents else ""), message, *parents)
        self.point(branch, sha)
        return sha

    # --- Claude's runs ---

    def _advance(self, run: dict) -> None:
        before = run["status"]
        super()._advance(run)
        done = before != "completed" and run["conclusion"] == "success"
        if done and self.claude_commits:
            now = self.read(run["branch"])
            after = self.claude(dict(now))
            changes = {p: after.get(p) for p in now.keys() | after.keys() if now.get(p) != after.get(p)}
            if changes:
                self.push("pass: apply requested changes", changes, run["branch"])

    # --- The API ---

    def _files_of(self, old: str, new: str) -> list[dict]:
        out = []
        listed = self._look("diff-tree", "-r", "-z", "--name-status", "--no-renames", old, new)
        parts = [p for p in listed.split("\0") if p]
        for status, path in zip(parts[::2], parts[1::2]):
            patch = self._look("diff", old, new, "--", path)
            hunks = patch[patch.index("\n@@") + 1 :] if "\n@@" in patch else None
            name = {"A": "added", "D": "removed"}.get(status, "modified")
            out.append(
                {"filename": path, "status": name, "additions": 1, "deletions": 1}
                | ({"patch": hunks} if hunks else {})
            )
        return out

    def _merge(self, head: str) -> str | None:
        """The tree that merging `head` gives. None: a conflict."""
        merged = self._look("merge-tree", "--write-tree", self.sha("trunk"), head)
        return merged.split("\n")[0] if merged else None

    def _pull(self, number: int) -> dict:
        pull = self.pulls[number]
        head = self.sha(pull["branch"])
        merged = bool(pull["merge_commit_sha"])
        return {
            "number": number,
            "state": pull["state"],
            "merged": merged,
            "merged_at": "2026-01-01T10:00:00Z" if merged else None,
            "mergeable": self._merge(head) is not None if pull["state"] == "open" else None,
            "merge_commit_sha": pull["merge_commit_sha"],
            "head": {"sha": head},
        }

    def _repo_api(self, login: str, request: httpx.Request) -> httpx.Response:
        rest = request.url.path.split("/")[4:]
        path, query = "/".join(rest), request.url.params
        body = json.loads(request.content) if request.content else {}
        answer = self._git_api(request.method, rest, path, query, body)
        if answer is None:
            return super()._repo_api(login, request)
        self.calls.append((login, request.method, request.url.path))
        status, data = answer
        return httpx.Response(status, json=data)

    def _git_api(self, method, rest, path, query, body) -> tuple[int, object] | None:
        lost = 404, {"message": "Not Found"}
        match method, rest:
            case "GET", ["git", "ref", "heads", *name]:
                branch = "/".join(name)
                if not self.has(branch):
                    return lost
                return 200, {"object": {"sha": self.sha(branch)}}
            case "POST", ["git", "refs"]:
                branch = body["ref"].removeprefix("refs/heads/")
                if self.has(branch):
                    return 422, {"message": "Reference already exists"}
                self.point(branch, body["sha"])
                self.branches[branch] = body["sha"]  # the runs look here whether there is one
                return 201, {}
            case "PATCH", ["git", "refs", "heads", *name]:
                branch = "/".join(name)
                assert branch.startswith("pass/")  # history of the site is never rewritten
                self.point(branch, body["sha"])
                return 200, {}
            case "GET", ["git", "commits", sha]:
                if not self.has(sha):
                    return lost
                parents = self._look("log", "-1", "--format=%P", sha).split()
                tree = self._look("rev-parse", sha + "^{tree}")
                return 200, {"sha": sha, "tree": {"sha": tree}, "parents": [{"sha": p} for p in parents]}
            case "POST", ["git", "commits"]:
                return 201, {"sha": self.commit(body["tree"], body["message"], *body["parents"])}
            case "GET", ["git", "trees", sha]:
                options = ["-r", "-t"] if query.get("recursive") else []
                entries = []
                for line in self._look("ls-tree", "-z", *options, sha).split("\0"):
                    if line:
                        mode, kind, entry, name = re.match(r"(\d+) (\w+) (\w+)\t(.*)", line, re.S).groups()
                        entries.append({"path": name, "mode": mode, "type": kind, "sha": entry, "url": "x"})
                return 200, {"sha": sha, "tree": entries, "truncated": False}
            case "POST", ["git", "trees"]:
                assert body["tree"] and set(body) == {"tree"}
                lines = [f"{e['mode']} {e['type']} {e['sha']}\t{e['path']}" for e in body["tree"]]
                return 201, {"sha": self.git("mktree", "-z", stdin="\0".join(lines).encode())}
            case "GET", ["commits"]:
                page, size = int(query["page"]), int(query["per_page"])
                shas = self.git("log", "--topo-order", "--format=%H", query["sha"]).split()
                return 200, [self._commit(s) for s in shas[(page - 1) * size : page * size]]
            case "GET", ["commits", sha]:
                parent = self._look("log", "-1", "--format=%P", sha).split()[:1] or [EMPTY]
                return 200, {"files": self._files_of(parent[0], sha)}
            case "GET", ["compare", *spec]:
                old, new = "/".join(spec).split("...")
                if not (self.has(old) and self.has(new)):
                    return lost
                return 200, {"files": self._files_of(self._look("merge-base", self.sha(old), self.sha(new)), self.sha(new))}
            case "GET", ["contents", *name]:
                if not self.has(query["ref"]):
                    return lost
                sha = self.tree(query["ref"]).get("/".join(name), (None, None))[1]
                if sha is None:
                    return lost
                content = self.git("cat-file", "blob", sha, strip=False)
                return 200, {"content": base64.b64encode(content.encode()).decode(), "sha": sha}
            case "PUT", ["contents", *name]:
                sha = self.push(
                    body["message"],
                    {"/".join(name): base64.b64decode(body["content"]).decode()},
                    body["branch"],
                )
                return 200, {"commit": {"sha": sha}}
            case "GET", ["pulls"]:
                branch = query["head"].split(":")[1]
                found = [
                    self._pull(n)
                    for n, p in reversed(self.pulls.items())
                    if p["branch"] == branch and query["state"] in ("all", p["state"])
                ]
                return 200, found
            case "POST", ["pulls"]:
                assert body["base"] == "trunk"
                number = len(self.pulls) + 1
                self.pulls[number] = {
                    "branch": body["head"], "state": "open", "merge_commit_sha": None, "body": body["body"],
                }
                return 201, self._pull(number)
            case "GET", ["pulls", number]:
                return (200, self._pull(int(number))) if int(number) in self.pulls else lost
            case "PATCH", ["pulls", number]:
                self.pulls[int(number)]["state"] = body["state"]
                return 200, {}
            case "PUT", ["pulls", number, "merge"]:
                pull = self.pulls[int(number)]
                if self.before_merge:
                    act, self.before_merge = self.before_merge, None
                    act()
                assert pull["state"] == "open" and body["sha"] == self.sha(pull["branch"])
                assert body["merge_method"] == "squash"
                tree = self._merge(body["sha"])
                if tree is None:
                    return 405, {"message": "Pull Request is not mergeable"}
                sha = self.commit(tree, body["commit_title"], self.sha("trunk"))
                self.point("trunk", sha)
                pull |= {"state": "closed", "merge_commit_sha": sha}
                if self.merge_answer_lost:
                    self.merge_answer_lost = False
                    raise httpx.ReadTimeout("the answer got lost")
                return 200, {"sha": sha}
            case "GET", ["deployments"]:
                sha = query.get("sha") or self.sha(query["ref"])
                kind = "Production" if query.get("sha") else "Preview"
                creator = {"login": "vercel[bot]"}
                return 200, [{"id": int(sha[:6], 16), "sha": sha, "environment": kind, "creator": creator}]
            case "GET", ["deployments", number, "statuses"]:
                merged = [p["merge_commit_sha"] or "" for p in self.pulls.values()]
                live = any(m and int(m[:6], 16) == int(number) for m in merged)
                state = "failure" if live and self.fail_production else self.preview
                return 200, [{"state": state, "environment_url": f"https://build-{number}.vercel.app"}]
        return None

    def _commit(self, sha: str) -> dict:
        author, parents, message = self._look("log", "-1", "--format=%an%x00%P%x00%B", sha).split("\0")
        return {
            "sha": sha,
            "html_url": f"https://github.com/octocat/a/commit/{sha}",
            "parents": [{"sha": p} for p in parents.split()],
            "commit": {"message": message.strip(), "author": {"name": author}},
        }
