"""Pydantic v2 request schemas for SURAKSHA Enterprise v3.0 API endpoints."""

from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterOrgRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=120)
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    seed_demo: bool = True

    @field_validator("organization_name", "full_name", "email", mode="before")
    @classmethod
    def _strip_strings(cls, v):
        return v.strip() if isinstance(v, str) else v


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            if "@" not in v:
                raise ValueError("Enter a valid email address containing '@'")
        return v


class MfaCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class MfaChallengeVerifyRequest(BaseModel):
    mfa_challenge_token: str = Field(min_length=10)
    code: str = Field(min_length=6, max_length=12)


class SsoConfigUpdateRequest(BaseModel):
    provider_name: Literal["oidc", "entra_id", "okta", "google_workspace"] = "oidc"
    issuer_url: str = Field(min_length=8, max_length=255)
    client_id: str = Field(min_length=2, max_length=128)
    jwks_uri: str | None = Field(default=None, max_length=255)
    authorization_endpoint: str | None = Field(default=None, max_length=255)
    default_role: Literal["org_admin", "infra_admin", "sre_engineer", "security_analyst", "auditor", "read_only"] = "read_only"
    enabled: bool = True


class SsoCallbackRequest(BaseModel):
    organization_slug: str = Field(min_length=2, max_length=80)
    id_token: str = Field(min_length=20)
    state: str = Field(min_length=10)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=128)


class OrgUserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Literal[
        "org_admin",
        "infra_admin",
        "sre_engineer",
        "security_analyst",
        "auditor",
        "read_only",
    ] = "sre_engineer"


class OrgUserRoleUpdateRequest(BaseModel):
    role: Literal[
        "org_admin",
        "infra_admin",
        "sre_engineer",
        "security_analyst",
        "auditor",
        "read_only",
    ]
    is_active: bool | None = None


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    role: Literal[
        "org_admin",
        "infra_admin",
        "sre_engineer",
        "security_analyst",
        "auditor",
        "read_only",
    ] = "sre_engineer"


class ServiceCreateRequest(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,40}$")
    name: str = Field(min_length=2, max_length=120)
    provider: str = Field(default="simulated-local", min_length=1, max_length=60)
    kind: str = Field(default="service", min_length=1, max_length=40)
    environment: Literal["local", "development", "staging", "production", "dr-standby"] = "staging"
    region: str = Field(default="local-zone-a", min_length=1, max_length=60)
    owner_team: str = Field(default="platform-sre", min_length=1, max_length=80)
    criticality: Literal["critical", "high", "medium", "low"] = "medium"
    endpoint: str | None = Field(default=None, max_length=255)
    depends_on: list[str] = Field(default_factory=list)
    standby_service_id: str | None = Field(default=None, max_length=64)
    is_simulated: bool = True


class ServiceUpdateRequest(BaseModel):
    standby_service_id: str | None = Field(default=None, max_length=64)
    simulated_provider_healthy: bool | None = None
    replication_lag_sec: float | None = Field(default=None, ge=0.0, le=86400.0)


class DiscoveryRunRequest(BaseModel):
    provider: Literal["local-docker", "aws", "azure", "gcp", "kubernetes"] = "local-docker"


class MonitorCheckCreateRequest(BaseModel):
    service_id: str
    check_type: Literal["http", "tcp", "dns", "database"]
    target: str = Field(min_length=1, max_length=255)
    interval_seconds: int = Field(default=60, ge=10, le=3600)
    latency_threshold_ms: float = Field(default=1000.0, ge=10.0, le=60000.0)


class MonitorSuppressRequest(BaseModel):
    minutes: int = Field(default=30, ge=1, le=1440)


class FailureSimulationRequest(BaseModel):
    service_id: str
    failure_type: Literal["unavailable", "degraded", "latency"] = "unavailable"


class IncidentCreateRequest(BaseModel):
    service_id: str | None = None
    title: str = Field(min_length=3, max_length=200)
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "SEV-4"] = "SEV-2"
    owner_email: str | None = None
    escalation_policy: str = "standard-sre"
    summary: str = ""


class IncidentUpdateRequest(BaseModel):
    status: Literal["open", "acknowledged", "investigating", "resolved", "closed"] | None = None
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "SEV-4"] | None = None
    owner_email: str | None = None
    root_cause: str | None = Field(default=None, max_length=2000)
    resolution_notes: str | None = Field(default=None, max_length=2000)
    escalation_policy: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class RecoveryRequest(BaseModel):
    service_id: str
    mode: Literal[
        "assess",
        "request",
        "execute_local_simulation",
        "failover",
        "failback",
        "traffic_shift",
        "isolate",
        "rollback",
    ] = "assess"
    incident_id: str | None = None
    approval: bool = False
    approved_run_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=64)


class RecoveryRunCreateRequest(BaseModel):
    service_id: str
    mode: Literal["failover", "failback", "traffic_shift", "isolate", "execute_local_simulation"] = "failover"
    incident_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=64)


class RecoveryRollbackRequest(BaseModel):
    run_id: str | None = None
    reason: str = Field(default="Operator rollback requested", max_length=300)


class PolicyUpdateRequest(BaseModel):
    enabled: bool | None = None
    approval_required: bool | None = None
    auto_failover_allowed: bool | None = None
    max_replication_lag_sec: float | None = Field(default=None, ge=1.0, le=3600.0)
    max_backup_age_hours: float | None = Field(default=None, ge=1.0, le=720.0)


class ChaosExperimentRequest(BaseModel):
    service_id: str
    scenario: Literal[
        "api_failure",
        "service_termination",
        "db_unavailable",
        "network_latency",
        "packet_loss",
        "dns_failure",
        "storage_unavailable",
        "dependency_failure",
    ]
    approval: bool = False
    duration_seconds: int = Field(default=30, ge=5, le=300)


class BackupCreateRequest(BaseModel):
    service_id: str
    snapshot_name: str = Field(min_length=2, max_length=120)
    size_mb: float = Field(default=256.0, gt=0.0)
    rpo_seconds: int = Field(default=60, ge=1)


class LedgerTxRequest(BaseModel):
    account_id: str = Field(default="acct-ops", min_length=2, max_length=64)
    amount_cents: int
    idempotency_key: str | None = Field(default=None, max_length=64)


class NotificationChannelCreateRequest(BaseModel):
    channel_type: Literal["webhook", "slack", "teams", "email"]
    name: str = Field(min_length=2, max_length=100)
    target: str = Field(min_length=3, max_length=255)
    min_severity: Literal["SEV-1", "SEV-2", "SEV-3", "SEV-4"] = "SEV-2"


class ConnectEndpointRequest(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,40}$")
    name: str = Field(min_length=2, max_length=120)
    check_type: Literal["http", "tcp", "dns", "database"] = "http"
    target: str = Field(min_length=1, max_length=255)
    environment: Literal["local", "development", "staging", "production"] = "production"
    criticality: Literal["critical", "high", "medium", "low"] = "high"
    interval_seconds: int = Field(default=30, ge=10, le=3600)
    latency_threshold_ms: float = Field(default=1000.0, ge=10.0, le=60000.0)
    depends_on: list[str] = Field(default_factory=list)


class AlertIngestRequest(BaseModel):
    service_slug: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,60}$")
    service_name: str | None = Field(default=None, max_length=120)
    status: Literal["healthy", "degraded", "down"]
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "SEV-4"] = "SEV-2"
    title: str = Field(min_length=3, max_length=200)
    source: str = Field(default="external-webhook", min_length=2, max_length=60)
    latency_ms: float | None = None
    details: dict = Field(default_factory=dict)


class CalibrationUpdateRequest(BaseModel):
    isolation_contamination: float = Field(default=0.12, ge=0.01, le=0.45)
    z_score_threshold: float = Field(default=2.5, ge=1.0, le=6.0)
