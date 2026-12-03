"""End-to-end incident workflow: detect -> collect -> diagnose -> propose -> PR."""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from pathlib import Path

from src.audit.logger import AuditLogger
from src.collectors.aggregator import EvidenceService
from src.collectors.git import GitCollector
from src.collectors.kubernetes import KubernetesCollector
from src.collectors.prometheus import PrometheusCollector
from src.config import AgentSettings
from src.diagnosis.engine import DiagnosisEngine
from src.github.client import GitHubAPIError, GitHubClient
from src.github.pull_request import PullRequestManager
from src.llm.factory import build_llm
from src.logging_config import incident_id_var
from src.models import Incident, IncidentReport, IncidentStatus
from src.remediation.generator import FileReader, RemediationGenerator
from src.reporting import metrics
from src.reporting.report import pr_body, pr_title, render_report

logger = logging.getLogger("agent.workflow")

MAX_RECENT_REPORTS = 100


class IncidentWorkflow:
    def __init__(
        self,
        settings: AgentSettings,
        evidence_service: EvidenceService | None = None,
        diagnosis_engine: DiagnosisEngine | None = None,
        generator: RemediationGenerator | None = None,
        pr_manager: PullRequestManager | None = None,
        audit: AuditLogger | None = None,
        file_reader: FileReader | None = None,
    ) -> None:
        self.settings = settings
        llm = build_llm(settings)
        self.evidence_service = evidence_service or EvidenceService(
            [
                KubernetesCollector(settings),
                PrometheusCollector(settings),
                GitCollector(settings),
            ]
        )
        self.diagnosis_engine = diagnosis_engine or DiagnosisEngine(settings, llm)
        self.generator = generator or RemediationGenerator(settings, llm)
        self.pr_manager = pr_manager or PullRequestManager(settings)
        self.audit = audit or AuditLogger(settings.audit_log_path)
        self.file_reader = file_reader or self._default_file_reader()
        self._recent: OrderedDict[str, IncidentReport] = OrderedDict()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ files
    def _default_file_reader(self) -> FileReader:
        github_client: GitHubClient | None = None
        if self.settings.github_token and "/" in self.settings.github_repository:
            github_client = GitHubClient(
                token=self.settings.github_token,
                repository=self.settings.github_repository,
                api_url=self.settings.github_api_url,
                timeout=self.settings.github_timeout_seconds,
            )

        def read(path: str) -> str | None:
            if github_client is not None:
                try:
                    result = github_client.get_file(path, self.settings.github_base_branch)
                    if result is not None:
                        return result[0]
                except GitHubAPIError as exc:
                    logger.warning(
                        "github file read failed; trying local copy", extra={"error": str(exc)}
                    )
            local = Path(self.settings.git_repo_path) / path
            if local.is_file():
                return local.read_text(encoding="utf-8")
            return None

        return read

    # ------------------------------------------------------------- processing
    def process(self, incident: Incident) -> IncidentReport:
        token = incident_id_var.set(incident.id)
        started = time.perf_counter()
        try:
            self.audit.record(
                incident.id, "incident_detected", "ok", incident.model_dump(mode="json")
            )
            evidence = self.evidence_service.collect(incident)
            self.audit.record(
                incident.id,
                "evidence_collected",
                "ok",
                {"items": len(evidence.items), "redactions": evidence.redactions},
            )

            diagnosis = self.diagnosis_engine.diagnose(incident, evidence)
            metrics.DIAGNOSES.labels(source=diagnosis.source).inc()
            self.audit.record(
                incident.id,
                "diagnosis_completed",
                "ok",
                diagnosis.model_dump(mode="json"),
            )

            proposal = self.generator.generate(incident, evidence, diagnosis, self.file_reader)
            self.audit.record(
                incident.id,
                "remediation_proposed",
                "manual_review" if proposal.manual_review_required else "ok",
                {"files": [c.path for c in proposal.changes], "summary": proposal.summary},
            )

            report = IncidentReport(
                incident=incident, evidence=evidence, diagnosis=diagnosis, proposal=proposal
            )
            self._deliver(report)
            report.audit_reference = self.audit.record(
                incident.id,
                "workflow_finished",
                incident.status.value,
                {"pull_request": report.pull_request_url, "branch": report.branch},
            )
            self._write_report(report)
            metrics.INCIDENTS.labels(
                incident_type=diagnosis.incident_type,
                severity=diagnosis.severity.value,
                status=incident.status.value,
            ).inc()
            self._remember(report)
            return report
        except Exception as exc:
            incident.status = IncidentStatus.FAILED
            self.audit.record(
                incident.id,
                "workflow_failed",
                "failed",
                {"error": f"{type(exc).__name__}: {exc}"},
            )
            metrics.INCIDENTS.labels(
                incident_type=incident.incident_type,
                severity=incident.severity.value,
                status="failed",
            ).inc()
            logger.exception("incident workflow failed")
            raise
        finally:
            metrics.PROCESSING.observe(time.perf_counter() - started)
            incident_id_var.reset(token)

    def _deliver(self, report: IncidentReport) -> None:
        incident = report.incident
        if report.proposal.manual_review_required:
            incident.status = IncidentStatus.BLOCKED
            metrics.PRS.labels(result="manual_review").inc()
            return
        if self.settings.dry_run:
            incident.status = IncidentStatus.DRY_RUN
            metrics.PRS.labels(result="dry_run").inc()
            return

        body = pr_body(report)
        try:
            result = self.pr_manager.open(
                incident,
                report.proposal,
                title=pr_title(report),
                body=body,
            )
        except GitHubAPIError as exc:
            incident.status = IncidentStatus.FAILED
            metrics.PRS.labels(result="failed").inc()
            self.audit.record(incident.id, "pull_request_failed", "failed", {"error": str(exc)})
            return

        if result is None:
            incident.status = IncidentStatus.BLOCKED
            metrics.PRS.labels(result="manual_review").inc()
            return
        incident.status = IncidentStatus.PR_OPENED
        report.branch = result.branch
        report.pull_request_url = result.url
        incident.labels["pull_request"] = result.url
        metrics.PRS.labels(result="opened").inc()
        self.audit.record(
            incident.id,
            "pull_request_opened",
            "ok",
            {"url": result.url, "branch": result.branch, "number": result.number},
        )

    def _write_report(self, report: IncidentReport) -> None:
        directory = Path(self.settings.report_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{report.incident.id}.md"
        path.write_text(render_report(report), encoding="utf-8")
        self.audit.record(report.incident.id, "report_written", "ok", {"path": str(path)})

    def _remember(self, report: IncidentReport) -> None:
        with self._lock:
            self._recent[report.incident.id] = report
            while len(self._recent) > MAX_RECENT_REPORTS:
                self._recent.popitem(last=False)

    # ------------------------------------------------------------------ reads
    def recent(self, limit: int = 50) -> list[IncidentReport]:
        with self._lock:
            reports = list(self._recent.values())
        return reports[-limit:][::-1]

    def get(self, incident_id: str) -> IncidentReport | None:
        with self._lock:
            return self._recent.get(incident_id)
