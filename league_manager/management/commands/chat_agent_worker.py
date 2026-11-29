from django.core.management.base import BaseCommand

from league_manager.chat_agent.worker import process_chat_jobs


class Command(BaseCommand):
    help = "Process one bounded batch of queued chat-agent jobs."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=5)

    def handle(self, *args, **options):
        processed = process_chat_jobs(limit=options["batch"])
        self.stdout.write(self.style.SUCCESS(f"processed {processed} chat jobs"))
