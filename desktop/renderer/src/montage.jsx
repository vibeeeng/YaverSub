import React, { useEffect, useMemo, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";
import {
  formatHumanTime,
  millisecondsToTimeFields,
  timeFieldsToMilliseconds
} from "./montage-time.mjs";


const MAX_ASSETS = 20;
const MAX_CLIPS = 30;
const MIN_CLIP_DURATION_MS = 100;
const MAX_DURATION_MS = 7_200_000;
const SUPPORTED_EXTENSIONS = new Set([".mp4", ".mov", ".webm", ".mkv"]);


function createId(prefix) {
  if (globalThis.crypto?.randomUUID) {
    return `${prefix}-${globalThis.crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}


function fileExtension(file) {
  const name = file?.name || "";
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}


function formatDuration(milliseconds) {
  if (!Number.isFinite(milliseconds)) return "Duration unavailable";
  const totalSeconds = Math.max(0, milliseconds) / 1000;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toFixed(3).padStart(6, "0")}`;
}


export function createEmptyMontageDraft() {
  return {
    outputProfile: "landscape_1080p30",
    assets: [],
    clips: [],
    activeAssetId: null
  };
}


export function buildMontageManifest(draft) {
  return {
    version: 1,
    output_profile: draft.outputProfile,
    background: "#000000",
    assets: draft.assets.map((asset, fileIndex) => ({
      id: asset.id,
      file_index: fileIndex,
      original_name: asset.file.name
    })),
    clips: draft.clips.map((clip) => ({
      id: clip.id,
      asset_id: clip.assetId,
      in_ms: Math.round(Number(clip.inMs)),
      out_ms: Math.round(Number(clip.outMs))
    }))
  };
}


export function validateMontageDraft(draft) {
  const totalDurationMs = draft.clips.reduce(
    (total, clip) => total + Math.max(0, Number(clip.outMs) - Number(clip.inMs)),
    0
  );
  if (draft.assets.length < 1 || draft.assets.length > 20) return "Select 1-20 videos.";
  if (draft.clips.length < 1 || draft.clips.length > 30) return "Add 1-30 clips.";
  if (draft.clips.some((clip) => Number(clip.outMs) - Number(clip.inMs) < 100)) {
    return "The clip must be at least 0.1 seconds long.";
  }
  if (totalDurationMs > 7200000) return "The total duration cannot exceed 2 hours.";
  return "";
}


export function HelpTip({
  id,
  label,
  placement = "start",
  children
}) {
  return (
    <span className={`helpTipPlacement helpTip-${placement}`}>
      <span className="helpTip">
        <button
          type="button"
          className="helpTipTrigger"
          aria-label={label}
          aria-describedby={id}
        >
          <HelpCircle aria-hidden="true" size={16} />
        </button>
        <span className="helpTooltip" id={id} role="tooltip">
          {children}
        </span>
      </span>
    </span>
  );
}


export function ControlHint({
  id,
  text,
  placement = "start",
  children
}) {
  return (
    <span className={`controlHint helpTip-${placement}`}>
      {React.cloneElement(children, { "aria-describedby": id })}
      <span className="helpTooltip" id={id} role="tooltip">
        {text}
      </span>
    </span>
  );
}


export function MontageEditor({ draft, onChange, disabled, error }) {
  const [previewUrl, setPreviewUrl] = useState("");
  const [inTime, setInTime] = useState({ minutes: "0", seconds: "0" });
  const [outTime, setOutTime] = useState({ minutes: "0", seconds: "0" });
  const [localError, setLocalError] = useState("");
  const videoRef = useRef(null);
  const activeAsset = draft.assets.find((asset) => asset.id === draft.activeAssetId) || null;
  const totalDurationMs = useMemo(
    () => draft.clips.reduce(
      (total, clip) => total + Math.max(0, Number(clip.outMs) - Number(clip.inMs)),
      0
    ),
    [draft.clips]
  );

  useEffect(() => {
    if (!activeAsset?.file) {
      setPreviewUrl("");
      return undefined;
    }
    const objectUrl = URL.createObjectURL(activeAsset.file);
    setPreviewUrl(objectUrl);
    setInTime(millisecondsToTimeFields(0));
    setOutTime(millisecondsToTimeFields(activeAsset.durationMs));
    return () => URL.revokeObjectURL(objectUrl);
  }, [activeAsset?.file]);

  function chooseAsset(assetId) {
    setLocalError("");
    onChange({ ...draft, activeAssetId: assetId });
  }

  function addFiles(fileList) {
    const incoming = Array.from(fileList || []);
    const unsupported = incoming.find((file) => !SUPPORTED_EXTENSIONS.has(fileExtension(file)));
    if (unsupported) {
      setLocalError("Add MP4, MOV, WEBM, or MKV videos only.");
      return;
    }
    if (draft.assets.length + incoming.length > MAX_ASSETS) {
      setLocalError("You can add a maximum of 20 videos.");
      return;
    }
    const additions = incoming.map((file) => ({
      id: createId("asset"),
      file,
      durationMs: null
    }));
    if (!additions.length) return;
    onChange({
      ...draft,
      assets: [...draft.assets, ...additions],
      activeAssetId: draft.activeAssetId || additions[0].id
    });
    setLocalError("");
  }

  function removeAsset(assetId) {
    const removedIndex = draft.assets.findIndex((asset) => asset.id === assetId);
    const assets = draft.assets.filter((asset) => asset.id !== assetId);
    const clips = draft.clips.filter((clip) => clip.assetId !== assetId);
    let activeAssetId = draft.activeAssetId;
    if (activeAssetId === assetId) {
      activeAssetId = assets[Math.min(removedIndex, assets.length - 1)]?.id || null;
    }
    onChange({ ...draft, assets, clips, activeAssetId });
    setLocalError("");
  }

  function updateActiveDuration() {
    const durationMs = Math.round((videoRef.current?.duration || 0) * 1000);
    if (!activeAsset || !Number.isFinite(durationMs) || durationMs <= 0) return;
    onChange({
      ...draft,
      assets: draft.assets.map((asset) => (
        asset.id === activeAsset.id ? { ...asset, durationMs } : asset
      ))
    });
    setOutTime(millisecondsToTimeFields(durationMs));
  }

  function useCurrentTime(setter) {
    const milliseconds = Math.round((videoRef.current?.currentTime || 0) * 1000);
    setter(millisecondsToTimeFields(milliseconds));
  }

  function addClip() {
    const start = timeFieldsToMilliseconds(inTime.minutes, inTime.seconds);
    const end = timeFieldsToMilliseconds(outTime.minutes, outTime.seconds);
    if (!activeAsset) {
      setLocalError("Select a source video first.");
      return;
    }
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start) {
      setLocalError("Enter valid Start and End values.");
      return;
    }
    if (end - start < MIN_CLIP_DURATION_MS) {
      setLocalError("The clip must be at least 0.1 seconds long.");
      return;
    }
    if (activeAsset.durationMs && end > activeAsset.durationMs + 50) {
      setLocalError("The clip cannot exceed the source duration.");
      return;
    }
    if (draft.clips.length >= MAX_CLIPS) {
      setLocalError("You can add a maximum of 30 clips.");
      return;
    }
    if (totalDurationMs + end - start > MAX_DURATION_MS) {
      setLocalError("The total duration cannot exceed 2 hours.");
      return;
    }
    onChange({
      ...draft,
      clips: [
        ...draft.clips,
        {
          id: createId("clip"),
          assetId: activeAsset.id,
          inMs: start,
          outMs: end
        }
      ]
    });
    setLocalError("");
  }

  function removeClip(clipId) {
    onChange({
      ...draft,
      clips: draft.clips.filter((clip) => clip.id !== clipId)
    });
  }

  function moveClip(index, offset) {
    const destination = index + offset;
    if (destination < 0 || destination >= draft.clips.length) return;
    const clips = [...draft.clips];
    [clips[index], clips[destination]] = [clips[destination], clips[index]];
    onChange({ ...draft, clips });
  }

  return (
    <section className="montage-editor" aria-label="Montage editor">
      <div className="montage-section montage-sources">
        <div className="montage-section-header">
          <span className="montage-section-title">
            <strong>Source videos</strong>
            <HelpTip id="montage-sources-help" label="Source videos help">
              Add the videos you want to use in the montage. You can create
              multiple clips from the same video.
            </HelpTip>
          </span>
          <small>{draft.assets.length} / 20</small>
        </div>
        <label className="montage-file-input">
          Add video
          <input
            type="file"
            multiple
            accept=".mp4,.mov,.webm,.mkv"
            disabled={disabled || draft.assets.length >= MAX_ASSETS}
            onChange={(event) => {
              addFiles(event.target.files);
              event.target.value = "";
            }}
          />
        </label>
        <small>Maximum 20 videos</small>
        <div className="montage-asset-list">
          {draft.assets.length ? draft.assets.map((asset) => (
            <div className={`montage-asset-row ${asset.id === draft.activeAssetId ? "active" : ""}`} key={asset.id}>
              <button type="button" disabled={disabled} onClick={() => chooseAsset(asset.id)}>
                <span>{asset.file.name}</span>
                <small>{formatDuration(asset.durationMs)}</small>
              </button>
              <ControlHint
                id={`montage-remove-source-${asset.id}`}
                text="Removes this video and all of its clips from the montage."
              >
                <button
                  type="button"
                  className="montage-remove-button"
                  disabled={disabled}
                  aria-label={`Remove source ${asset.file.name}`}
                  onClick={() => removeAsset(asset.id)}
                >
                  Remove
                </button>
              </ControlHint>
            </div>
          )) : <p className="montage-empty">No source videos have been added yet.</p>}
        </div>
      </div>

      <div className="montage-section montage-preview">
        <div className="montage-section-header">
          <strong>Clip selection</strong>
          <small>{activeAsset?.file.name || "Select a source"}</small>
        </div>
        {previewUrl ? (
          <video
            key={previewUrl}
            ref={videoRef}
            controls
            preload="metadata"
            src={previewUrl}
            onLoadedMetadata={updateActiveDuration}
          />
        ) : <p className="montage-empty">Select a source to preview.</p>}
        <div className="montage-cut-fields">
          <fieldset className="montage-time-group">
            <legend className="montage-field-label">
              Start
              <HelpTip id="montage-start-help" label="Start time help">
                Enter the minute and second where the clip starts, or move the
                video to the frame you want and use the player time.
              </HelpTip>
            </legend>
            <div className="montage-time-parts">
              <label>
                Minutes
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={inTime.minutes}
                  disabled={disabled || !activeAsset}
                  onChange={(event) => setInTime((current) => ({
                    ...current,
                    minutes: event.target.value
                  }))}
                />
              </label>
              <label>
                Seconds
                <input
                  type="text"
                  inputMode="decimal"
                  pattern="[0-9]+([.,][0-9]{1,3})?"
                  value={inTime.seconds}
                  disabled={disabled || !activeAsset}
                  onChange={(event) => setInTime((current) => ({
                    ...current,
                    seconds: event.target.value
                  }))}
                />
              </label>
            </div>
          </fieldset>
          <fieldset className="montage-time-group">
            <legend className="montage-field-label">
              End
              <HelpTip id="montage-end-help" label="End time help">
                Enter the minute and second where the clip ends. The end time
                must be at least 0.1 seconds after the start time.
              </HelpTip>
            </legend>
            <div className="montage-time-parts">
              <label>
                Minutes
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={outTime.minutes}
                  disabled={disabled || !activeAsset}
                  onChange={(event) => setOutTime((current) => ({
                    ...current,
                    minutes: event.target.value
                  }))}
                />
              </label>
              <label>
                Seconds
                <input
                  type="text"
                  inputMode="decimal"
                  pattern="[0-9]+([.,][0-9]{1,3})?"
                  value={outTime.seconds}
                  disabled={disabled || !activeAsset}
                  onChange={(event) => setOutTime((current) => ({
                    ...current,
                    seconds: event.target.value
                  }))}
                />
              </label>
            </div>
          </fieldset>
        </div>
        <div className="montage-inline-actions">
          <ControlHint
            id="montage-set-start-help"
            text="Use the player's current time as the clip start."
          >
            <button type="button" disabled={disabled || !activeAsset} onClick={() => useCurrentTime(setInTime)}>
              Use the player's current time as the clip start.
            </button>
          </ControlHint>
          <ControlHint
            id="montage-set-end-help"
            text="Use the player's current time as the clip end."
          >
            <button type="button" disabled={disabled || !activeAsset} onClick={() => useCurrentTime(setOutTime)}>
              Use the player's current time as the clip end.
            </button>
          </ControlHint>
          <ControlHint
            id="montage-add-clip-help"
            text="Adds the selected start and end range to the end of the timeline."
          >
            <button type="button" disabled={disabled || !activeAsset || draft.clips.length >= MAX_CLIPS} onClick={addClip}>
              Add clip
            </button>
          </ControlHint>
        </div>
      </div>

      <div className="montage-section montage-timeline-section">
        <div className="montage-section-header montage-summary">
          <span className="montage-section-title">
            <strong>Timeline</strong>
            <HelpTip
              id="montage-timeline-help"
              label="Timeline help"
              placement="end"
            >
              The timeline order is the final video order. Use the Up and Down
              buttons to rearrange clips.
            </HelpTip>
          </span>
          <small>{formatDuration(totalDurationMs)} · {draft.clips.length} / 30</small>
        </div>
        <small>Maximum 30 clips</small>
        <p className="montage-help-copy">
          The timeline order is the final video order. Arrange clips with the
          Up and Down buttons.
        </p>
        <ol className="montage-clip-list" id="desktopMontageTimeline">
          {draft.clips.length ? draft.clips.map((clip, index) => {
            const source = draft.assets.find((asset) => asset.id === clip.assetId);
            return (
              <li className="montage-clip-row" key={clip.id}>
                <div>
                  <strong>{source?.file.name || "Source removed"}</strong>
                  <small>
                    {formatHumanTime(clip.inMs)} → {formatHumanTime(clip.outMs)}
                    {" · "}
                    {formatHumanTime(clip.outMs - clip.inMs)}
                  </small>
                </div>
                <div className="montage-clip-actions">
                  <ControlHint
                    id={`montage-move-up-${clip.id}`}
                    text="Moves this clip one position earlier in the final video."
                  >
                    <button type="button" disabled={disabled || index === 0} aria-label="Move clip up" onClick={() => moveClip(index, -1)}>
                      Up
                    </button>
                  </ControlHint>
                  <ControlHint
                    id={`montage-move-down-${clip.id}`}
                    text="Moves this clip one position later in the final video."
                  >
                    <button type="button" disabled={disabled || index === draft.clips.length - 1} aria-label="Move clip down" onClick={() => moveClip(index, 1)}>
                      Down
                    </button>
                  </ControlHint>
                  <ControlHint
                    id={`montage-delete-${clip.id}`}
                    text="Removes this clip from the timeline while keeping the source video."
                  >
                    <button type="button" disabled={disabled} aria-label="Delete clip" onClick={() => removeClip(clip.id)}>
                      Delete
                    </button>
                  </ControlHint>
                </div>
              </li>
            );
          }) : <li className="montage-empty">No timeline clips have been added yet.</li>}
        </ol>
      </div>

      {localError || error ? (
        <div className="montage-error" role="alert">{localError || error}</div>
      ) : null}
    </section>
  );
}
