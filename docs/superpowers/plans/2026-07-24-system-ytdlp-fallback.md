# System yt-dlp Fallback Implementation Plan

> **For agentic workers:** Execute inline with test-driven development. Do not
> delegate, stage, commit, push, or run real network/media tests.

**Goal:** Reuse a valid system yt-dlp when no app-managed executable exists.

**Architecture:** Extend the Electron tool manager with injected executable
discovery. Status returns the selected source and path; backend startup consumes
that selected path. Managed installation remains the only update target.

**Tech Stack:** Electron main process, Node.js `child_process`, React source
contract tests, Node built-in test runner.

## Global Constraints

- Managed executable always has priority.
- Discovery and version checks use no shell and have bounded execution.
- System executables are never modified by install/update.
- No real network, yt-dlp download, or media processing in tests.

### Task 1: Tool resolution

**Files:**
- Modify: `desktop/main/ytdlp-tool-manager.test.js`
- Modify: `desktop/main/ytdlp-tool-manager.js`

- [ ] Add failing tests for valid system fallback, managed precedence, and
  unusable system candidates.
- [ ] Run `node --test desktop/main/ytdlp-tool-manager.test.js` and verify the
  new assertions fail because system discovery is absent.
- [ ] Inject a `findSystemExecutable` dependency, resolve and validate the
  candidate only when the managed executable is absent, and return
  `source`/`executablePath` from status.
- [ ] Re-run the focused test and verify it passes.

### Task 2: Backend and renderer integration

**Files:**
- Modify: `desktop/main/downloader-integration.test.js`
- Modify: `desktop/main/main.js`
- Modify: `desktop/renderer/src/downloader.jsx`
- Modify: `tests/test_desktop_renderer_source.py`

- [ ] Add failing source/integration assertions for passing the selected path
  and showing the system-source status.
- [ ] Run both focused test files and verify the new assertions fail.
- [ ] Make backend startup await the selected tool status and pass its path;
  update installed-state copy for `source === "system"`.
- [ ] Re-run the focused tests and the combined downloader Node tests.

### Task 3: Documentation and verification

**Files:**
- Modify: `README.md`
- Modify: `docs/feature.md`
- Modify: `docs/tech.md`

- [ ] Document managed-first/system-fallback behavior and ownership.
- [ ] Run the focused Python source tests, Node downloader tests,
  `git diff --check`, and scoped Git status review.
