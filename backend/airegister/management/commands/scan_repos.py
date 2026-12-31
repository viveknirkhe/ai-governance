import logging
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from airegister.services import run_due

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Update the AI register for applications due a scan. With --watch, keep running."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--interval", type=float, default=15.0, help="seconds between checks")

    def handle(self, watch, interval, **options):
        if watch:
            self.stdout.write("Watching for applications to scan. A scan can take several minutes. Ctrl+C stops.")
        try:
            self._scan(watch, interval)
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")

    def _scan(self, watch, interval):
        while True:
            try:
                count = run_due()
                if not watch:
                    self.stdout.write(f"Scanned {count} application(s).")
                    return
            except DatabaseError:
                if not watch:
                    raise
                log.exception("Database unavailable; will retry")
            close_old_connections()
            time.sleep(interval)
