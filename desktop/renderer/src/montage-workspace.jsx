import React from "react";
import { Clapperboard, UploadCloud } from "lucide-react";
import {
  HelpTip,
  MontageEditor
} from "./montage.jsx";

function MontageStepGuide({ draft, ready }) {
  const hasAssets = draft.assets.length > 0;
  const hasClips = draft.clips.length > 0;
  const steps = [
    {
      label: "Add videos",
      detail: "Select the source videos you want to use.",
      complete: hasAssets,
      active: !hasAssets
    },
    {
      label: "Create clips",
      detail: "Play the video and set the In and Out points.",
      complete: hasClips,
      active: hasAssets && !hasClips
    },
    {
      label: "Arrange and submit",
      detail: "Review the timeline order and project settings.",
      complete: ready,
      active: hasClips && !ready
    }
  ];

  return (
    <ol className="montageStepGuide" aria-label="Montage creation steps">
      {steps.map((step, index) => (
        <li
          className={[
            step.complete ? "complete" : "",
            step.active ? "active" : ""
          ].filter(Boolean).join(" ")}
          key={step.label}
        >
          <span aria-hidden="true">{step.complete ? "✓" : index + 1}</span>
          <div>
            <strong>{step.label}</strong>
            <small>{step.detail}</small>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function MontageWorkspace({
  draft,
  onDraftChange,
  disabled = false,
  error = "",
  settingsSlot,
  onSubmit,
  canSubmit,
  uploadProgress = 0
}) {
  const normalizedUploadProgress = Math.max(
    0,
    Math.min(100, Number(uploadProgress) || 0)
  );

  return (
    <main className="montageWorkspace">
      <header className="montageWorkspaceHeader">
        <div>
          <p className="montageWorkspaceKicker">Montage workspace</p>
          <h2>Turn your videos into one continuous sequence</h2>
          <p>
            Add your sources, select the sections you want as clips, and set
            their final order on the timeline.
          </p>
        </div>
        <Clapperboard aria-hidden="true" size={28} />
      </header>

      <form className="montageWorkspaceForm" onSubmit={onSubmit}>
        <MontageStepGuide draft={draft} ready={canSubmit} />

        <MontageEditor
          draft={draft}
          onChange={onDraftChange}
          disabled={disabled}
          error={error}
        />

        <section className="montageWorkspaceSettings">
          <div className="montageWorkspaceSectionHeading">
            <div>
              <h3>Project and output settings</h3>
              <p>
                Choose the transcription and translation options that start
                after the montage is complete.
              </p>
            </div>
            <HelpTip id="montage-settings-help" label="Project settings help">
              Source language identifies the spoken language, while Target
              languages determine the translations to produce. When translation
              is disabled, only the source subtitles are prepared.
            </HelpTip>
          </div>
          <div className="montageSettingsGrid">
            <label>
              <span className="montageSettingLabel">
                Output profile
                <HelpTip id="montage-profile-help" label="Output profile help">
                  Selects a landscape, portrait, or square canvas. The source
                  image is not cropped; empty space is filled with black.
                </HelpTip>
              </span>
              <select
                value={draft.outputProfile}
                disabled={disabled}
                onChange={(event) => onDraftChange({
                  ...draft,
                  outputProfile: event.target.value
                })}
              >
                <option value="landscape_1080p30">
                  Landscape 1920 x 1080 · 30 FPS
                </option>
                <option value="portrait_1080p30">
                  Portrait 1080 x 1920 · 30 FPS
                </option>
                <option value="square_1080p30">
                  Square 1080 x 1080 · 30 FPS
                </option>
              </select>
            </label>
            {settingsSlot}
          </div>
        </section>

        <footer className="montageSubmitBar">
          <div className="montageSubmitStatus">
            {disabled ? (
              <>
                <div
                  className="montageUploadTrack"
                  aria-label="Montage upload progress"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(normalizedUploadProgress)}
                >
                  <span
                    style={{
                      width: `${normalizedUploadProgress}%`
                    }}
                  />
                </div>
                <small aria-live="polite">
                  Uploading videos · %{Math.round(normalizedUploadProgress)}
                </small>
              </>
            ) : error ? (
              <small role="alert">{error}</small>
            ) : (
              <small>Create the montage when you are ready.</small>
            )}
          </div>
          <button
            className="primaryButton"
            disabled={disabled || !canSubmit}
            type="submit"
          >
            <UploadCloud size={18} />
            <span>{disabled ? "Uploading" : "Create montage"}</span>
          </button>
        </footer>
      </form>
    </main>
  );
}
