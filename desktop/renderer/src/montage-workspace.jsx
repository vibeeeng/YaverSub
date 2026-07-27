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
          <p className="montageWorkspaceKicker">Montaj çalışma alanı</p>
          <h2>Videolarından tek bir akış oluştur</h2>
          <p>
            Kaynaklarını ekle, istediğin bölümleri kesit olarak seç ve final
            sırasını timeline üzerinde belirle.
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
              <h3>Proje ve çıktı ayarları</h3>
              <p>
                Montaj tamamlandıktan sonra başlayacak transkripsiyon ve çeviri
                seçeneklerini belirleyin.
              </p>
            </div>
            <HelpTip id="montage-settings-help" label="Proje ayarları yardımı">
              Kaynak dili konuşulan dili, hedef diller ise üretilecek
              çevirileri belirler. Çeviri kapalıysa yalnız kaynak altyazısı
              hazırlanır.
            </HelpTip>
          </div>
          <div className="montageSettingsGrid">
            <label>
              <span className="montageSettingLabel">
                Çıktı profili
                <HelpTip id="montage-profile-help" label="Çıktı profili yardımı">
                  Yatay, dikey veya kare tuvali seçer. Kaynak görüntü kırpılmaz;
                  boş alan siyah ile doldurulur.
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
                  Yatay 1920 x 1080 · 30 FPS
                </option>
                <option value="portrait_1080p30">
                  Dikey 1080 x 1920 · 30 FPS
                </option>
                <option value="square_1080p30">
                  Kare 1080 x 1080 · 30 FPS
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
                  aria-label="Montaj yükleme ilerlemesi"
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
                  Videolar yükleniyor · %{Math.round(normalizedUploadProgress)}
                </small>
              </>
            ) : error ? (
              <small role="alert">{error}</small>
            ) : (
              <small>Hazır olduğunuzda montajı oluşturabilirsiniz.</small>
            )}
          </div>
          <button
            className="primaryButton"
            disabled={disabled || !canSubmit}
            type="submit"
          >
            <UploadCloud size={18} />
            <span>{disabled ? "Yükleniyor" : "Montajı oluştur"}</span>
          </button>
        </footer>
      </form>
    </main>
  );
}
