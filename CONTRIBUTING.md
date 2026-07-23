# Contributing to YaverSub

Thank you for considering a contribution to YaverSub.

## Before Opening an Issue

Search existing issues before opening a new one.

For reproducible bug reports, include the platform, YaverSub version or commit, reproduction steps, expected behavior, actual behavior, and a minimal non-sensitive log when useful.

Do not upload API keys, `.env` contents, personal videos, transcripts, subtitles, local user paths, personal data, or sensitive screenshots. Report security vulnerabilities privately by following [SECURITY.md](SECURITY.md), not through a public issue.

## Pull Requests

- Keep each change small and focused on one topic.
- Preserve the existing FastAPI, vanilla web, and Electron + React workflows unless the change explicitly requires otherwise.
- Preserve Windows and Linux behavior and the local-first security boundary.
- Add or update focused tests for behavior changes.
- Do not make real Groq calls in tests; mock provider behavior.
- Use only small, synthetic, non-sensitive fixtures with clear redistribution rights.
- Update relevant public documentation when installation, user behavior, dependencies, or commands change.
- State clearly in the pull request description which validations were run and which were not run.

## Validation

Run the relevant existing checks:

```bash
python -m pytest -q
npm run desktop:build
```

On Unix-like development environments with the project virtual environment available, `make test` runs the same pytest suite in quiet mode.

## Data and Secrets

Do not commit `.env` files, credentials, user media, transcripts, subtitles, renders, job data, logs, caches, build outputs, or local AI working files and tool outputs.

## Licensing

By submitting a contribution, you confirm that the work is your own or that you have the right to submit it. Contributions are distributed under the repository's `GPL-3.0-only` license. YaverSub does not currently require a Contributor License Agreement.

All contributors must follow the [Code of Conduct](CODE_OF_CONDUCT.md).
