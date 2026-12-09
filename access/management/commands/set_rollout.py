"""Break-glass rollout switch: works without the web admin (R1-8).

python manage.py set_rollout --league <slug|all|platform> --area <area|all> --mode <off|shadow|on>
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from access import actions as catalogue
from access.service.rollout import RolloutError, set_rollout
from core.authz import MODES
from gamedays.models import League


class Command(BaseCommand):
    help = "Set the rollout mode for a league and area (audited)."

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="slug, 'all' or 'platform'")
        parser.add_argument("--area", required=True, help="an area or 'all'")
        parser.add_argument("--mode", required=True, choices=MODES)
        parser.add_argument(
            "--as",
            dest="as_user",
            help="username to record in the audit trail (break-glass changes are otherwise unattributed)",
        )

    def handle(self, *args, league, area, mode, as_user=None, **options):
        by = None
        if as_user:
            try:
                by = get_user_model().objects.get(username=as_user)
            except get_user_model().DoesNotExist:
                raise CommandError(f"no user {as_user!r}")
        target = league
        if league not in ("all", "platform"):
            try:
                target = League.objects.get(slug=league)
            except League.DoesNotExist:
                raise CommandError(f"no league {league!r}")
        try:
            rows = set_rollout(league=target, area=area, mode=mode, by=by)
        except RolloutError as error:
            raise CommandError(str(error))
        self.stdout.write(f"{len(rows)} row(s) set to {mode}")
