# System yt-dlp Fallback Design

## Goal

YaverSub desktop should reuse a valid yt-dlp executable already available on
the inherited system `PATH` when its app-managed executable is absent.

## Resolution and ownership

1. Prefer the verified app-managed executable.
2. If it is absent, resolve `yt-dlp` from `PATH` without a shell and validate it
   with the existing bounded `--version` check.
3. Report whether the selected executable is `managed` or `system`, including
   the resolved system path for transparent UI copy.
4. Pass the selected executable path to FastAPI.
5. Never replace, remove, or update the system executable. Install/update
   actions continue to create or replace only the app-managed executable, which
   then takes priority.

If no valid executable is found, preserve the existing installation-required
state. Unsupported platforms and unusable executables retain readable errors.

## UI

The installed state identifies a system executable as
`Sistem yt-dlp {version} kullanılıyor` and shows its resolved path. Managed
installations keep the current version/update presentation.

## Testing

Node unit tests inject PATH discovery so they do not depend on the host or make
network requests. Tests cover managed precedence, valid system fallback,
unusable system fallback, and install/update ownership. Renderer source tests
cover the system-source status copy.
