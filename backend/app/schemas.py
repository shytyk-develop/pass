import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ClaudeEffort, ClaudeModel, RequestStatus


class RequestCreate(BaseModel):
    site_id: uuid.UUID
    text: str = Field(min_length=1, max_length=4000)
    model: ClaudeModel = ClaudeModel.sonnet
    effort: ClaudeEffort = ClaudeEffort.medium


class Revision(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    model: ClaudeModel = ClaudeModel.sonnet
    effort: ClaudeEffort = ClaudeEffort.medium


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ts: datetime
    source: str
    level: str
    text: str


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # Empty for runs from before they could be chosen.
    model: ClaudeModel | None
    effort: ClaudeEffort | None


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    status: RequestStatus
    branch: str | None
    preview_url: str | None
    pr_number: int | None
    run_url: str | None  # Claude's latest run on GitHub
    runs: list[RunOut]  # oldest first: the request itself, then every change to its draft
    stopping: bool  # stopped by the user, but GitHub has not confirmed it yet
    created_at: datetime
    events: list[EventOut]


class RequestSummaryOut(BaseModel):
    """A line of the site's history. GET /requests/{id} has the events."""

    id: uuid.UUID
    text: str
    status: RequestStatus
    stopping: bool
    created_at: datetime
    updated_at: datetime  # time of the last event


class RepoOut(BaseModel):
    id: int
    installation_id: int
    full_name: str
    private: bool
    default_branch: str
    homepage: str | None
    can_write: bool
    language: str | None
    pushed_at: datetime | None
    # What Pass has found in its files. is_site is None when they could not be read.
    stack: str | None
    is_site: bool | None
    icon: str | None  # the sha of its own icon, for /github/repos/{owner}/{name}/icon/{sha}


class ReposOut(BaseModel):
    repos: list[RepoOut]
    # Where to install Pass or give it more repositories; empty without GITHUB_APP_SLUG.
    install_url: str | None


GitHubId = Annotated[int, Field(ge=1, lt=2**63)]


class SiteCreate(BaseModel):
    installation_id: GitHubId
    repo_id: GitHubId
    # Left out: the repository's homepage on GitHub. Empty: the site has no address.
    production_url: str | None = Field(default=None, max_length=1000)


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    repo: str
    github_repo_id: int
    installation_id: int
    default_branch: str
    production_url: str | None


class AgentOut(BaseModel):
    # changed: the user has edited the file, and Pass asks before it replaces that.
    # blocked: GitHub does not let Pass merge its pull request.
    state: Literal["not_connected", "changed", "blocked", "needs_token", "ready"]
    secret_name: str  # the repository secret that the workflow reads
    # Why the token is needed again, when a run found that out.
    problem: Literal["missing", "rejected"] | None
    public: bool  # anyone can read the runs, and the tasks in them
    # The pull request that Pass could not merge, and GitHub's reason right after a try.
    pr_number: int | None
    pr_url: str | None
    reason: str | None


class FileChangeOut(BaseModel):
    filename: str
    additions: int
    deletions: int
    patch: str | None = None  # GitHub omits it for binary and very large files


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login: str
    name: str | None
    avatar_url: str | None
