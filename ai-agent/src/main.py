"""Agent entry points: HTTP server, one-shot diagnosis, and local simulation."""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from src.config import AgentSettings, get_settings
from src.ingest import incident_from_alert
from src.logging_config import configure_logging
from src.models import Incident, IncidentReport
from src.workflow import IncidentWorkflow


def _load_alert(path: str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("alerts"), list):
        firing = [a for a in payload["alerts"] if a.get("status", "firing") == "firing"]
        if not firing:
            raise SystemExit("No firing alerts in payload")
        return dict(firing[0])
    if isinstance(payload, dict):
        return payload
    raise SystemExit("Alert file must contain a JSON object")


def _summary(report: IncidentReport) -> dict[str, object]:
    incident = report.incident
    diagnosis = report.diagnosis
    return {
        "incident_id": incident.id,
        "status": incident.status.value,
        "type": diagnosis.incident_type,
        "severity": diagnosis.severity.value,
        "confidence": diagnosis.confidence,
        "diagnosis_source": diagnosis.source,
        "root_cause": diagnosis.likely_root_cause,
        "pull_request_url": report.pull_request_url,
        "report_path": str(Path(incident.id + ".md")),
    }


def _simulated_alert(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "status": "firing",
        "labels": {
            "alertname": args.alert_name or f"Simulated{args.type.title().replace('_', '')}",
            "severity": args.severity,
            "namespace": args.namespace,
            "pod": args.resource,
            "incident_type": args.type,
            "kind": "Pod",
        },
        "annotations": {
            "summary": args.summary or f"Simulated {args.type} incident for {args.resource}",
        },
        "fingerprint": uuid.uuid4().hex,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the Alertmanager webhook API")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)

    diagnose = sub.add_parser("diagnose", help="Process one Alertmanager alert JSON file")
    diagnose.add_argument("--alert-file", required=True)
    diagnose.add_argument("--repo-root", default=None)
    diagnose.add_argument("--dry-run", action="store_true", default=None)

    simulate = sub.add_parser("simulate", help="Run a local simulated incident")
    simulate.add_argument("--type", default="crash_loop")
    simulate.add_argument("--resource", default="demo-api")
    simulate.add_argument("--namespace", default="demo-app")
    simulate.add_argument("--severity", default="high")
    simulate.add_argument("--alert-name", default=None)
    simulate.add_argument("--summary", default=None)
    simulate.add_argument("--repo-root", default=None)
    simulate.add_argument("--dry-run", action="store_true", default=None)

    args = parser.parse_args(argv)
    settings = get_settings()
    overrides: dict[str, object] = {}
    if getattr(args, "repo_root", None):
        overrides["git_repo_path"] = args.repo_root
    if getattr(args, "dry_run", None) is not None:
        overrides["dry_run"] = True
    if overrides:
        settings = AgentSettings(**{**settings.model_dump(), **overrides})
    configure_logging(settings.log_level)

    if args.command == "serve":
        import uvicorn

        from src.api.server import create_app

        uvicorn.run(
            create_app(settings),
            host=args.host or settings.host,
            port=args.port or settings.port,
            log_config=None,
        )
        return 0

    workflow = IncidentWorkflow(settings)
    alert = _load_alert(args.alert_file) if args.command == "diagnose" else _simulated_alert(args)

    incident: Incident = incident_from_alert(alert, settings)
    started = time.perf_counter()
    report = workflow.process(incident)
    output = _summary(report)
    output["duration_seconds"] = round(time.perf_counter() - started, 3)
    output["report_path"] = str(Path(settings.report_dir) / f"{incident.id}.md")
    print(json.dumps(output, indent=2))
    return 0 if report.incident.status.value != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
