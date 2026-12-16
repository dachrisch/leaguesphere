"""Run the fan Web Push sender (F2.5).

A dedicated process -- never the web worker and never the SSE broadcaster --
so a slow push service cannot delay a live score.
"""

from django.core.management.base import BaseCommand

from liveticker.service import push_sender


class Command(BaseCommand):
    help = "Send pending fan Web Push notifications (separate worker process)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process one batch and exit (tests/ops).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Rows per batch (default: LIVETICKER_PUSH_BATCH_SIZE).",
        )
        parser.add_argument(
            "--max-batches",
            type=int,
            default=None,
            help="Stop after this many batches (tests); default runs forever.",
        )

    def handle(self, *args, **options):
        if options["once"]:
            stats = push_sender.run_once(limit=options["limit"])
            self.stdout.write(stats.summary())
            return
        self.stdout.write(f"fan push worker: {push_sender.status_snapshot()}")
        push_sender.run_forever(
            max_batches=options["max_batches"], limit=options["limit"]
        )
