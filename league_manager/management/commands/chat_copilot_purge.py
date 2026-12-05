from django.core.management.base import BaseCommand

from league_manager.chat_agent.retention import purge_expired


class Command(BaseCommand):
    help = "Delete expired chat conversations with their messages and jobs."

    def handle(self, *args, **options):
        deleted = purge_expired()
        self.stdout.write(self.style.SUCCESS(f"deleted {deleted} chat rows"))
