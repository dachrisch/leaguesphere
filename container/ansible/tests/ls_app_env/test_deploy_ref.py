#!/usr/bin/env python3
"""The LeagueSphere roles honor the optional `ls_deploy_ref` checkout pin.

The leaguesphere deploy gate passes `-e ls_deploy_ref=<approved sha>` so every
sparse checkout (ls_app prod/stage + ls_demo) lands on the approved commit
instead of the moving branch. Without the variable both roles keep their
configured branch.
"""

import re
import unittest
from pathlib import Path

ANSIBLE = Path(__file__).resolve().parents[2]
LS_APP_PULL = ANSIBLE / "roles/ls_app/tasks/pull.yaml"
LS_DEMO_PULL = ANSIBLE / "roles/ls_demo/tasks/pull.yaml"


class DeployRefTest(unittest.TestCase):
    def _version(self, path):
        text = path.read_text()
        hits = re.findall(r'^\s+version:\s+"([^"]+)"', text, re.MULTILINE)
        self.assertEqual(len(hits), 1, f"expected one git version in {path}")
        return hits[0]

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_ls_app_pins_to_ls_deploy_ref_with_branch_fallback(self):
        version = self._version(LS_APP_PULL)
        self.assertIn("ls_deploy_ref", version)
        self.assertIn("app.branch", version)

    # query-assertion-exempt: Ansible template test; no Django ORM or database access.
    def test_ls_demo_pins_to_ls_deploy_ref_with_branch_fallback(self):
        version = self._version(LS_DEMO_PULL)
        self.assertIn("ls_deploy_ref", version)
        self.assertIn("demo_config.git.branch", version)


if __name__ == "__main__":
    unittest.main()
