"""Alerts: written to alerts/ as Markdown (for people) and JSON (for tooling), and logged.

In production these would also go to Slack or e-mail. Each file is rewritten on
every run of the same job and period, so a rerun after a fix replaces its alerts.
"""
import json
import logging
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pipeline.settings import ALERTS_DIR

log = logging.getLogger(__name__)


@dataclass
class Alert:
    check_name: str
    severity: str  # hold | alert
    detail: str
    venue_id: str | None = None
    entity_id: str | None = None


@dataclass
class AlertSet:
    job: str  # daily_report | fee_statement
    period: str  # 2026-11-16 | 2026-10
    scope: str  # venue id, or _global
    alerts: list = field(default_factory=list)

    def add(self, alert: Alert) -> None:
        self.alerts.append(alert)

    @property
    def held(self) -> bool:
        return any(a.severity == "hold" for a in self.alerts)

    def write(self, outcome: str) -> Path:
        folder = ALERTS_DIR / self.job / self.period
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / self.scope
        for alert in self.alerts:
            log.warning("[%s] %s %s %s: %s", alert.severity.upper(), self.job, self.period,
                        alert.venue_id or "-", alert.detail)
        if not self.alerts:
            for old in (stem.with_suffix(".md"), stem.with_suffix(".json")):
                old.unlink(missing_ok=True)
            return stem
        payload = {"job": self.job, "period": self.period, "scope": self.scope, "outcome": outcome,
                   "alerts": [asdict(a) for a in self.alerts]}
        _write(stem.with_suffix(".json"), json.dumps(payload, indent=2, default=str))
        _write(stem.with_suffix(".md"), self._markdown(outcome))
        return stem

    def _markdown(self, outcome: str) -> str:
        lines = [f"# {self.job} {self.period}: {self.scope}", "", f"**Outcome:** {outcome}", ""]
        by_check = defaultdict(list)
        for a in self.alerts:
            by_check[(a.severity, a.check_name)].append(a)
        for (severity, check), items in sorted(by_check.items()):
            lines.append(f"## {severity.upper()}: {check} ({len(items)})")
            lines.append("")
            for a in items:
                entity = f"`{a.entity_id}` " if a.entity_id else ""
                lines.append(f"- {entity}{a.detail}")
            lines.append("")
        return "\n".join(lines)


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)
