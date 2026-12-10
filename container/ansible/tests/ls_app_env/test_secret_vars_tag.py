#!/usr/bin/env python3
"""Keep the LeagueSphere secret loader out of unrelated playbook runs.

`ls_app/tasks/main.yaml` loads secret_main.yaml / secret_stage.yaml. It used to be
tagged `always`, so ANY `servyy.yml` run -- including a narrowly filtered system
deploy -- failed on a controller without those gitignored, operator-local files.

The loader must instead carry exactly the tags under which the role can run: the
parent `ls` tag plus every `ls.app*` tag from the role and its callers.
"""

import re
import unittest
from pathlib import Path

import yaml

ANSIBLE = Path(__file__).resolve().parents[2]
TASKS = ANSIBLE / "roles/ls_app/tasks/main.yaml"
TASKS_DIR = TASKS.parent
PLAY = ANSIBLE / "leaguesphere.yml"


def loader_tags():
    tasks = yaml.safe_load(TASKS.read_text())
    loaders = [task for task in tasks if "include_vars" in task]
    if len(loaders) != 1:
        raise AssertionError(
            "expected exactly one include_vars task in ls_app/tasks/main.yaml"
        )
    return set(loaders[0].get("tags", []))


def required_tags():
    tags = set(
        re.findall(
            r"ls\.app[a-z.]*",
            "\n".join(p.read_text() for p in TASKS_DIR.glob("*.yaml")),
        )
    )
    # Role invocations in leaguesphere.yml add tags that are not repeated in the
    # task files themselves (prod/stage/current/jail and the parent `ls` tag).
    tags |= set(re.findall(r"ls\.app[a-z.]*", PLAY.read_text()))
    tags.add("ls")
    return tags


class SecretVarsTagTest(unittest.TestCase):
    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_secret_loader_is_not_tagged_always(self):
        self.assertNotIn("always", loader_tags())

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_secret_loader_covers_every_ls_app_tag(self):
        missing = required_tags() - loader_tags()
        self.assertEqual(
            set(),
            missing,
            "ls_app tags missing from the secret loader: %s" % sorted(missing),
        )


if __name__ == "__main__":
    unittest.main()
