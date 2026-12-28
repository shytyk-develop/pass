import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class RequestStatus(str, enum.Enum):
    thinking = "thinking"  # only in requests from before Claude ran in GitHub Actions
    queued = "queued"
    working = "working"
    building = "building"
    review = "review"
    deploying = "deploying"
    live = "live"
    failed = "failed"
    stopped = "stopped"
    unchanged = "unchanged"  # the agent finished and saw nothing to change


class Site(Base):
    """A GitHub repository that a user has connected to Pass."""

    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("user_id", "github_repo_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    repo: Mapped[str] = mapped_column(String(255), nullable=False)  # owner/name
    github_repo_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    installation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False)
    production_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # Who the customers are, as the owner has said before the first GEO audit: two-letter codes, and in
    # their own words which market it is.
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    language: Mapped[str | None] = mapped_column(String(2), nullable=True)
    market: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # What these customers would ask Google and AI assistants: app/geo/questions.py.
    geo_questions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    # The pull request that adds the agent's workflow file. The rest is read from GitHub.
    agent_pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Not used any more: Claude's key as it was before SiteKey.
    agent_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    agent_problem: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SiteKey(Base):
    """What the user said about a provider's key in the repository's secrets. Pass cannot see those."""

    __tablename__ = "site_keys"

    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)  # app/providers.py, or “olostep”: app/geo/olostep.py
    # Which of the provider's keys. Empty: Claude's, as the repository's file from before the choice says.
    auth: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # When the user said that the key is there. Empty again once a run has shown that it is not.
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # What the run has found: the key is "missing" or was "rejected".
    problem: Mapped[str | None] = mapped_column(String(16), nullable=True)


# An agent is at work, or about to be.
STOPPABLE = (RequestStatus.queued, RequestStatus.working, RequestStatus.building)
# Pass is at work, with or without an agent.
UNFINISHED = (RequestStatus.thinking, *STOPPABLE, RequestStatus.deploying)


class Request(Base):
    __tablename__ = "requests"
    __table_args__ = (Index("ix_requests_site_id_created_at", "site_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Empty for requests from before sites existed. Nobody can open them, but they are kept.
    # Removing a site deletes its requests (app/routers/sites.py).
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="SET NULL"), nullable=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, name="request_status", native_enum=False),
        nullable=False,
        default=RequestStatus.thinking,
    )
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    preview_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The commit that preview_url shows. Approving ships this one and no other.
    draft_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # The request's commit in the default branch and since when it is there. Merged is not live yet:
    # the site may fail to build. merge_sha is empty for old requests until app/versions.py needs it.
    merge_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Where the host keeps this very version.
    deploy_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # Only for going back to a version (app/restore.py), which no agent has a part in: the commit whose
    # files come back, and the default branch as it was when the person confirmed that.
    restore_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    restore_base: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # The server process that works on the request, and until when it has said so (app/jobs.py).
    watched_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    watched_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    events: Mapped[list["Event"]] = relationship(
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="Event.ts",
    )
    runs: Mapped[list["AgentRun"]] = relationship(
        cascade="all, delete-orphan", order_by="AgentRun.created_at"
    )
    fixes: Mapped[list["GeoFix"]] = relationship(viewonly=True, order_by="GeoFix.finding_id")

    @property
    def restore(self) -> bool:
        return self.restore_sha is not None

    @property
    def merged(self) -> bool:
        return self.merged_at is not None

    @property
    def finding_ids(self) -> list[uuid.UUID]:
        """What it is to fix of the GEO findings."""
        return [fix.finding_id for fix in self.fixes]

    @property
    def run_url(self) -> str | None:
        """The latest run on GitHub."""
        return self.runs[-1].url if self.runs else None

    @property
    def stopping(self) -> bool:
        """The user has stopped the latest run, and GitHub has yet to confirm that it is over."""
        return self.status in STOPPABLE and bool(self.runs and self.runs[-1].stop_requested_at)


class AgentRun(Base):
    """One run of an agent in GitHub Actions: for the request itself or for a change to its draft."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_request_id_created_at", "request_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # From app/providers.py as it was at the time: a model may have left that list since then.
    provider: Mapped[str] = mapped_column(
        String(16), nullable=False, default="claude", server_default="claude"
    )
    # Empty for runs from before the model could be chosen: nobody knows which one they used.
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Empty for runs from before it could be chosen, which had the model's own default, and for models
    # without such a setting.
    effort: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Makes the draft again on top of the site as it is now, because the two got into conflict.
    updates_draft: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # The branch before the run and after it. commit_sha stays empty unless there was a preview.
    base_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Set before GitHub is asked to start: without workflow_run_id the run may exist all the same.
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    workflow_run_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    stop_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    @property
    def drafted(self) -> bool:
        return self.commit_sha is not None


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_request_id_ts", "request_id", "ts"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    text: Mapped[str] = mapped_column(Text, nullable=False)

    request: Mapped[Request] = relationship(back_populates="events")


class GeoReport(Base):
    """One look at a site: how AI search reads it (app/geo).

    Kinds and statuses are plain strings, so that a new one needs no migration.
    """

    __tablename__ = "geo_reports"
    __table_args__ = (Index("ix_geo_reports_site_id_created_at", "site_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # scan, audit or answers; later import
    # running, done or failed; for an audit and for answers also stopped
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # Only for reports that an agent writes: what it has read, and its run on GitHub.
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(16), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    effort: Mapped[str | None] = mapped_column(String(16), nullable=True)
    run_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    run_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # Set before GitHub is asked to start: without run_id the run may exist all the same.
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stop_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The same as for a request: app/jobs.py.
    watched_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    watched_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What there is besides the findings, and room for more. For a scan: the address, every check with its result, and which
    # crawlers are let in (app/geo/reports.py). For an audit: its steps, and what each of them has given (app/geo/audits.py).
    # For answers: the questions, the batches with their numbers, and what each AI assistant has said (app/geo/answers.py).
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GeoFinding(Base):
    """A problem of the site. It stays the same row for as long as the reports keep finding it."""

    __tablename__ = "geo_findings"
    __table_args__ = (Index("ix_geo_findings_report_id", "report_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The latest report that has something to say about it.
    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("geo_reports.id", ondelete="CASCADE"), nullable=False
    )
    # By this a later report of the same kind knows it again. See Finding.key in app/geo/checks.py.
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    check: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # in the report
    # title, places, why, fix, fixable_by, ask and evidence, as in app/geo/report.schema.json. A place that a
    # scan has found has a `url` instead of a `file`.
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # open; fixed; gone: another try of the same audit does not find it; dismissed: the owner has called it not
    # relevant, and `data` has in `seen` what they saw, app/geo/hidden.py. That it is in a draft is not kept
    # here: it follows from the requests that fix it, so it can't get stuck.
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    # The owner's, to `ask`: a list of {question, answer}.
    answers: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GeoFix(Base):
    """A request that is to fix a finding. There can be several: a draft may be left and done again."""

    __tablename__ = "geo_fixes"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), primary_key=True
    )
    finding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geo_findings.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The GitHub login can be renamed and reused by someone else; the numeric id cannot.
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    login: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class UserSession(Base):
    __tablename__ = "sessions"

    # SHA-256 of the cookie's token: a leaked database does not let anyone sign in.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GitHubToken(Base):
    """A user's GitHub tokens, encrypted with TOKEN_ENCRYPTION_KEY.

    The refresh token and the expiry dates are empty when the GitHub App has
    "Expire user authorization tokens" switched off.
    """

    __tablename__ = "github_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
