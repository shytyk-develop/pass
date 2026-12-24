import enum
import uuid
from datetime import datetime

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
from sqlalchemy.dialects.postgresql import UUID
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
    unchanged = "unchanged"  # Claude finished and saw nothing to change


class ClaudeModel(str, enum.Enum):
    """What the workflow's `model` input takes (app/templates/pass-agent.yml)."""

    sonnet = "sonnet"
    opus = "opus"
    haiku = "haiku"


class ClaudeEffort(str, enum.Enum):
    """What the workflow's `effort` input takes: how hard Claude thinks. The least is first."""

    low = "low"
    medium = "medium"
    high = "high"
    xhigh = "xhigh"
    max = "max"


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
    # The pull request that adds the agent's workflow file, and when the user said that the token
    # is in the repository's secrets. Pass cannot see secrets. The rest is read from GitHub.
    agent_pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agent_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Why a run took that confirmation back: the token is "missing" or was "rejected".
    agent_problem: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# Claude is at work, or about to be.
STOPPABLE = (RequestStatus.queued, RequestStatus.working, RequestStatus.building)
# Pass is at work, with or without Claude.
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
    # Only for going back to a version (app/restore.py), which Claude has no part in: the commit whose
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

    @property
    def restore(self) -> bool:
        return self.restore_sha is not None

    @property
    def merged(self) -> bool:
        return self.merged_at is not None

    @property
    def run_url(self) -> str | None:
        """The latest run on GitHub."""
        return self.runs[-1].url if self.runs else None

    @property
    def stopping(self) -> bool:
        """The user has stopped the latest run, and GitHub has yet to confirm that it is over."""
        return self.status in STOPPABLE and bool(self.runs and self.runs[-1].stop_requested_at)


class AgentRun(Base):
    """One run of Claude in GitHub Actions: for the request itself or for a change to its draft."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_request_id_created_at", "request_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Empty for runs from before the model could be chosen: nobody knows which one they used.
    model: Mapped[ClaudeModel | None] = mapped_column(
        Enum(ClaudeModel, name="claude_model", native_enum=False, length=16), nullable=True
    )
    # Empty for runs from before it could be chosen: they had the model's own default.
    effort: Mapped[ClaudeEffort | None] = mapped_column(
        Enum(ClaudeEffort, name="claude_effort", native_enum=False, length=16), nullable=True
    )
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
