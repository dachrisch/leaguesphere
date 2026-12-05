import time

from django.core.management.base import BaseCommand

from league_manager.chat_agent.retention import purge_expired, release_closed_sessions
from league_manager.chat_agent.worker import process_chat_jobs, recover_stuck_jobs


class Command(BaseCommand):
    help = (
        "Process queued chat jobs: one bounded batch, or with --loop a long-"
        "running worker that also recovers stuck jobs and purges expired chats."
    )

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=5)
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--sleep", type=float, default=2.0)
        parser.add_argument(
            "--purge-every",
            type=int,
            default=900,
            help="loop iterations between purges of expired conversations",
        )
        parser.add_argument(
            "--max-iterations",
            type=int,
            default=0,
            help="stop after this many iterations (0 = run until stopped)",
        )

    def handle(self, *args, **options):
        if not options["loop"]:
            processed = process_chat_jobs(limit=options["batch"])
            self.stdout.write(self.style.SUCCESS(f"processed {processed} chat jobs"))
            return

        iteration = 0
        while True:
            if iteration % options["purge_every"] == 0:
                purge_expired()
            recover_stuck_jobs()
            release_closed_sessions()
            processed = process_chat_jobs(limit=options["batch"])
            iteration += 1
            if options["max_iterations"] and iteration >= options["max_iterations"]:
                return
            if not processed:
                time.sleep(options["sleep"])
