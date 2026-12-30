#!/usr/bin/env python3
"""The mail env carries the Resend credential and is off unless switched on."""

import unittest
from pathlib import Path

import jinja2

ROLE = Path(__file__).resolve().parents[2] / "roles/ls_app"
MAIL_TEMPLATE = ROLE / "templates/ls.mail.env.j2"
LS_TEMPLATE = ROLE / "templates/ls.env.j2"

APP = dict(
    name="leaguesphere",
    db_host="fixture.db",
    db_name="fixture_db",
    db_user="fixture_user",
    db_password="fixture_password",
    moodle_url="https://moodle.example",
    moodle_wstoken="fixture-token",
    secret_key="fixture-secret",
    approval_endpoint="https://approval.example",
    approval_token="fixture-token",
    dbaccess_secret_key="fixture-key",
    email_resend_api_key="fixture-mail-secret",
)


def render(template, app, **context):
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(template.parent)),
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
    )
    variables = dict(
        app=app,
        dbeaver_dbaccess_enabled=False,
        inventory_hostname="fixture-host",
        inventory_hostname_short="fixture-host",
    )
    variables.update(context)
    return env.get_template(template.name).render(variables)


def assignments(rendered):
    result = {}
    for line in rendered.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    return result


class MailEnvTest(unittest.TestCase):
    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_email_is_off_unless_the_switch_is_set(self):
        values = assignments(render(MAIL_TEMPLATE, dict(APP)))
        self.assertEqual(values["NOTIFICATIONS_EMAIL_ENABLED"], "false")
        values = assignments(
            render(MAIL_TEMPLATE, dict(APP, notifications_email_enabled=True))
        )
        self.assertEqual(values["NOTIFICATIONS_EMAIL_ENABLED"], "true")

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_resend_settings_and_secret_are_rendered(self):
        values = assignments(render(MAIL_TEMPLATE, dict(APP)))
        self.assertEqual(values["EMAIL_HOST"], "smtp.resend.com")
        self.assertEqual(values["EMAIL_PORT"], "587")
        self.assertEqual(values["EMAIL_HOST_USER"], "resend")
        self.assertEqual(values["EMAIL_HOST_PASSWORD"], "'fixture-mail-secret'")
        self.assertEqual(values["EMAIL_USE_TLS"], "true")
        self.assertEqual(
            values["DEFAULT_FROM_EMAIL"], "'LeagueSphere <noreply@leaguesphere.app>'"
        )
        self.assertEqual(values["NOTIFICATIONS_REPLY_TO"], "'info@leaguesphere.app'")

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_ls_env_never_gets_the_mail_secret(self):
        rendered = render(LS_TEMPLATE, dict(APP))
        self.assertNotIn("EMAIL_HOST", rendered)
        self.assertNotIn("EMAIL_HOST_PASSWORD", rendered)
        self.assertNotIn("fixture-mail-secret", rendered)
        self.assertNotIn("NOTIFICATIONS_EMAIL_ENABLED", rendered)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_compose_gives_mail_env_only_to_app_and_notifications(self):
        compose = (
            (ROLE / "../../../../deployed/docker-compose.yaml").resolve().read_text()
        )
        self.assertIn("ls.mail.env", compose)
        self.assertIn("notifications:", compose)
        db_block = compose.split("  db:\n", 1)[1].split("\n  ", 1)[0]
        self.assertIn("env_file: ls.env", db_block)
        self.assertNotIn("ls.mail.env", db_block)
