from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
import hashlib

from normalization import json_dumps, new_id, utc_now_iso

STAGES = ("discovered", "qualified", "contacted", "replied", "meeting", "won", "lost")
PRODUCT_TYPES = ("product", "service", "skill")
EMAIL_STATUSES = ("verified", "inferred", "unverified", "invalid", "unknown")
CAMPAIGN_STATUSES = (
    "draft", "running", "paused", "completed", "failed", "cancelled",
)
SIGNAL_TYPES = (
    "hiring", "expansion", "technology", "news", "procurement",
    "operational", "other",
)


def _to_row(obj, json_fields: tuple[str, ...] = (), bool_fields: tuple[str, ...] = ()) -> dict:
    row = asdict(obj)
    for key in json_fields:
        row[key] = json_dumps(row.get(key))
    for key in bool_fields:
        row[key] = 1 if row.get(key) else 0
    return row


@dataclass
class Job:
    title: str
    company: str
    location: str
    url: str
    source: str
    description: str = ""
    salary: str = ""
    posted_at: str = ""
    apply_url: str = ""
    email: str = ""
    score: int = 0
    reasons: list[str] = field(default_factory=list)
    bi_recommendation: str = ""          # replaces `letter`
    fetched_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def fingerprint(self) -> str:
        key = (
            f"{self.title.lower().strip()}|"
            f"{self.company.lower().strip()}|"
            f"{self.url.strip()}"
        )
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    def to_row(self) -> dict:
        return asdict(self) | {"fingerprint": self.fingerprint}


@dataclass
class Workspace:
    name: str
    slug: str
    id: str = field(default_factory=new_id)
    owner_name: str = ""
    owner_email: str = ""
    currency: str = "KES"
    timezone: str = "Africa/Nairobi"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return asdict(self)


@dataclass
class Product:
    workspace_id: str
    name: str
    type: str = "service"
    id: str = field(default_factory=new_id)
    name_norm: str = ""
    description: str = ""
    features: list[str] = field(default_factory=list)
    pricing: str = ""
    active: bool = True
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(self, json_fields=("features",), bool_fields=("active",))


@dataclass
class ICP:
    workspace_id: str
    name: str
    id: str = field(default_factory=new_id)
    name_norm: str = ""
    categories: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    disqualifiers: list[str] = field(default_factory=list)
    qualification_threshold: int = 45
    is_default: bool = False
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(
            self,
            json_fields=("categories", "locations", "signals", "disqualifiers"),
            bool_fields=("is_default",),
        )


@dataclass
class Campaign:
    workspace_id: str
    name: str
    id: str = field(default_factory=new_id)
    icp_id: str | None = None
    status: str = "draft"
    target_count: int = 0
    providers: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)
    started_at: str | None = None
    finished_at: str | None = None
    error: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(self, json_fields=("providers", "config"))


@dataclass
class Account:
    workspace_id: str
    name: str
    id: str = field(default_factory=new_id)
    name_norm: str = ""
    domain: str = ""
    domain_norm: str = ""
    category: str = ""
    location: str = ""
    location_norm: str = ""
    description: str = ""
    source: str = ""
    source_url: str = ""
    confidence: float = 0.0
    fit_score: int = 0
    intent_score: int = 0
    lead_score: int = 0
    reasons: list[str] = field(default_factory=list)
    stage: str = "discovered"
    first_seen: str = field(default_factory=utc_now_iso)
    last_touch: str | None = None
    next_follow_up: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(self, json_fields=("reasons",))


@dataclass
class Contact:
    workspace_id: str
    account_id: str
    id: str = field(default_factory=new_id)
    name: str = ""
    role: str = ""
    email: str = ""
    email_norm: str = ""
    email_status: str = "unknown"
    phone: str = ""
    whatsapp: str = ""
    linkedin_url: str = ""
    source: str = ""
    confidence: float = 0.0
    is_primary: bool = False
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(self, bool_fields=("is_primary",))


@dataclass
class Signal:
    workspace_id: str
    account_id: str
    signal_type: str
    description: str
    id: str = field(default_factory=new_id)
    evidence: str = ""
    source_url: str = ""
    observed_at: str = field(default_factory=utc_now_iso)
    confidence: float = 0.0
    fingerprint: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    def __post_init__(self) -> None:
        if not self.fingerprint:
            key = (
                f"{self.signal_type.lower()}|{self.description.lower().strip()}|"
                f"{self.source_url.strip()}"
            )
            self.fingerprint = hashlib.sha256(key.encode()).hexdigest()[:24]

    def to_row(self) -> dict:
        return asdict(self)


@dataclass
class Activity:
    workspace_id: str
    type: str
    id: str = field(default_factory=new_id)
    account_id: str | None = None
    contact_id: str | None = None
    campaign_id: str | None = None
    subject: str = ""
    body: str = ""
    metadata: dict = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_row(self) -> dict:
        return _to_row(self, json_fields=("metadata",))