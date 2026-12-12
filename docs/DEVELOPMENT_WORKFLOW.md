# Development Workflow

## Branches

- `main` is always releasable: protected, CI must pass, changes arrive by pull request only.
- Work branches are short-lived and named `<type>/<short-description>`, e.g.
  `feature/family-members`, `fix/upload-retry`, `chore/upgrade-agp`, `docs/security-model`.
  Branches created by automation may use their own prefix (e.g. `claude/…`).
- Rebase on `main` before review; squash-merge to keep history linear.
- Release tags: `vMAJOR.MINOR.PATCH` (app and API versioned independently when needed:
  `android-v0.2.0`, `api-v0.2.0`).

## Commits

[Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <summary in imperative mood>

<why the change is needed, if not obvious>
```

Types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`, `ci`, `perf`, `security`.
Scopes: `android`, `backend`, `infra`, `db`, `design`, `docs`.
Example: `feat(backend): add family membership authorisation dependency`.

## Pull requests

- One logical change; include tests and doc updates.
- Description: what, why, how it was tested, screenshots for UI, migration notes.
- Checklist: no secrets; no medical data in logs/fixtures (use synthetic data only);
  migrations reversible; accessibility considered for UI.

## Milestones and tracking

- GitHub milestones `M0`–`M9` mirror [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md).
- Labels: area (`android`, `backend`, `infra`, `design`, `security`, `docs`), type
  (`feature`, `bug`, `tech-debt`), priority (`p0`–`p3`).
- Architecture-affecting changes add or supersede an ADR in
  [decisions/TECHNOLOGY_DECISIONS.md](decisions/TECHNOLOGY_DECISIONS.md).

## Local checks before pushing

```bash
scripts/test-backend.sh           # backend: format, lint, types, tests
scripts/lint-android.sh           # Kotlin style
(cd android && ./gradlew testDebugUnitTest lintDebug)
```

## Test data

Never use real patient data in development, tests, screenshots or bug reports. Use
synthetic families and documents only.
