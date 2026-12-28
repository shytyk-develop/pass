import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.geo.claims import REPORT_LANGUAGES
from app.geo.pages import line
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
    """On the live site, or in a file of the project."""

    url: str | None  # of the page, or of the file on GitHub: None if there is no such file yet
    file: str | None = None
    quote: str  # from the site: plain text, never markup


class GeoEvidenceOut(BaseModel):
    url: str
    note: str


class GeoFindingOut(BaseModel):
    id: uuid.UUID
    check: str
    severity: Literal["blocker", "important", "nice"]
    title: str
    places: list[GeoPlaceOut]
    why: str
    fix: str
    fixable_by: Literal["agent", "needs_facts", "owner"]
    ask: list[str] = []  # what only the owner knows
    answers: list[str]  # to these, in their order, some may be empty; no list: not answered yet
    evidence: list[GeoEvidenceOut] = []
    state: Literal["open", "working", "shipping", "draft", "merged", "published"]
    request_id: uuid.UUID | None  # the request that has it, unless it is open
    can_fix: bool


class GeoScanOut(BaseModel):
    checked_at: datetime
    address: str  # of the home page, after its redirects
    pages: int  # how many could be read
    opened: list[str] = []  # their addresses, and those that an audit read besides; an older check does not say
    checks: list[GeoCheckOut]
    bots: list[GeoBotOut]
    findings: list[GeoFindingOut]  # what is still to fix, the worst first


class GeoCustomers(BaseModel):
    """Who the customers of the site are. Two-letter codes, and the owner's own words."""

    country: str = Field(pattern=r"^[A-Z]{2}$")
    language: str = Field(pattern=r"^[a-z]{2}$")
    market: Annotated[str, Field(max_length=300), AfterValidator(line)] = ""


class GeoAuditStart(Choice, GeoCustomers):
    report_language: Literal[*REPORT_LANGUAGES] = "en"
    # Also ask Google and the AI assistants, which takes credits at Olostep. Without a key it means nothing.
    olostep: bool = True

    @model_validator(mode="after")
    def _only_claude(self) -> "GeoAuditStart":
        if self.provider != CLAUDE.id:
            raise ValueError("Only Claude can make a full audit yet")
        return self


Answer = Annotated[str, Field(max_length=500), AfterValidator(line)]


class GeoHidden(BaseModel):
    hidden: bool


class GeoAnswers(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=5)


class GeoQuestionIn(BaseModel):
    """app/geo/questions.py says what is wrong with one, in words for a person."""

    id: str | None = Field(default=None, max_length=100)  # of the one that it was before
    text: str = Field(max_length=1000)
    query: str = Field(max_length=1000)


class GeoQuestionsIn(BaseModel):
    questions: list[GeoQuestionIn] = Field(max_length=50)


class GeoNamesIn(BaseModel):
    """app/geo/questions.py says what is wrong with one, in words for a person."""

    names: list[Annotated[str, Field(max_length=1000)]] = Field(max_length=50)


class GeoKeyIn(BaseModel):
    ready: bool  # the secret is saved on GitHub; false: do not use it any more


class GeoAnswersStart(BaseModel):
    credits: int = Field(ge=0)  # the limit that the person has seen


class GeoCustomersOut(BaseModel):
    country: str  # empty: Pass has no idea
    language: str
    market: str
    known: bool  # the owner has said it; otherwise it is a guess
    report_language: str  # that of the last audit


class GeoStepOut(BaseModel):
    id: Literal["checks", "questions", "google", "research", "review"]
    state: Literal["waiting", "running", "done", "failed", "skipped", "stopped"]
    started_at: datetime | None  # GitHub's own times, but for the checks
    finished_at: datetime | None
    error: str | None


class GeoCreditsOut(BaseModel):
    """At Olostep. `known`: what it has said itself. `unknown`: batches that it has said nothing about."""

    limit: int
    known: float
    unknown: int


class GeoRunOut(BaseModel):
    """The latest audit, whatever became of it."""

    id: uuid.UUID
    status: Literal["running", "done", "failed", "stopped"]
    stopping: bool
    created_at: datetime
    error: str | None
    steps: list[GeoStepOut]
    run_url: str | None
    provider: str
    model: str
    effort: str | None
    can_retry: bool
    retry_credits: int  # at Olostep, at most
    credits: GeoCreditsOut | None  # for Google; None: Olostep has no part in it


class GeoMarketOut(BaseModel):
    offer: str | None
    customers: str | None
    place: str | None
    language: str


class GeoNameOut(BaseModel):
    status: Literal["found", "not_found", "other"]
    note: str
    url: str | None
    source: str  # who says so: “google” if it was asked for the name, or else the provider whose agent has looked


class GeoSourceOut(BaseModel):
    url: str
    why: str
    # From the log of the run, not from the agent.
    in_results: bool  # it came up when this question was searched for
    opened: bool
    local: bool | None = None  # it serves these customers where they are; None: an older report does not say


class GeoAnswerOut(BaseModel):
    """What one source has said to one question."""

    source: str  # its id, one of GeoResearchOut.sources: a provider, or “google” for Google’s own results
    status: Literal["named", "not_named", "no_answer"]  # whether it names the site
    urls: list[str]  # whom it names


class GeoQuestionOut(BaseModel):
    text: str
    intent: Literal["need", "place", "price", "comparison", "occasion"]
    searches: list[str]
    site_answers: Literal["yes", "partly", "no"]
    missing: str | None
    who_answers: list[GeoSourceOut]
    site_in_results: bool  # the site itself came up
    other_wish: bool = False  # people who search this want something else than this site offers
    answers: list[GeoAnswerOut]  # one from each source, in their order


class GeoStrengthOut(BaseModel):
    text: str
    url: str


class GeoCompetitorOut(BaseModel):
    name: str
    url: str
    strengths: list[GeoStrengthOut]
    opened: bool  # a page of its site was


class GeoPhraseOut(BaseModel):
    text: str
    seen_at: list[str]
    on_site: bool  # Pass has looked in the whole text of the site


class GeoListingHowOut(BaseModel):
    kind: Literal["profile", "listing"]
    what: str
    url: str  # the page that says so, and that was opened


class GeoListingOut(BaseModel):
    name: str
    url: str
    why: str
    how: GeoListingHowOut | None = None  # what one can have there. None: an older research, which did not look


class GeoResearchOut(BaseModel):
    sources: list[str]  # who was asked: ids of providers, see GET /agents, and “google”
    made_at: datetime
    country: str
    language: str
    market_said: str
    summary: str
    market: GeoMarketOut
    found_by_name: GeoNameOut | None  # None: the log does not bear out what the agent said
    questions: list[GeoQuestionOut]
    site_in_results: int  # for how many of the questions
    competitors: list[GeoCompetitorOut]
    phrases: list[GeoPhraseOut]
    places_to_be_listed: list[GeoListingOut]
    searches: int
    queries: int  # one search can be several
    pages: int  # opened ones
    note: str | None  # what the workflow has to say about how much was done
    run_url: str | None


class GeoAskedOut(BaseModel):
    """A question of the customers, as the owner can change it."""

    id: str
    text: str
    query: str  # for Google
    by_name: bool  # it asks for the site by its name


class GeoNamesOut(BaseModel):
    """What the site goes by, besides its address."""

    names: list[str]
    confirmed: bool  # the owner has said that they are theirs; otherwise an agent suggests them, and they count for nothing


class GeoOlostepOut(BaseModel):
    ready: bool  # the owner said that the key is there
    problem: Literal["missing", "rejected"] | None
    secret: str
    # At most, for the questions that there are now. An audit that has yet to write them may write ten.
    audit_credits: int
    answers_credits: int


class GeoPlaceInGoogle(BaseModel):
    position: int
    url: str


class GeoSearchOut(BaseModel):
    text: str  # the question
    query: str  # what was searched for
    by_name: bool  # it asks for the site by its name
    state: Literal["found", "nothing", "failed"]
    why: str | None
    approximate: bool  # not from the customers’ country
    looked: int | None  # among so many results the site was looked for
    hidden: int | None  # and so many more whose address Google did not tell
    place: GeoPlaceInGoogle | None  # None: not among those that were looked at
    above: list[str]  # hosts. The results themselves are in the report as a file


class GeoSpentOut(BaseModel):
    known: float
    unknown: int


class GeoGoogleOut(BaseModel):
    made_at: datetime
    country: str
    language: str
    credits: GeoSpentOut
    searches: list[GeoSearchOut]


Said = Literal["cited", "named", "absent", "not_shown", "failed", "stopped", "waiting"]


class GeoEngineOut(BaseModel):
    """One AI assistant, asked all questions at once."""

    id: Literal["overview", "aimode", "chatgpt"]
    name: str
    state: Literal["waiting", "ready", "failed", "gone", "stopped"]
    why: str | None
    asked_at: datetime | None
    seconds: int | None  # how long it took
    credits: float | None  # None: Olostep has not said
    # After Stop: how many questions were taken back, how many were under way, and how many were answered already.
    canceled: int | None
    running: int | None
    done: int | None


class GeoBeforeOut(BaseModel):
    status: Said
    at: datetime


class GeoCellOut(BaseModel):
    """What one assistant has said to one question. Its text is in GET /geo/answers."""

    question: str
    engine: str
    status: Said  # by the address of the site, and by the names that the owner has confirmed
    names: list[str]  # that make it `named`; several: it has one of them, and Pass cannot tell which; none: it has the address
    below: bool  # the name is further down than the part of the text that Pass has
    repeats: Literal["name", "address"] | None  # only with `absent`: it has this, but so has the question
    unsure: bool  # only with `absent`: Pass has a part of the text only, and a name may be in the rest
    why: str | None
    asked_at: datetime | None
    in_sources: bool | None  # it looked at the site, cited or not
    similar: bool | None  # only a hint: a name like the site’s is there, and may be somebody else’s
    before: GeoBeforeOut | None  # the last time: the same question, assistant and country


class GeoSeenOut(BaseModel):
    url: str
    title: str
    cited: bool
    site: str | None  # its `host` in GeoAnswersOut.cited_sites, if it is cited; None: the own site


class GeoTextOut(GeoCellOut):
    """The whole of it. A stranger’s words: plain text only."""

    text: str | None
    cut: bool | None
    searched: bool | None  # whether it looked on the web; None: it does not say
    sources: list[GeoSeenOut]
    more_sources: int | None
    hidden: int | None  # sources without an address


class GeoCountOut(BaseModel):
    cited: int
    named: int
    of: int  # answers that came


class GeoComparedOut(BaseModel):
    """Over the answers that are there both times."""

    before: GeoCountOut
    now: GeoCountOut
    changed: int
    since: datetime
    until: datetime


class GeoAskedThenOut(BaseModel):
    """A question as it was asked."""

    id: str
    text: str
    by_name: bool  # it asks for the site by its name
    number: int | None  # from 1, the same in the report as a file; None: it asks for the name


class GeoCitedSiteOut(BaseModel):
    """A site that AI answers cite. Its pages are in GET /geo/answers with the sources, and in the report as a file."""

    host: str
    kind: Literal["competitor", "place", "other"]  # as in the research for the same customers; other: it does not say
    answers: int  # in how many of `GeoAnswersOut.total.of`
    questions: list[str]
    engines: list[str]


class GeoLeftOutOut(BaseModel):
    """Sources that are not in the list, cited or not."""

    hidden: int  # Google did not tell their address
    more: int  # there was no room for them


class GeoAnswersOut(BaseModel):
    """The latest look at what AI assistants answer."""

    id: uuid.UUID
    status: Literal["running", "done", "failed", "stopped"]
    stopping: bool
    error: str | None
    asked_at: datetime
    next_look: datetime | None  # nothing happens until then
    country: str
    language: str
    run_url: str | None
    questions: list[GeoAskedThenOut]
    engines: list[GeoEngineOut]
    names: list[str]  # by which it is counted, besides the address: those that the owner has confirmed for these customers
    answers: list[GeoCellOut]
    total: GeoCountOut  # without the question about the name
    by_name: GeoCountOut | None  # and this is that one alone; None: it was not asked
    compared: GeoComparedOut | None
    cited_sites: list[GeoCitedSiteOut]  # but for the own one, of which `total.cited` says how often
    cited_left_out: GeoLeftOutOut
    credits: GeoCreditsOut
    can_retry: bool
    retry_credits: int  # what that may take at most; 0: it only reads


class GeoUnderstoodOut(BaseModel):
    who: str | None
    what: str | None
    for_whom: str | None
    where: str | None
    price: str | None


class GeoReviewOut(BaseModel):
    made_at: datetime
    run_url: str | None
    commit: str
    summary: str
    understood: GeoUnderstoodOut
    questions_to_test: list[str]
    left_out: int  # findings that did not hold: their quote is in no file, or their source was never read
    findings: list[GeoFindingOut]


class GeoOut(BaseModel):
    address: str | None  # the site's, as Pass knows it
    running: bool  # a check of the live site
    opening: list[str]  # the pages that it has read so far
    left: int  # and how many it is still going to read
    error: str | None  # why the last check gave nothing
    scan: GeoScanOut | None  # the last one that did, unless the address has changed since
    customers: GeoCustomersOut
    warning: str | None  # the repository is not the source of this site, so there are no findings about the code
    run: GeoRunOut | None
    # The latest that there are. They can be of two audits.
    research: GeoResearchOut | None
    google: GeoGoogleOut | None
    review: GeoReviewOut | None
    olostep: GeoOlostepOut
    questions: list[GeoAskedOut]  # of these customers; empty: nobody has written any yet
    names: GeoNamesOut | None  # of these customers too; None: nobody has said yet who they are
    answers: GeoAnswersOut | None
    hidden: list[GeoFindingOut]  # what the owner has called not relevant, as far as it is still there


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login: str
    name: str | None
    avatar_url: str | None
