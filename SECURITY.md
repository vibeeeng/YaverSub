# Security Policy

## Supported Versions

Security fixes are currently supported for the current `main` branch and, once releases are published, the latest official release. Older releases, modified builds, and unofficial builds are not supported.

## Reporting a Vulnerability

Do not report security vulnerabilities through public GitHub issues. Submit a private report through [GitHub Security Advisories](https://github.com/vibeeeng/YaverSub/security/advisories/new).

Please include the affected version or commit, platform, potential impact, reproduction steps, and, when practical, a minimal proof of concept.

Do not include API keys, real video or audio, transcripts, personal data, credentials, or real `.env` contents in a report. Use minimal synthetic data when an example is necessary.

The maintainer will review and validate reports within a reasonable period and coordinate disclosure as appropriate. No specific resolution timeline is guaranteed.

## Security Boundaries

- YaverSub is a local-first desktop and web application.
- The local FastAPI service must remain bound to the loopback interface (`127.0.0.1`).
- The local API does not provide authentication and must not be exposed to the internet, a LAN, or any untrusted interface.
- During Groq workflows, media chunks and text may be sent to the external Groq service. Users should consider data sensitivity and the provider's policies before processing content.
- Video and subtitle processing uses FFmpeg. Use only trusted media and trusted FFmpeg builds.
- Do not share real credentials, user media, transcripts, subtitles, rendered outputs, or other generated user data as vulnerability examples.

These boundaries describe the intended deployment model; they are not a guarantee that the software is free of vulnerabilities.
