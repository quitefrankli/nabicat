"""Named maintenance jobs that admins run through ``POST /api/maintenance``.

Only jobs registered here can run: the API never executes uploaded code. Each
job lives with the subapp whose data it changes, must be safe to re-run, and
must make no changes when ``dry_run`` is true.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class MaintenanceReport:
    summary: str
    details: list[str] = field(default_factory=list)
    failed: int = 0


@dataclass(frozen=True)
class MaintenanceJob:
    name: str
    description: str
    run: Callable[[bool], MaintenanceReport]


def remove_orphaned_data(dry_run: bool) -> MaintenanceReport:
    """Run the orphan scan of every data store that has one; see ``DataInterface.remove_orphans``."""
    from web_app.data_registry import get_all_data_interfaces

    stores = (interface() for interface in get_all_data_interfaces())
    reports = [store.remove_orphans(dry_run) for store in stores if store.orphan_metadata_path() is not None]
    return MaintenanceReport(
        summary="; ".join(report.summary for report in reports),
        details=[line for report in reports for line in report.details],
        failed=sum(report.failed for report in reports),
    )


def get_maintenance_jobs() -> dict[str, MaintenanceJob]:
    # Imported lazily so this module stays importable without loading subapps.
    from web_app.encryption.maintenance import encrypt_plaintext_data
    from web_app.loft.maintenance import backfill_gallery_thumbnails
    from web_app.todoist.maintenance import extract_goal_logs

    jobs = [
        MaintenanceJob(
            name="loft-backfill-thumbnails",
            description="Create thumbnails for Loft gallery items uploaded before thumbnails existed.",
            run=backfill_gallery_thumbnails,
        ),
        MaintenanceJob(
            name="encrypt-data",
            description="Encrypt plaintext files left in encrypted data stores (Todoist, Metrics, Tubio, File Store).",
            run=encrypt_plaintext_data,
        ),
        MaintenanceJob(
            name="remove-orphans",
            description="Remove old data files that no metadata references (File Store, Tubio).",
            run=remove_orphaned_data,
        ),
        MaintenanceJob(
            name="todoist-extract-logs",
            description="Move progress logs written into Todoist goal descriptions into each goal's own log.",
            run=extract_goal_logs,
        ),
    ]
    return {job.name: job for job in jobs}
