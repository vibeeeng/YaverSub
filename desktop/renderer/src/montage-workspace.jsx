import React from "react";
import { Clapperboard } from "lucide-react";
import {
  HelpTip,
  MontageEditor,
  validateMontageDraft
} from "./montage.jsx";

function MontageStepGuide({ draft, ready }) {
  const hasAssets = draft.assets.length > 0;
  const hasClips = draft.clips.length > 0;
  const steps = [
    {
      label: "Videoları ekle",
      detail: "Kullanacağınız kaynak videoları seçin.",
      complete: hasAssets,
      active: !hasAssets
    },
    {
      label: "Kesitleri oluştur",
      detail: "Videoyu oynatıp In ve Out noktalarını belirleyin.",
      complete: hasClips,
      active: hasAssets && !hasClips
    },
    {
      label: "Sırala ve gönder",
      detail: "Timeline sırasını ve proje ayarlarını kontrol edin.",
      complete: ready,
      active: hasClips && !ready
    }
  ];

  return (
    <ol className="montageStepGuide" aria-label="Montaj oluşturma adımları">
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
  error = ""
}) {
  const draftError = validateMontageDraft(draft);
  const ready = !draftError;

  return (
    <main className="montageWorkspace">
      <header className="montageWorkspaceHeader">
        <div>
          <p className="montageWorkspaceKicker">Montaj çalışma alanı</p>
          <h2>Videolarından tek bir akış oluştur</h2>
          <p>
            Kaynaklarını ekle, istediğin bölümleri kesit olarak seç ve final
            sırasını timeline üzerinde belirle.
          </p>
        </div>
        <Clapperboard aria-hidden="true" size={28} />
      </header>

      <MontageStepGuide draft={draft} ready={ready} />

      <MontageEditor
        draft={draft}
        onChange={onDraftChange}
        disabled={disabled}
        error={error}
      />
    </main>
  );
}
