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


def get_maintenance_jobs() -> dict[str, MaintenanceJob]:
    # Imported lazily so this module stays importable without loading subapps.
    from web_app.encryption.maintenance import encrypt_plaintext_data
    from web_app.loft.maintenance import backfill_gallery_thumbnails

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
    ]
    return {job.name: job for job in jobs}
