import React, { useCallback, useEffect, useMemo, useState } from "react";

const presets = [
  { value: "best_mp4", label: "Best quality · MP4" },
  { value: "mp4_1080", label: "Up to 1080p · MP4" },
  { value: "mp4_720", label: "Up to 720p · MP4" },
  { value: "m4a", label: "Audio · M4A" }
];

const activeStatuses = new Set(["created", "downloading", "postprocessing"]);
const retryableStatuses = new Set(["failed", "cancelled", "interrupted"]);

function emptyTimeParts() {
  return { minutes: "0", seconds: "0", milliseconds: "0" };
}

function timePartsToSeconds(parts) {
  const values = [parts.minutes, parts.seconds, parts.milliseconds];
  if (values.some((value) => !/^\d+$/.test(String(value)))) {
    return null;
  }
  const [minutes, seconds, milliseconds] = values.map(Number);
  if (
    !Number.isSafeInteger(minutes) ||
    seconds > 59 ||
    milliseconds > 999
  ) {
    return null;
  }
  return minutes * 60 + seconds + milliseconds / 1000;
}

async function readError(response) {
  try {
    const payload = await response.json();
    return payload.detail || response.statusText || "The operation could not be completed.";
  } catch {
    return response.statusText || "The operation could not be completed.";
  }
}

async function requestJson(apiBaseUrl, path, options = {}) {
  if (!apiBaseUrl) {
    throw new Error("Waiting for backend information.");
  }
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {})
    }
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json();
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds)) return "Duration unknown";
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remaining).padStart(2, "0")}`
    : `${minutes}:${String(remaining).padStart(2, "0")}`;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = Math.max(0, bytes);
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 10 || unit === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unit]}`;
}

function statusLabel(status) {
  return {
    created: "Preparing",
    downloading: "Downloading",
    postprocessing: "Preparing file",
    completed: "Completed",
    cancelled: "Cancelled",
    interrupted: "Interrupted when the app closed",
    failed: "Download failed"
  }[status] || status;
}

function DownloaderSidebar({
  backendInfo,
  records,
  selectedId,
  onSelect,
  onOpenDirectory,
  onSelectDirectory
}) {
  return (
    <aside className="downloaderSidebar" aria-label="Download history">
      <section className="downloaderDirectory">
        <div>
          <strong>Download folder</strong>
          <p title={backendInfo.downloadsDir || ""}>
            {backendInfo.downloadsDir || "Waiting for folder information"}
          </p>
        </div>
        <div className="downloaderDirectoryActions">
          <button className="ghostButton" type="button" onClick={onOpenDirectory}>
            Open
          </button>
          <button className="ghostButton" type="button" onClick={onSelectDirectory}>
            Change
          </button>
        </div>
      </section>

      <section className="downloadHistory">
        <div className="downloadHistoryHeading">
          <strong>Recent downloads</strong>
          <span>{records.length}</span>
        </div>
        {records.length ? (
          <div className="downloadHistoryList">
            {records.slice(0, 20).map((item) => (
              <button
                className={`downloadHistoryItem${selectedId === item.download_id ? " selected" : ""}`}
                key={item.download_id}
                type="button"
                onClick={() => onSelect(item)}
              >
                <span>{item.title || "Untitled download"}</span>
                <small>{statusLabel(item.status)}</small>
              </button>
            ))}
          </div>
        ) : (
          <p className="downloadEmptyCopy">
            Completed and interrupted downloads appear here.
          </p>
        )}
      </section>
    </aside>
  );
}

function ToolStatus({
  status,
  busyAction,
  onInstall,
  onUpdate,
  onCheck
}) {
  if (!status) {
    return <div className="toolStatus skeletonLine">Getting yt-dlp status…</div>;
  }
  if (!status.supported) {
    return (
      <div className="toolStatus error" role="status">
        A verified yt-dlp package is not supported for this platform.
      </div>
    );
  }
  if (!status.installed || !status.version) {
    return (
      <div className="toolStatus">
        <div>
          <strong>yt-dlp installation required</strong>
          <p>Only the official stable release is installed after SHA-256 verification.</p>
        </div>
        <button
          className="primarySmall"
          disabled={Boolean(busyAction)}
          type="button"
          onClick={onInstall}
        >
          {busyAction === "install" ? "Installing…" : "Install"}
        </button>
      </div>
    );
  }
  if (status.source === "system") {
    return (
      <div className="toolStatus">
        <div>
          <strong>System yt-dlp {status.version} in use</strong>
          <p title={status.executablePath || ""}>
            {status.executablePath || "Found through the system PATH."}
          </p>
        </div>
      </div>
    );
  }
  return (
    <div className="toolStatus">
      <div>
        <strong>yt-dlp {status.version}</strong>
        <p>
          {status.updateAvailable
            ? `${status.latestVersion} is available.`
            : "The stable release is ready to use."}
        </p>
      </div>
      <div className="toolStatusActions">
        {status.updateAvailable ? (
          <button
            className="primarySmall"
            disabled={Boolean(busyAction)}
            type="button"
            onClick={onUpdate}
          >
            {busyAction === "update" ? "Updating…" : "Update"}
          </button>
        ) : null}
        <button
          className="ghostButton"
          disabled={Boolean(busyAction)}
          type="button"
          onClick={onCheck}
        >
          Check for updates
        </button>
      </div>
    </div>
  );
}

function PreviewCard({
  preview,
  preset,
  setPreset,
  rangeEnabled,
  setRangeEnabled,
  range,
  setRange,
  disabled,
  onStart
}) {
  if (!preview) return null;
  return (
    <section className="downloadPreviewCard">
      {preview.thumbnail_url ? (
        <img
          alt=""
          className="downloadThumbnail"
          src={preview.thumbnail_url}
          referrerPolicy="no-referrer"
        />
      ) : (
        <div className="downloadThumbnailPlaceholder" aria-hidden="true">
          Preview
        </div>
      )}
      <div className="downloadPreviewBody">
        <div className="downloadPreviewMeta">
          <span>{preview.extractor || "Source"}</span>
          <span>{formatDuration(preview.duration)}</span>
        </div>
        <h2>{preview.title}</h2>

        <label>
          Output format
          <select
            disabled={disabled}
            value={preset}
            onChange={(event) => setPreset(event.target.value)}
          >
            {presets.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>

        <label className="checkboxLine downloadRangeToggle">
          <input
            checked={rangeEnabled}
            disabled={disabled}
            type="checkbox"
            onChange={(event) => setRangeEnabled(event.target.checked)}
          />
          Download a specific range
        </label>
        {rangeEnabled ? (
          <div className="downloadRangeFields">
            <TimeFields
              disabled={disabled}
              label="Start"
              value={range.start}
              onChange={(start) =>
                setRange((current) => ({ ...current, start }))
              }
            />
            <div className="downloadEndRange">
              <TimeFields
                disabled={disabled || range.endAtMediaEnd}
                label="End"
                value={range.end}
                onChange={(end) =>
                  setRange((current) => ({ ...current, end }))
                }
              />
              <label className="checkboxLine downloadEndToggle">
                <input
                  checked={range.endAtMediaEnd}
                  disabled={disabled}
                  type="checkbox"
                  onChange={(event) =>
                    setRange((current) => ({
                      ...current,
                      endAtMediaEnd: event.target.checked
                    }))
                  }
                />
                Until the end of the video
              </label>
            </div>
            <p>
              Cut points may align to the nearest keyframe, so the result may
              not be frame-accurate.
            </p>
          </div>
        ) : null}
        <button
          className="primaryButton"
          disabled={disabled}
          type="button"
          onClick={onStart}
        >
          Start download
        </button>
      </div>
    </section>
  );
}

function TimeFields({ label, value, onChange, disabled }) {
  const fields = [
    { key: "minutes", label: "Minutes", max: undefined },
    { key: "seconds", label: "Seconds", max: 59 },
    { key: "milliseconds", label: "Milliseconds", max: 999 }
  ];
  return (
    <fieldset className="downloadTimeGroup" disabled={disabled}>
      <legend>{label}</legend>
      <div className="downloadTimeFields">
        {fields.map((field) => (
          <label key={field.key}>
            {field.label}
            <input
              inputMode="numeric"
              max={field.max}
              min="0"
              step="1"
              type="number"
              value={value[field.key]}
              onChange={(event) =>
                onChange({ ...value, [field.key]: event.target.value })
              }
            />
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function ProjectImportForm({
  record,
  languages,
  translationModels,
  busy,
  onCreate
}) {
  const defaultModel =
    translationModels?.default_model || translationModels?.models?.[0] || "";
  const [form, setForm] = useState({
    projectName: record.title || "",
    sourceLang: "tr",
    targets: ["en"],
    translationEnabled: true,
    translationModel: defaultModel
  });

  useEffect(() => {
    setForm((current) => ({
      ...current,
      projectName: record.title || "",
      translationModel: current.translationModel || defaultModel
    }));
  }, [record.download_id, record.title, defaultModel]);

  function toggleTarget(code) {
    setForm((current) => ({
      ...current,
      targets: current.targets.includes(code)
        ? current.targets.filter((item) => item !== code)
        : [...current.targets, code]
    }));
  }

  return (
    <form
      className="downloadProjectForm"
      onSubmit={(event) => {
        event.preventDefault();
        onCreate(form);
      }}
    >
      <h3>Create a YaverSub project</h3>
      <label>
        Project name
        <input
          maxLength="200"
          value={form.projectName}
          onChange={(event) =>
            setForm((current) => ({
              ...current,
              projectName: event.target.value
            }))
          }
        />
      </label>
      <div className="downloadProjectColumns">
        <label>
          Source language
          <select
            value={form.sourceLang}
            onChange={(event) =>
              setForm((current) => ({
                ...current,
                sourceLang: event.target.value
              }))
            }
          >
            {languages.map((language) => (
              <option key={language.code} value={language.code}>
                {language.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Translation model
          <select
            disabled={!form.translationEnabled}
            value={form.translationModel}
            onChange={(event) =>
              setForm((current) => ({
                ...current,
                translationModel: event.target.value
              }))
            }
          >
            {(translationModels?.models || []).map((model) => (
              <option key={model} value={model}>
                {model}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="checkboxLine">
        <input
          checked={form.translationEnabled}
          type="checkbox"
          onChange={(event) =>
            setForm((current) => ({
              ...current,
              translationEnabled: event.target.checked
            }))
          }
        />
        Enable translation
      </label>
      <fieldset className="downloadTargetLanguages">
        <legend>Target languages</legend>
        {languages
          .filter((language) => language.code !== form.sourceLang)
          .map((language) => (
            <label className="checkboxLine" key={language.code}>
              <input
                checked={form.targets.includes(language.code)}
                type="checkbox"
                onChange={() => toggleTarget(language.code)}
              />
              {language.label}
            </label>
          ))}
      </fieldset>
      <button className="primaryButton" disabled={busy} type="submit">
        {busy ? "Creating project…" : "Create and process project"}
      </button>
    </form>
  );
}

function DownloadProgressCard({
  record,
  busy,
  languages,
  translationModels,
  onCancel,
  onRetry,
  onOpen,
  onShow,
  onCreateProject
}) {
  if (!record) return null;
  const progress = record.progress || {};
  const bytes = progress.total_bytes
    ? `${formatBytes(progress.downloaded_bytes)} / ${formatBytes(progress.total_bytes)}`
    : formatBytes(progress.downloaded_bytes);
  return (
    <section className={`downloadProgress status-${record.status}`}>
      <div className="downloadProgressHeading">
        <div>
          <span>{statusLabel(record.status)}</span>
          <h2>{record.title}</h2>
        </div>
        <strong>{Math.round(progress.percent || 0)}%</strong>
      </div>
      <div
        aria-label={`Download progress ${Math.round(progress.percent || 0)} percent`}
        aria-valuemax="100"
        aria-valuemin="0"
        aria-valuenow={Math.round(progress.percent || 0)}
        className="downloadProgressTrack"
        role="progressbar"
      >
        <span style={{ width: `${Math.max(0, Math.min(100, progress.percent || 0))}%` }} />
      </div>
      <div className="downloadProgressMeta">
        {bytes ? <span>{bytes}</span> : null}
        {progress.speed ? <span>{formatBytes(progress.speed)}/s</span> : null}
        {Number.isFinite(progress.eta) ? <span>Remaining {formatDuration(progress.eta)}</span> : null}
        <span>{progress.phase === "postprocess" ? "FFmpeg processing" : statusLabel(record.status)}</span>
      </div>

      {record.error_detail ? (
        <p className="downloadError" role="alert">
          {record.error_detail}
        </p>
      ) : null}

      <div className="downloadRecordActions">
        {activeStatuses.has(record.status) ? (
          <button
            className="ghostButton danger"
            disabled={busy}
            type="button"
            onClick={onCancel}
          >
            Cancel
          </button>
        ) : null}
        {retryableStatuses.has(record.status) ? (
          <button className="primarySmall" disabled={busy} type="button" onClick={onRetry}>
            Retry
          </button>
        ) : null}
        {record.status === "completed" ? (
          <>
            <button className="primarySmall" type="button" onClick={onOpen}>
              Open file
            </button>
            <button className="ghostButton" type="button" onClick={onShow}>
              Show in folder
            </button>
          </>
        ) : null}
      </div>

      {record.status === "completed" && record.preset !== "m4a" ? (
        <ProjectImportForm
          busy={busy}
          languages={languages}
          record={record}
          translationModels={translationModels}
          onCreate={onCreateProject}
        />
      ) : null}
    </section>
  );
}

export function DownloaderWorkspace({
  apiBaseUrl,
  backendReady,
  languages,
  translationModels,
  onProjectCreated
}) {
  const [effectiveApiBaseUrl, setEffectiveApiBaseUrl] = useState(apiBaseUrl);
  const [backendInfo, setBackendInfo] = useState({ downloadsDir: "" });
  const [toolStatus, setToolStatus] = useState(null);
  const [toolAction, setToolAction] = useState("");
  const [records, setRecords] = useState([]);
  const [record, setRecord] = useState(null);
  const [url, setUrl] = useState("");
  const [preview, setPreview] = useState(null);
  const [preset, setPreset] = useState("best_mp4");
  const [rangeEnabled, setRangeEnabled] = useState(false);
  const [range, setRange] = useState({
    start: emptyTimeParts(),
    end: emptyTimeParts(),
    endAtMediaEnd: false
  });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    setEffectiveApiBaseUrl(apiBaseUrl);
  }, [apiBaseUrl]);

  const request = useCallback(
    (path, options) => requestJson(effectiveApiBaseUrl, path, options),
    [effectiveApiBaseUrl]
  );

  const loadRecords = useCallback(async () => {
    if (!backendReady || !effectiveApiBaseUrl) return;
    const items = await request("/downloads");
    setRecords(items);
    setRecord((current) => {
      if (!current) return items.find((item) => activeStatuses.has(item.status)) || null;
      return items.find((item) => item.download_id === current.download_id) || current;
    });
  }, [backendReady, effectiveApiBaseUrl, request]);

  useEffect(() => {
    let ignore = false;
    async function loadDesktopState() {
      if (!window.yaversub) return;
      try {
        const [info, status] = await Promise.all([
          window.yaversub.getBackendInfo(),
          window.yaversub.getYtDlpStatus()
        ]);
        if (ignore) return;
        setBackendInfo(info || {});
        if (info?.apiBaseUrl) setEffectiveApiBaseUrl(info.apiBaseUrl);
        setToolStatus(status);
        if (
          status?.installed &&
          status?.supported &&
          status?.source === "managed"
        ) {
          const checked = await window.yaversub.checkYtDlpUpdate(false);
          if (ignore) return;
          setToolStatus(checked);
          if (
            checked.updateAvailable &&
            window.confirm(
              `Update yt-dlp ${checked.version} → ${checked.latestVersion}?`
            )
          ) {
            setToolAction("update");
            const updated = await window.yaversub.updateYtDlp();
            if (!ignore) setToolStatus(updated);
          }
        }
      } catch (caught) {
        if (!ignore) setError(caught.message);
      } finally {
        if (!ignore) setToolAction("");
      }
    }
    loadDesktopState();
    return () => {
      ignore = true;
    };
  }, []);

  useEffect(() => {
    let ignore = false;
    if (backendReady && effectiveApiBaseUrl) {
      loadRecords().catch((caught) => {
        if (!ignore) setError(caught.message);
      });
    }
    return () => {
      ignore = true;
    };
  }, [backendReady, effectiveApiBaseUrl, loadRecords]);

  useEffect(() => {
    if (!record || !activeStatuses.has(record.status)) return undefined;
    let ignore = false;
    const poll = async () => {
      try {
        const next = await request(`/downloads/${record.download_id}`);
        if (ignore) return;
        setRecord(next);
        setRecords((current) => [
          next,
          ...current.filter((item) => item.download_id !== next.download_id)
        ]);
      } catch (caught) {
        if (!ignore) setError(caught.message);
      }
    };
    const timer = window.setInterval(poll, 1000);
    poll();
    return () => {
      ignore = true;
      window.clearInterval(timer);
    };
  }, [record?.download_id, record?.status, request]);

  const activeRecord = useMemo(
    () => records.find((item) => activeStatuses.has(item.status)),
    [records]
  );

  async function runToolAction(action) {
    if (!window.yaversub) {
      setError("yt-dlp management is only available in the desktop app.");
      return;
    }
    const confirmation =
      action === "install"
        ? "Download the official stable yt-dlp release and verify it with SHA-256?"
        : `Update yt-dlp ${toolStatus?.version || ""} → ${toolStatus?.latestVersion || "new release"}?`;
    if (!window.confirm(confirmation)) return;
    setToolAction(action);
    setError("");
    try {
      const status =
        action === "install"
          ? await window.yaversub.installYtDlp()
          : await window.yaversub.updateYtDlp();
      setToolStatus(status);
    } catch (caught) {
      setError(caught.message);
      setToolStatus(await window.yaversub.getYtDlpStatus());
    } finally {
      setToolAction("");
    }
  }

  async function checkForUpdate() {
    if (!window.yaversub) return;
    setToolAction("check");
    setError("");
    try {
      const status = await window.yaversub.checkYtDlpUpdate(true);
      setToolStatus(status);
      if (status.updateAvailable) {
        await runToolAction("update");
      } else if (!status.error) {
        setNotice("yt-dlp is up to date.");
      }
    } catch (caught) {
      setError(caught.message);
    } finally {
      setToolAction("");
    }
  }

  async function previewUrl(event) {
    event.preventDefault();
    setRecord(null);
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await request("/downloads/preview", {
        method: "POST",
        body: JSON.stringify({ url })
      });
      setPreview(result);
    } catch (caught) {
      setPreview(null);
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  async function startDownload() {
    let startSeconds = null;
    let endSeconds = null;
    if (rangeEnabled) {
      startSeconds = timePartsToSeconds(range.start);
      endSeconds = range.endAtMediaEnd
        ? null
        : timePartsToSeconds(range.end);
      if (
        startSeconds === null ||
        (!range.endAtMediaEnd && endSeconds === null) ||
        (!range.endAtMediaEnd && endSeconds <= startSeconds) ||
        (Number.isFinite(preview?.duration) &&
          (range.endAtMediaEnd
            ? startSeconds >= preview.duration
            : endSeconds > preview.duration + 0.001))
      ) {
        setError(
          "Check the minutes, seconds, and milliseconds fields. The start must come before the end and the range must not exceed the video duration."
        );
        return;
      }
    }
    setBusy(true);
    setError("");
    try {
      const created = await request("/downloads", {
        method: "POST",
        body: JSON.stringify({
          url: preview.url,
          preset,
          start_seconds: startSeconds,
          end_seconds: endSeconds,
          end_at_media_end: range.endAtMediaEnd && rangeEnabled
        })
      });
      setRecord(created);
      setRecords((current) => [
        created,
        ...current.filter((item) => item.download_id !== created.download_id)
      ]);
    } catch (caught) {
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  async function updateRecord(action) {
    if (!record) return;
    const actionPath =
      action === "cancel"
        ? `/downloads/${record.download_id}/cancel`
        : `/downloads/${record.download_id}/retry`;
    setBusy(true);
    setError("");
    try {
      const updated = await request(actionPath, { method: "POST" });
      setRecord(updated);
      await loadRecords();
    } catch (caught) {
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  async function selectDownloadsDirectory() {
    if (!window.yaversub) return;
    try {
      const info = await window.yaversub.selectDownloadsDir();
      if (!info?.cancelled) {
        setBackendInfo(info);
        if (info.apiBaseUrl) setEffectiveApiBaseUrl(info.apiBaseUrl);
      } else if (info.error) {
        setError(info.error);
      }
    } catch (caught) {
      setError(caught.message);
    }
  }

  async function createProject(form) {
    if (!record) return;
    setBusy(true);
    setError("");
    try {
      const job = await request(`/downloads/${record.download_id}/project`, {
        method: "POST",
        body: JSON.stringify({
          project_name: form.projectName,
          source_lang: form.sourceLang || null,
          target_languages: form.targets,
          translation_enabled: form.translationEnabled,
          translation_model: form.translationModel || null
        })
      });
      onProjectCreated(job);
    } catch (caught) {
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  const controlsDisabled =
    busy ||
    Boolean(activeRecord) ||
    !backendReady ||
    !toolStatus?.installed ||
    !toolStatus?.version;

  return (
    <div className="downloaderShell">
      <DownloaderSidebar
        backendInfo={backendInfo}
        records={records}
        selectedId={record?.download_id}
        onOpenDirectory={() => window.yaversub?.openDownloadsDir()}
        onSelect={setRecord}
        onSelectDirectory={selectDownloadsDirectory}
      />
      <main className="downloaderWorkspace">
        <header className="downloaderHeader">
          <div>
            <h1>Video Downloader</h1>
            <p>
              Preview a public link, choose a safe output format, and track the
              download in YaverSub.
            </p>
          </div>
        </header>

        <ToolStatus
          busyAction={toolAction}
          status={toolStatus}
          onCheck={checkForUpdate}
          onInstall={() => runToolAction("install")}
          onUpdate={() => runToolAction("update")}
        />

        {error ? (
          <div className="downloaderNotice error" role="alert">
            {error}
          </div>
        ) : null}
        {notice ? (
          <div className="downloaderNotice" role="status">
            {notice}
          </div>
        ) : null}

        <form className="downloadUrlForm" onSubmit={previewUrl}>
          <label htmlFor="download-url">Video URL</label>
          <div>
            <input
              id="download-url"
              placeholder="https://…"
              type="url"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
            />
            <button
              className="primaryButton"
              disabled={
                busy ||
                !url.trim() ||
                !backendReady ||
                !toolStatus?.installed ||
                !toolStatus?.version
              }
              type="submit"
            >
              {busy && !preview ? "Previewing…" : "Preview"}
            </button>
          </div>
          <small>
            Public HTTP(S) links only. Cookies, sessions, and playlists are not
            used.
          </small>
        </form>

        <PreviewCard
          disabled={controlsDisabled}
          preset={preset}
          preview={preview}
          range={range}
          rangeEnabled={rangeEnabled}
          setPreset={setPreset}
          setRange={setRange}
          setRangeEnabled={setRangeEnabled}
          onStart={startDownload}
        />

        <DownloadProgressCard
          busy={busy}
          languages={languages}
          record={record}
          translationModels={translationModels}
          onCancel={() => updateRecord("cancel")}
          onCreateProject={createProject}
          onOpen={() => window.yaversub?.openDownloadedFile(record.download_id)}
          onRetry={() => updateRecord("retry")}
          onShow={() => window.yaversub?.showDownloadedFile(record.download_id)}
        />
      </main>
    </div>
  );
}
