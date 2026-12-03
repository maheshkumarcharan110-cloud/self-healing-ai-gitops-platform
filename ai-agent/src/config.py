"""AI agent configuration (all values from ``AGENT_`` environment variables)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = "development"
    log_level: str = "INFO"
    host: str = "0.0.0.0"  # noqa: S104 - binds inside the pod namespace
    port: int = 8080

    # Safety: dry-run is the default. Opening a PR requires AGENT_DRY_RUN=false.
    dry_run: bool = True
    # Boolean switch, not a credential: name avoids secret-scanner false positives.
    webhook_auth_required: bool = False
    alert_webhook_token: str | None = None

    # Kubernetes
    namespace: str = "demo-app"
    app_label_selector: str = "app.kubernetes.io/name=self-healing-demo-api"
    kubernetes_in_cluster: bool = True
    kubeconfig_path: str | None = None
    max_log_lines: int = Field(default=200, ge=1, le=2000)

    # Prometheus
    prometheus_url: str = "http://prometheus-server.monitoring.svc.cluster.local:80"
    prometheus_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    prometheus_enabled: bool = True

    # Git / GitHub
    git_repo_path: str = "."
    github_repository: str = "OWNER/REPOSITORY"
    github_base_branch: str = "main"
    github_token: str | None = None
    github_api_url: str = "https://api.github.com"
    github_timeout_seconds: float = Field(default=20.0, gt=0, le=60)
    branch_prefix: str = "ai-fix"
    pr_labels: str = "ai-remediation,needs-human-review"

    # Remediation guardrails
    values_file: str = "gitops/environments/production/app-values.yaml"
    allowed_paths: str = "helm/,gitops/environments/"
    max_files_changed: int = Field(default=3, ge=1, le=10)
    max_file_bytes: int = Field(default=200_000, ge=1024, le=1_000_000)

    # LLM (optional). "none" => deterministic rule-based diagnosis.
    llm_provider: str = "none"
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str | None = None
    llm_timeout_seconds: float = Field(default=45.0, gt=0, le=180)
    llm_max_evidence_chars: int = Field(default=24_000, ge=1000, le=200_000)

    # Persistence
    audit_log_path: str = "audit/incidents.jsonl"
    report_dir: str = "incidents"
    dedupe_ttl_seconds: int = Field(default=900, ge=0, le=86_400)

    @field_validator("allowed_paths")
    @classmethod
    def _split_paths(cls, value: str) -> str:
        cleaned = [p.strip() for p in value.split(",") if p.strip()]
        if not cleaned:
            raise ValueError("allowed_paths must contain at least one path prefix")
        return ",".join(cleaned)

    @property
    def allowed_path_list(self) -> list[str]:
        return [p for p in self.allowed_paths.split(",") if p]

    @property
    def pr_label_list(self) -> list[str]:
        return [p.strip() for p in self.pr_labels.split(",") if p.strip()]

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider != "none" and bool(self.llm_api_key) and bool(self.llm_model)


@lru_cache(maxsize=1)
def get_settings() -> AgentSettings:
    return AgentSettings()
