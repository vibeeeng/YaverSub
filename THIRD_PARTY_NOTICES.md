# Third-Party Notices

YaverSub source code is licensed under `GPL-3.0-only`. Dependencies and external tools retain their own licenses. This document does not replace upstream license texts. It records the source repository's direct-dependency policy; any published binary requires a separate, complete transitive SBOM and license review for the exact artifacts shipped.

## Python direct dependencies

### Runtime

| Dependency | Version policy | SPDX license identifier | Official upstream/project URL |
| --- | --- | --- | --- |
| `fastapi` | `>=0.115.0` | `MIT` | [fastapi/fastapi](https://github.com/fastapi/fastapi) |
| `uvicorn[standard]` | `>=0.30.0` | `BSD-3-Clause` | [Kludex/uvicorn](https://github.com/Kludex/uvicorn) |
| `python-dotenv` | `>=1.0.1` | `BSD-3-Clause` | [theskumar/python-dotenv](https://github.com/theskumar/python-dotenv) |
| `python-multipart` | `>=0.0.9` | `Apache-2.0` | [Kludex/python-multipart](https://github.com/Kludex/python-multipart) |
| `groq` | `>=0.11.0` | `Apache-2.0` | [groq/groq-python](https://github.com/groq/groq-python) |
| `pydantic` | `>=2.8.0` | `MIT` | [pydantic/pydantic](https://github.com/pydantic/pydantic) |
| `numpy` | `>=1.26.0` | `BSD-3-Clause` | [numpy/numpy](https://github.com/numpy/numpy) |
| `soundfile` | `>=0.12.1` | `BSD-3-Clause` | [bastibe/python-soundfile](https://github.com/bastibe/python-soundfile) |

### Optional development

| Dependency | Version policy | SPDX license identifier | Official upstream/project URL |
| --- | --- | --- | --- |
| `httpx` | `>=0.27.0` | `BSD-3-Clause` | [encode/httpx](https://github.com/encode/httpx) |
| `pytest` | `>=8.3.0` | `MIT` | [pytest-dev/pytest](https://github.com/pytest-dev/pytest) |

### Python build-system dependencies

| Dependency | Version policy | SPDX license identifier | Official upstream/project URL |
| --- | --- | --- | --- |
| `setuptools` | `>=69` | `MIT` | [pypa/setuptools](https://github.com/pypa/setuptools) |
| `wheel` | Unpinned | `MIT` | [pypa/wheel](https://github.com/pypa/wheel) |

## Node and Electron direct dependencies

Resolved versions and SPDX identifiers below are taken from the root and package records in `package-lock.json`.

### Runtime

| Dependency | Version policy | Resolved version | SPDX license identifier | Official upstream URL |
| --- | --- | --- | --- | --- |
| `@vitejs/plugin-react` | `^5.1.1` | `5.2.0` | `MIT` | [vitejs/vite-plugin-react](https://github.com/vitejs/vite-plugin-react) |
| `electron-squirrel-startup` | `^1.0.1` | `1.0.1` | `Apache-2.0` | [mongodb-js/electron-squirrel-startup](https://github.com/mongodb-js/electron-squirrel-startup) |
| `lucide-react` | `^0.468.0` | `0.468.0` | `ISC` | [lucide-icons/lucide](https://github.com/lucide-icons/lucide) |
| `react` | `^18.3.1` | `18.3.1` | `MIT` | [facebook/react](https://github.com/facebook/react) |
| `react-dom` | `^18.3.1` | `18.3.1` | `MIT` | [facebook/react](https://github.com/facebook/react) |
| `vite` | `^6.0.1` | `6.4.2` | `MIT` | [vitejs/vite](https://github.com/vitejs/vite) |

### Development

| Dependency | Version policy | Resolved version | SPDX license identifier | Official upstream URL |
| --- | --- | --- | --- | --- |
| `@electron-forge/cli` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `@electron-forge/maker-deb` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `@electron-forge/maker-rpm` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `@electron-forge/maker-squirrel` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `@electron-forge/maker-zip` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `@electron-forge/plugin-vite` | `^7.6.0` | `7.11.1` | `MIT` | [electron/forge](https://github.com/electron/forge) |
| `electron` | `^33.2.1` | `33.4.11` | `MIT` | [electron/electron](https://github.com/electron/electron) |

## Attribution-sensitive transitive packages

All 626 package records in `package-lock.json`, including the root record, were reviewed. MIT, ISC, BSD, and Apache-licensed transitive packages are not individually reproduced here; their license metadata remains recorded in the lockfile and their upstream notices must be preserved when redistributed.

| Package | Resolved version | SPDX license identifier | Official upstream URL | Attribution note |
| --- | --- | --- | --- | --- |
| `caniuse-lite` | `1.0.30001791` | `CC-BY-4.0` | [browserslist/caniuse-lite](https://github.com/browserslist/caniuse-lite) | Browser support data originates from [caniuse.com](https://caniuse.com/), created and maintained by Alexis Deveria; the upstream data project requests attribution to `caniuse.com`. |
| `spdx-exceptions` | `2.5.0` | `CC-BY-3.0` | [kemitchell/spdx-exceptions.json](https://github.com/kemitchell/spdx-exceptions.json) | Exception identifiers were copied from the SPDX specification. The cited upstream notice attributes the specification to the Linux Foundation and its Contributors under CC BY 3.0 Unported. `SPDX` is a Linux Foundation trademark. |

No other `CC-BY`, `OFL`, `LGPL`, `GPL`, `MPL`, or custom-license package record was present in the lockfile.

## Lucide and inline SVG assets

Inline UI glyphs in `app/static/index.html` include Lucide/Feather-derived icon geometry. Lucide is licensed under `ISC`; portions derived from Feather are Copyright (c) Cole Bemis 2013-2022 under `MIT`, and other Lucide portions are Copyright (c) Lucide Contributors 2022. See the [Lucide license](https://github.com/lucide-icons/lucide/blob/0.468.0/LICENSE). The project owner confirms that the simple YaverSub brand mark in `app/static/index.html` was created specifically for YaverSub through an AI-assisted workflow and was not copied from a third-party icon or logo source. It is distributed as part of the YaverSub source code under `GPL-3.0-only`.

## FFmpeg and external services

FFmpeg and FFprobe are not bundled in this repository; YaverSub invokes them as system-provided tools. If a published binary bundles an FFmpeg build, its exact build configuration must be reviewed separately for applicable LGPL or GPL obligations.

Groq is an external service, and its Python SDK is listed above under `Apache-2.0`. Groq service terms and data-processing terms are separate from the SDK's software license.

## yt-dlp managed executable

YaverSub does not store a yt-dlp executable in this source repository. With explicit user consent, the desktop application can download a supported asset from the official [yt-dlp stable release](https://github.com/yt-dlp/yt-dlp/releases/latest), verify it against the release `SHA2-256SUMS` file, and install it into local application data.

The upstream yt-dlp source declares the `Unlicense`. Standalone release executables can also contain components under other licenses; upstream publishes their notices in `THIRD_PARTY_LICENSES.txt` alongside the applicable artifact. Any YaverSub binary distribution must preserve the notices for the exact yt-dlp artifact used and complete a separate transitive SBOM and license review before release.
