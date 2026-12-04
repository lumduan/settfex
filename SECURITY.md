# Security Policy

## Supported versions

| Version | Supported          |
| ------- | ------------------ |
| 1.x     | :white_check_mark: |
| < 1.0   | :x:                |

Security fixes land in the latest 1.x release. There are no backports to the 0.x maintenance lines:
upgrade to the latest release.

## Reporting a vulnerability

**Please do not open a public GitHub issue for security vulnerabilities.**

Report privately via one of:

- GitHub's [private vulnerability reporting](https://github.com/lumduan/settfex/security/advisories/new)
  (Security → Report a vulnerability), or
- Email **b@candythink.com**.

Please include:

- A description of the vulnerability
- Steps to reproduce
- Affected version(s) (or commit hash)
- Any suggested mitigations

You will receive an acknowledgment within 48 hours and a status update within
7 days. Once resolved, we will coordinate disclosure timing with you, and publish a GitHub
Security Advisory (with a CVE where warranted), so that Dependabot alerts downstream users.

## Security tooling

The project runs several automated checks:

- **Bandit**: static analysis for common Python security issues (`.github/workflows/security.yml`).
- **pip-audit**: known CVEs in the locked dependencies, including every extra (same workflow).
- **Dependabot**: security alerts and updates, and weekly version updates for dependencies and
  GitHub Actions.
- **Secret scanning with push protection.**
- **CodeQL code scanning** (Python and GitHub Actions) on every pull request, every push to
  `main` and weekly.
- **Required checks:** `main` accepts changes only through pull requests whose CI passes on
  every supported Python. GitHub Actions must be pinned to commit SHAs (a repository setting),
  and only repository admins can create, move or delete `v*` release tags. Branches are locked
  the same way: only admins and Dependabot can push them.
- **Hardened workflows**:
  - every GitHub Action is pinned to a commit SHA;
  - the release workflow grants repository write access only to the one job that needs it;
  - releases are no longer published to PyPI (since 2026-12-04), so the workflow holds no
    publishing credential at all.
- **A monthly drift report** (`.github/workflows/dependency-drift.yml`): it checks the CI uv pin
  against uv's own security advisories, which pip-audit cannot see.

To run the local checks:

```bash
uv run bandit -c pyproject.toml -r settfex
uv run pip-audit
uvx zizmor --offline .github/workflows/
```

## Scope note

settfex fetches public market data from SET/TFEX, SEC (market.sec.or.th) and the Bank of
Thailand API. It is **not** officially affiliated with any of them.

- **Never commit credentials or API tokens.** Bank of Thailand tokens belong in environment
  variables or a gitignored `.env`; settfex sends them only in the `Authorization` header and
  never logs them.
