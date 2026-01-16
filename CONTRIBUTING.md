# Development workflow

Changes move through `feature/*` → `develop` → `master` → `production`.

| Branch | Purpose |
| --- | --- |
| `feature/<description>` | One focused change, created from `develop` |
| `develop` | Integrated development work |
| `master` | Release candidate being validated |
| `production` | Approved release source |
| `main` | Preserved initial import for compatibility |

The initial production branch contains the prototype baseline. Creating this
branch does not deploy the application or establish production readiness.
All three long-lived branches initially share the December 2025 import.
Branches under `backup/*` and the old `feature/step-1-ingestion` retain legacy
history locally. Do not publish them or merge them into the new history.

## Start a change

After the remote branches have been published, start from an updated develop branch.

```bash
git switch develop
git pull --ff-only origin develop
git switch -c feature/describe-your-change
```

Keep commits focused. Run the tests before opening a pull request.

```bash
.venv/bin/python -m unittest discover -s tests -v
git push -u origin feature/describe-your-change
```

Open a draft pull request targeting `develop`. Explain the behavior changed and
the validation performed. Keep downloaded documents, databases, credentials,
model weights and virtual environments outside Git.

## Promote a release

1. Review and merge feature pull requests into `develop`.
2. Open a pull request from `develop` to `master` for release validation.
3. Test the candidate, including ingestion and extraction with representative
   local documents. Record skipped tests and unresolved issues.
4. Open a pull request from `master` to `production` after approval.
5. Tag the approved production commit with a version such as `v0.1.0`.

Use merge commits for promotions between long-lived branches to preserve shared
ancestry. Return any release fixes to `develop` before beginning the next release.
Deployment must be configured separately.

## GitHub settings to apply

Set `develop` as the default branch. Protect `develop`, `master` and `production`
with pull requests, review approval, and blocked force pushes and deletion.
Add required CI checks once a CI workflow exists and has run successfully.
These are intended repository settings. This document does not enforce them.

Commit identity and remotes are configured locally for this repository.
Future commits normally use their actual creation date. The December 2025 dates
belong to the initial import history.
