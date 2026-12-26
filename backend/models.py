"""SQLModel database schema (19 tables) for HTD AI Marketing Office V1.0."""
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional
from sqlmodel import Column, Field, JSON, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentRuntimeStatus(str, Enum):
    IDLE = "IDLE"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    REVIEWING = "REVIEWING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"
    OFFLINE = "OFFLINE"


class TaskPriority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"


class TaskStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    REVIEWING = "REVIEWING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class ConnectorStatus(str, Enum):
    CONNECTED = "CONNECTED"
    READ_ONLY = "READ_ONLY"
    WRITE_APPROVED = "WRITE_APPROVED"
    NOT_CONNECTED = "NOT_CONNECTED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    RATE_LIMITED = "RATE_LIMITED"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"


# 1. agents
class Agent(SQLModel, table=True):
    __tablename__ = "agents"
    id: str = Field(primary_key=True)  # e.g. "agent_01_director"
    code: str = Field(index=True)
    name: str
    title_vi: str
    department: str
    room_id: str  # Maps to Agent Hive 3D room
    is_mvp_active: bool = Field(default=True)
    model_name: str = Field(default="qwen3:4b")
    system_prompt: str = Field(default="")
    tools_allowed: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


# 2. agent_status
class AgentStatus(SQLModel, table=True):
    __tablename__ = "agent_status"
    agent_id: str = Field(primary_key=True, foreign_key="agents.id")
    status: AgentRuntimeStatus = Field(default=AgentRuntimeStatus.IDLE, index=True)
    current_task_id: Optional[str] = Field(default=None, index=True)
    current_task_title: Optional[str] = None
    progress_pct: int = Field(default=0)
    data_source: Optional[str] = None
    last_result_summary: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)


# 3. projects
class Project(SQLModel, table=True):
    __tablename__ = "projects"
    id: str = Field(primary_key=True)
    name: str
    website: str = Field(default="https://htd.net.vn/")
    platform: str = Field(default="WordPress + WooCommerce + Rank Math")
    market: str = Field(default="VN")
    language: str = Field(default="vi")
    timezone: str = Field(default="Asia/Ho_Chi_Minh")
    currency: str = Field(default="VND")
    created_at: datetime = Field(default_factory=utcnow)


# 4. tasks
class Task(SQLModel, table=True):
    __tablename__ = "tasks"
    id: str = Field(primary_key=True)
    source_id: Optional[str] = Field(default=None, index=True)
    source_url: Optional[str] = None
    project_id: str = Field(default="htd_vn", foreign_key="projects.id")
    parent_task_id: Optional[str] = Field(default=None, index=True)
    workflow_code: Optional[str] = Field(default=None, index=True)
    title: str = Field(index=True)
    description: str
    assigned_agent_id: str = Field(foreign_key="agents.id", index=True)
    priority: TaskPriority = Field(default=TaskPriority.P1, index=True)
    status: TaskStatus = Field(default=TaskStatus.QUEUED, index=True)
    requires_approval: bool = Field(default=False)
    approval_status: Optional[str] = Field(default=None)
    sync_status: str = Field(default="LOCAL_ONLY")
    is_qa_test: bool = Field(default=False, index=True)
    account_id: str = Field(default="local_agent", index=True)
    request_source: str = Field(default="UI", index=True)
    idempotency_key: Optional[str] = Field(default=None, index=True)
    locked_by: Optional[str] = Field(default=None, index=True)
    lock_expires_at: Optional[datetime] = None
    remaining_work: Optional[str] = None
    changes_made: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    rollback_ref: Optional[str] = None
    approval_id: Optional[str] = Field(default=None, index=True)
    dedup_hash: Optional[str] = Field(default=None, index=True)
    checkpoint_data: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    retry_count: int = Field(default=0)
    max_retries: int = Field(default=2)
    version: int = Field(default=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# 5. task_dependencies
class TaskDependency(SQLModel, table=True):
    __tablename__ = "task_dependencies"
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: str = Field(foreign_key="tasks.id", index=True)
    depends_on_task_id: str = Field(foreign_key="tasks.id", index=True)
    created_at: datetime = Field(default_factory=utcnow)


# 6. task_results
class TaskResult(SQLModel, table=True):
    __tablename__ = "task_results"
    id: str = Field(primary_key=True)
    task_id: str = Field(foreign_key="tasks.id", index=True)
    agent_id: str = Field(foreign_key="agents.id", index=True)
    model_used: str
    summary_vi: str
    structured_output: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    data_sources_used: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


# 7. products
class Product(SQLModel, table=True):
    __tablename__ = "products"
    id: str = Field(primary_key=True)
    sku: Optional[str] = Field(default=None, index=True)
    name: str = Field(index=True)
    category: str = Field(index=True)
    price_vnd: Optional[int] = None
    specs: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    url: Optional[str] = None
    priority_rank: int = Field(default=2)  # 1 = highest (Android Box, Camera hành trình)
    source_name: str
    source_updated_at: Optional[str] = None
    imported_at: datetime = Field(default_factory=utcnow)


# 8. keywords
class Keyword(SQLModel, table=True):
    __tablename__ = "keywords"
    id: str = Field(primary_key=True)
    keyword: str = Field(index=True)
    category: Optional[str] = Field(default=None, index=True)
    search_intent: Optional[str] = None
    volume: Optional[int] = None  # Never fabricated; None if unknown
    kd: Optional[float] = None    # Never fabricated; None if unknown
    current_position: Optional[float] = None
    target_url: Optional[str] = None
    action_type: Optional[str] = None  # NEW / UPDATE / HOLD
    source_name: str
    source_updated_at: Optional[str] = None
    imported_at: datetime = Field(default_factory=utcnow)


# 9. content
class ContentItem(SQLModel, table=True):
    __tablename__ = "content"
    id: str = Field(primary_key=True)
    title: str = Field(index=True)
    slug: Optional[str] = None
    url: Optional[str] = None
    category: Optional[str] = None
    primary_keyword: Optional[str] = Field(default=None, index=True)
    status: str = Field(default="DRAFT")
    word_count: Optional[int] = None
    seo_score: Optional[int] = None
    source_name: str
    source_updated_at: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)


# 10. social_posts
class SocialPost(SQLModel, table=True):
    __tablename__ = "social_posts"
    id: str = Field(primary_key=True)
    platform: str = Field(index=True)  # Facebook, YouTube, TikTok, Shopee
    title: str
    caption: Optional[str] = None
    hashtags: Optional[str] = None
    target_product_url: Optional[str] = None
    status: str = Field(default="DRAFT")
    views: Optional[int] = None
    engagement: Optional[int] = None
    source_name: str
    source_updated_at: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


# 11. backlinks
class Backlink(SQLModel, table=True):
    __tablename__ = "backlinks"
    id: str = Field(primary_key=True)
    source_domain: str = Field(index=True)
    source_url: Optional[str] = None
    target_url: str
    anchor_text: Optional[str] = None
    link_type: str = Field(default="UNKNOWN")
    status: str = Field(default="ACTIVE")
    source_name: str
    source_updated_at: Optional[str] = None
    imported_at: datetime = Field(default_factory=utcnow)


# 12. knowledge_base
class KnowledgeBase(SQLModel, table=True):
    __tablename__ = "knowledge_base"
    id: str = Field(primary_key=True)
    topic: str = Field(index=True)
    category: str = Field(index=True)
    content: str
    source_name: str
    source_path: Optional[str] = None
    source_updated_at: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


# 13. connectors
class Connector(SQLModel, table=True):
    __tablename__ = "connectors"
    id: str = Field(primary_key=True)
    name: str
    category: str
    status: ConnectorStatus = Field(default=ConnectorStatus.NOT_CONNECTED, index=True)
    mode: str = Field(default="READ_ONLY")
    endpoint_or_path: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    last_error: Optional[str] = None
    config_notes: Optional[str] = None


# 14. sync_logs
class SyncLog(SQLModel, table=True):
    __tablename__ = "sync_logs"
    id: Optional[int] = Field(default=None, primary_key=True)
    source_name: str = Field(index=True)
    sync_mode: str  # SNAPSHOT_MODE, READ_ONLY, SANDBOX_WRITE
    records_read: int = Field(default=0)
    records_upserted: int = Field(default=0)
    records_skipped_dup: int = Field(default=0)
    conflicts_detected: int = Field(default=0)
    status: str = Field(default="SUCCESS")
    details: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


# 15. audit_logs
class AuditLog(SQLModel, table=True):
    __tablename__ = "audit_logs"
    id: Optional[int] = Field(default=None, primary_key=True)
    actor: str = Field(index=True)
    action: str = Field(index=True)
    entity_type: str
    entity_id: str
    details: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


# 16. approvals (FAIL_CLOSED)
class Approval(SQLModel, table=True):
    __tablename__ = "approvals"
    id: str = Field(primary_key=True)
    task_id: str = Field(foreign_key="tasks.id", index=True)
    requested_by_agent: str
    action_type: str  # e.g. WP_PUBLISH, SHEETS_WRITE, SOCIAL_POST
    payload_summary: str
    payload_data: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: ApprovalStatus = Field(default=ApprovalStatus.PENDING, index=True)
    is_qa_test: bool = Field(default=False, index=True)
    reviewed_by: Optional[str] = None
    review_note: Optional[str] = None
    expires_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)
    reviewed_at: Optional[datetime] = None


# 17. daily_reports
class DailyReport(SQLModel, table=True):
    __tablename__ = "daily_reports"
    id: str = Field(primary_key=True)
    report_date: str = Field(index=True)  # YYYY-MM-DD (Asia/Ho_Chi_Minh)
    summary_vi: str
    completed_tasks: int = Field(default=0)
    pending_approvals: int = Field(default=0)
    failed_tasks: int = Field(default=0)
    report_data: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


# 18. model_usage
class ModelUsage(SQLModel, table=True):
    __tablename__ = "model_usage"
    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str = Field(index=True)  # ollama_local, gemini_free, chatgpt_manual
    model_name: str
    agent_id: Optional[str] = None
    task_id: Optional[str] = None
    prompt_tokens: int = Field(default=0)
    completion_tokens: int = Field(default=0)
    latency_ms: int = Field(default=0)
    cost_vnd: float = Field(default=0.0)  # Always 0.0 in FREE_ONLY mode
    status: str = Field(default="SUCCESS")
    created_at: datetime = Field(default_factory=utcnow)


# 19. error_logs
class ErrorLog(SQLModel, table=True):
    __tablename__ = "error_logs"
    id: Optional[int] = Field(default=None, primary_key=True)
    component: str = Field(index=True)
    severity: str = Field(default="ERROR")
    message: str
    task_id: Optional[str] = None
    recovered: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow)


# 20. shared_memory (V2.0 Universal Shared Workspace)
class SharedMemory(SQLModel, table=True):
    __tablename__ = "shared_memory"
    id: str = Field(primary_key=True)
    topic: str = Field(index=True)
    memory_type: str = Field(default="finding", index=True)  # decision, finding, context, checkpoint
    content: str
    account_id: str = Field(default="local_agent", index=True)
    task_id: Optional[str] = Field(default=None, index=True)
    source_name: str = Field(default="shared_workspace")
    tags: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# 21. workspace_accounts (V2.0 Universal Account Registry — equal tools, identity logged)
class WorkspaceAccount(SQLModel, table=True):
    __tablename__ = "workspace_accounts"
    account_id: str = Field(primary_key=True)
    display_name: str
    auth_method: str = Field(default="bearer_token")
    is_active: bool = Field(default=True)
    last_seen_at: Optional[datetime] = None
    tasks_created: int = Field(default=0)
    tasks_completed: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow)


# 22. token_metrics (V2.0 Low-Token Intelligence Engine measurement)
class TokenMetric(SQLModel, table=True):
    __tablename__ = "token_metrics"
    id: Optional[int] = Field(default=None, primary_key=True)
    tool_name: str = Field(index=True)
    account_id: str = Field(default="local_agent", index=True)
    response_bytes: int = Field(default=0)
    estimated_tokens: int = Field(default=0)
    cache_hit: bool = Field(default=False)
    duration_ms: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow)
