# Releasing settfex

settfex releases through **one canonical path: pushing a `vX.Y.Z` git tag.**

The tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which:

1. validates the tag matches `pyproject.toml`,
2. runs the full CI gate (ruff, format, mypy, pytest),
3. builds the sdist + wheel, and
4. creates the GitHub Release with the changelog body + built artifacts.

**settfex is no longer published to PyPI** (since 2026-12-04, the maintainer's decision). The
workflow's PyPI publish job was removed, and there is **no upload path of any kind** in the repo:
no workflow and no script runs `twine`. ➡️ Since 2026-12-08 there are none left: every release was deleted from PyPI (the project name
stays registered). Consumers install from the repository by git tag.

**Only repository admins can create, move or delete `v*` tags** (repository ruleset "Protect
release tags", 2026-12-04). Branches are locked the same way: only admins and Dependabot can
create, update or delete one (ruleset "Branches: admin and Dependabot only"). A tag starts a release, and consumers pin tags, so a moved tag would
change what an unlocked install fetches.

## Cut a release

1. Bump the version in **both** `pyproject.toml` and `settfex/__init__.py` (keep them in sync).
2. Run `uv lock` so `uv.lock` records the new version (it pins the workspace `settfex` entry),
   and commit the updated lockfile. **Don't skip this** — the CI gate runs
   `uv sync --group dev --frozen`, which fails if `uv.lock` is out of sync with the bumped
   `pyproject.toml`.
3. Add a `## [X.Y.Z] - YYYY-MM-DD` section to `CHANGELOG.md`.
4. Commit, open a PR, and merge to `main`.
5. From an up-to-date `main`, tag and push:

   ```bash
   git checkout main && git pull --ff-only
   git tag -a vX.Y.Z -m "settfex X.Y.Z"
   git push origin vX.Y.Z
   ```

   CI does the rest — watch:
   <https://github.com/lumduan/settfex/actions/workflows/release.yml>

> **Maintainer convenience.** A local, gitignored `scripts/publish.sh` performs the same tag
> push behind pre-flight checks (version sync between `pyproject.toml` and `settfex/__init__.py`,
> a clean/synced `main`, the CHANGELOG section, and tag uniqueness). It never runs `twine`; it
> only tags. It is not shipped in the repo because the tag push above is the real interface.

## Retired: publishing to PyPI (2026-12-04)

Until 2026-12-04 the tag also published to PyPI through an OIDC Trusted Publisher, with a manual
`twine` upload as a break-glass fallback. Both are retired:

- the `publish-pypi` job is gone from `release.yml`;
- the Trusted Publisher entry on pypi.org (`release.yml` + environment `pypi`) was removed by
  the maintainer on 2026-12-04;
- the GitHub environment `pypi` was deleted on 2026-12-04 (no workflow used it any more);
- the break-glass `twine` upload is withdrawn. Do not use a `PYPI_TOKEN`.

The old setup is in this file's git history and in `CHANGELOG.md`.

## Recommended follow-up

Single-source the version (e.g. Hatchling `[tool.hatch.version] path = "settfex/__init__.py"`
with `dynamic = ["version"]`) so `pyproject.toml` and the package can never drift again. The
release workflow's validate step reads `project.version`, so adjust it if you switch.
