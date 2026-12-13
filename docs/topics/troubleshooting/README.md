# Troubleshooting

Common issues, debugging guides, and solutions.

## Quick Links

- By topic: Database issues, deployment issues, feature-specific issues

## Overview

When something doesn't work, check here for known issues and solutions.
- [Designer: an expired session lands on a 404 login page](./designer-401-login-404.md): SPA 401 → `/accounts/login/` 404, and the rule that static bundles take auth URLs from the server
- [Scorecard v2: the app runs an old build after a deploy](./scorecard-v2-stale-build.md): stale bundle, cached game ids and the transient static 404s during an image swap
