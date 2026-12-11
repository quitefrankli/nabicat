"""Maintenance job that encrypts plaintext files left in encrypted stores."""

from __future__ import annotations

import json
import logging

from web_app.data_interface import DataClass
from web_app.data_registry import get_all_data_interfaces
from web_app.encryption import client
from web_app.encryption.cipher import is_sealed
from web_app.logging_utils import log_event
from web_app.maintenance import MaintenanceReport


def encrypt_plaintext_data(dry_run: bool) -> MaintenanceReport:
    if not dry_run:
        client.require_unlocked()
    report = MaintenanceReport(summary="")
    for interface_class in get_all_data_interfaces():
        interface = interface_class()
        if interface.data_class is not DataClass.ENCRYPTED:
            continue
        for path in sorted(interface.store_directory().rglob("*.json")):
            label = interface.store_label(path)
            if is_sealed(path.read_bytes()):
                continue
            if dry_run:
                report.details.append(f"would encrypt {label}")
                continue
            try:
                interface.encrypt_plaintext_file(path)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                report.failed += 1
                log_event(
                    "encryption", "encryption.migration_file_failed", level=logging.ERROR,
                    store_path=label, error_type=type(error).__name__, exc_info=error,
                )
                continue
            report.details.append(f"encrypted {label}")
    verb = "Would encrypt" if dry_run else "Encrypted"
    report.summary = f"{verb} {len(report.details)} plaintext file(s); {report.failed} failed."
    return report
