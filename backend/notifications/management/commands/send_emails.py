import logging
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from notifications.services import send_next

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send queued email. With --watch, keep running and send email as it arrives."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--interval", type=float, default=3.0)

    def handle(self, watch, interval, **options):
        while True:
            try:
                while send_next():
                    pass
            except DatabaseError:
                if not watch:
                    raise
                log.exception("Database unavailable; will retry")
            if not watch:
                return
            close_old_connections()
            time.sleep(interval)
