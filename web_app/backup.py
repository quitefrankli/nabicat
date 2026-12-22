"""Full backups of the core data and every subapp's data."""

import shutil

from web_app.data_interface import DataInterface
from web_app.data_registry import get_all_data_interfaces


def run_full_backup() -> int:
    """Back up every data interface and return how many there were.

    Old backups are pruned only once the new one is complete, and an incomplete
    one is removed, so failing backups never displace good ones.
    """
    root = DataInterface()
    data_interfaces = [root, *(interface() for interface in get_all_data_interfaces())]
    backup_dir = root.generate_backup_dir()
    try:
        for data_interface in data_interfaces:
            data_interface.backup_data(backup_dir)
    except Exception:
        shutil.rmtree(backup_dir)
        raise
    root.prune_backups()
    return len(data_interfaces)
