import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import RequestStatus
from app.providers import BY_ID, CLAUDE


class Choice(BaseModel):
    """Who does the work. What is left out is the usual: Claude, the provider's and the model's own."""

    provider: str = CLAUDE.id
    model: str = ""
    effort: str = ""  # stays empty for a model without such a setting

    @model_validator(mode="after")
    def _from_the_list(self) -> "Choice":
        provider = BY_ID.get(self.provider)
        if provider is None:
            raise ValueError("Pass doesn’t know this provider")
        model = provider.find(self.model if "model" in self.model_fields_set else provider.model)
        if model is None:
            raise ValueError(f"Pass doesn’t offer this {provider.name} model")
        effort = self.effort if "effort" in self.model_fields_set else model.effort
        if effort not in (model.efforts or ("",)):
            raise ValueError(f"{model.name} doesn’t have this effort level")
        self.model, self.effort = model.id, effort
        return self


class RequestCreate(Choice):
    site_id: uuid.UUID
    text: str = Field(min_length=1, max_length=4000)
    # Findings of the site's last GEO check that this is to fix. The agent is told all about them.
    finding_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)


class Approval(BaseModel):
    # The site's commit that the person was told about when they approved a draft made from an
    # earlier one. Without it such a draft is not shipped.
    seen: str | None = Field(default=None, max_length=64)


class Revision(Choice):
    # Make the draft again on top of the site as it is now, instead of changing it.
    update: bool = False
    text: str = Field(min_length=1, max_length=4000)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ts: datetime
    source: str
    level: str
    text: str


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    # Empty for runs from before they could be chosen.
    model: str | None
    effort: str | None
    drafted: bool  # its work is in the draft


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    status: RequestStatus
    branch: str | None
    preview_url: str | None
    pr_number: int | None
    run_url: str | None  # the latest run on GitHub
    runs: list[RunOut]  # oldest first: the request itself, then every change to its draft
    stopping: bool  # stopped by the user, but GitHub has not confirmed it yet
    restore: bool  # goes back to a version; no agent has a part in it
    merged: bool  # in the default branch, so approving again only checks on the deployment
    finding_ids: list[uuid.UUID]  # the GEO findings that it is to fix; doing it again takes them again
    created_at: datetime
    events: list[EventOut]


class DraftOut(BaseModel):
    changed: bool  # the site has changed since the draft was made
    conflict: bool  # in the same place as the draft, so it cannot be shipped as it is
    head: str  # the site's commit now, for Approval.seen


class RequestSummaryOut(BaseModel):
    """A line of the site's history. GET /requests/{id} has the events."""

    id: uuid.UUID
    text: str
    status: RequestStatus
    stopping: bool
    created_at: datetime
    updated_at: datetime  # time of the last event
    restore: bool
    version: int | None  # only if it went live
    view_url: str | None  # where the host keeps this version
    not_built: bool  # merged after the current version, but the site did not come up with it
    merged: bool
    # Who made the draft, or who is at work on the first one. Empty for a restore and very old requests.
    provider: str | None
    model: str | None


class RestoreStart(BaseModel):
    to: uuid.UUID | None  # the request of the version; None: the site as it was before Pass
    head: str = Field(min_length=1, max_length=64)  # RestorePlan.head, as confirmed


class CommitOut(BaseModel):
    sha: str
    title: str
    author: str | None
    url: str


class RestorePlan(BaseModel):
    name: str  # v3, or “before Pass”
    head: str
    undoes: list[int]  # version numbers
    not_built: list[str]  # texts of requests that were merged but never went live
    commits: list[CommitOut]  # that did not come from Pass, newest first
    more_commits: int
    complete: bool  # False: the history was rewritten or is too long to list those commits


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


class EffortOut(BaseModel):
    id: str
    name: str
    hint: str


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    hint: str
    efforts: list[str]  # ids, the least first; empty: the model has no such setting
    effort: str  # the usual one


class KeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    auth: str
    secret: str  # its name among the repository's secrets
    name: str
    billing: str
    note: str  # what one should know before using it; may be empty
    get_url: str | None


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    agent: str
    keys: list[KeyOut]
    models: list[ModelOut]
    model: str  # the usual one


class CatalogueOut(BaseModel):
    providers: list[ProviderOut]
    efforts: list[EffortOut]


class SiteProviderOut(BaseModel):
    id: str
    auth: str  # which of its keys
    ready: bool  # the user said that the key is there
    # Why the key is needed again, when a run found that out.
    problem: Literal["missing", "rejected"] | None


class KeyConfirm(BaseModel):
    provider: str = CLAUDE.id
    auth: str | None = None  # left out: the one the site uses already


class AgentOut(BaseModel):
    # changed: the user has edited the file, and Pass asks before it replaces that.
    # blocked: GitHub does not let Pass merge its pull request.
    # ready: the file is there, and at least one provider has a key.
    state: Literal["not_connected", "changed", "blocked", "needs_token", "ready"]
    providers: list[SiteProviderOut]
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
    build: bool = False  # it decides how the site is built: see app/build_files.py


class GeoCheckOut(BaseModel):
    check: str  # see app/geo/checks.py
    status: Literal["passed", "failed", "unknown"]
    note: str  # why it is unknown, or what else there is to say


class GeoBotOut(BaseModel):
    """A crawler that is not about search. Whether to let it in is up to the owner."""

    name: str
    use: Literal["training", "gemini"]
    allowed: bool


class GeoPlaceOut(BaseModel):
    url: str
    quote: str  # from the site: plain text, never markup


class GeoFindingOut(BaseModel):
    id: uuid.UUID
    check: str
    severity: Literal["blocker", "important", "nice"]
    title: str
    places: list[GeoPlaceOut]
    why: str
    fix: str
    fixable_by: Literal["agent", "needs_facts", "owner"]
    state: Literal["open", "working", "shipping", "draft", "merged", "published"]
    request_id: uuid.UUID | None  # the request that has it, unless it is open
    can_fix: bool


class GeoScanOut(BaseModel):
    checked_at: datetime
    address: str  # of the home page, after its redirects
    pages: int  # how many could be read
    checks: list[GeoCheckOut]
    bots: list[GeoBotOut]
    findings: list[GeoFindingOut]  # what is still to fix, the worst first


class GeoOut(BaseModel):
    address: str | None  # the site's, as Pass knows it
    running: bool
    error: str | None  # why the last check gave nothing
    scan: GeoScanOut | None  # the last one that did, unless the address has changed since


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login: str
    name: str | None
    avatar_url: str | None
