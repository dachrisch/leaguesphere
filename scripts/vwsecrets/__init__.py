"""vwsecrets — Vaultwarden as primary source for repo secrets.

Shared package extracted from the servyy-container `scripts/vwsecret` tool.
See README.md and MIGRATION.md.
"""

__version__ = "0.1.0"
__all__ = ["config", "auth", "vault", "items", "resolve", "ops", "lint", "cli"]