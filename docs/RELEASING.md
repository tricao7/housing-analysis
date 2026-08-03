# Releasing Housing Intelligence Workspace

This repository is self-hostable and free under Apache-2.0. A release is a compatibility contract:
the version, migration sequence, changelog, containers, and documentation must agree.

## Before tagging

1. Start from a clean review of the intended changes and update [CHANGELOG.md](../CHANGELOG.md).
2. Choose a Semantic Versioning number and update [app/version.py](../app/version.py). Use a major
   version for incompatible deployment/data contracts, minor for backward-compatible capabilities,
   and patch for backward-compatible fixes.
3. Document every migration, required environment change, source-schema change, and upgrade action
   in the changelog’s release notes. Do not edit an applied migration.
4. Run the complete validation set:

   ```bash
   python -m pytest -q
   python -m ruff check app tests config.py wsgi.py
   python -m compileall -q app wsgi.py
   flask db upgrade
   flask doctor
   ```

5. Run the PostgreSQL migration upgrade → downgrade-to-base → upgrade round trip against a disposable
   database. Never run the downgrade sequence against production.
6. Build and smoke-test the release container with the documented Docker Compose workflow. Verify
   `/healthz`, `/readyz`, and the displayed version.
7. Restore a recent production-like backup into a clean database before any release with a migration.

## Tagging and publication

1. Merge through the protected default branch after CI is green.
2. Create an annotated tag named `v<version>` (for example, `v0.1.0`) and publish release notes from
   the matching changelog section.
3. Include migration/upgrade notes, configuration changes, source-license changes, known limits, and
   rollback guidance in the release description.
4. Verify the tag’s container/image, run `flask doctor`, and keep the version shown by `/healthz` and
   the footer aligned with the tag.

## After release

Open the next `[Unreleased]` section immediately. Track regressions in GitHub using the project’s
issue templates; do not treat support reports containing private account, client, property, or
credential data as public issues.
