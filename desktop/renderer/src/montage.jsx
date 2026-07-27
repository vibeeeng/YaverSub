import React, { useEffect, useMemo, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";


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
  if (!Number.isFinite(milliseconds)) return "Sure okunmadi";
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
  if (draft.assets.length < 1 || draft.assets.length > 20) return "1-20 video secin.";
  if (draft.clips.length < 1 || draft.clips.length > 30) return "1-30 kesit ekleyin.";
  if (draft.clips.some((clip) => Number(clip.outMs) - Number(clip.inMs) < 100)) {
    return "Kesit en az 100 ms olmali.";
  }
  if (totalDurationMs > 7200000) return "Toplam sure 2 saati gecemez.";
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
  const [inMs, setInMs] = useState(0);
  const [outMs, setOutMs] = useState(0);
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
    setInMs(0);
    setOutMs(Number(activeAsset.durationMs) || 0);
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
      setLocalError("Yalniz MP4, MOV, WEBM veya MKV video ekleyin.");
      return;
    }
    if (draft.assets.length + incoming.length > MAX_ASSETS) {
      setLocalError("Maksimum 20 video eklenebilir.");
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
    setOutMs(durationMs);
  }

  function useCurrentTime(setter) {
    setter(Math.round((videoRef.current?.currentTime || 0) * 1000));
  }

  function addClip() {
    const start = Math.round(Number(inMs));
    const end = Math.round(Number(outMs));
    if (!activeAsset) {
      setLocalError("Once bir kaynak video secin.");
      return;
    }
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start) {
      setLocalError("Gecerli In ve Out degerleri girin.");
      return;
    }
    if (end - start < MIN_CLIP_DURATION_MS) {
      setLocalError("Kesit en az 100 ms olmali.");
      return;
    }
    if (activeAsset.durationMs && end > activeAsset.durationMs + 50) {
      setLocalError("Kesit kaynak suresini asamaz.");
      return;
    }
    if (draft.clips.length >= MAX_CLIPS) {
      setLocalError("Maksimum 30 kesit eklenebilir.");
      return;
    }
    if (totalDurationMs + end - start > MAX_DURATION_MS) {
      setLocalError("Toplam sure 2 saati gecemez.");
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
    <section className="montage-editor" aria-label="Montaj editoru">
      <div className="montage-section montage-sources">
        <div className="montage-section-header">
          <span className="montage-section-title">
            <strong>Kaynak videolar</strong>
            <HelpTip id="montage-sources-help" label="Kaynak videolar yardımı">
              Montajda kullanacağınız videoları ekleyin. Aynı videodan birden
              fazla kesit oluşturabilirsiniz.
            </HelpTip>
          </span>
          <small>{draft.assets.length} / 20</small>
        </div>
        <label className="montage-file-input">
          Video ekle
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
        <small>Maksimum 20 video</small>
        <div className="montage-asset-list">
          {draft.assets.length ? draft.assets.map((asset) => (
            <div className={`montage-asset-row ${asset.id === draft.activeAssetId ? "active" : ""}`} key={asset.id}>
              <button type="button" disabled={disabled} onClick={() => chooseAsset(asset.id)}>
                <span>{asset.file.name}</span>
                <small>{formatDuration(asset.durationMs)}</small>
              </button>
              <ControlHint
                id={`montage-remove-source-${asset.id}`}
                text="Bu videoyu ve ona bağlı bütün kesitleri montajdan kaldırır."
              >
                <button
                  type="button"
                  className="montage-remove-button"
                  disabled={disabled}
                  aria-label={`${asset.file.name} kaynagini kaldir`}
                  onClick={() => removeAsset(asset.id)}
                >
                  Kaldir
                </button>
              </ControlHint>
            </div>
          )) : <p className="montage-empty">Henuz kaynak video eklenmedi.</p>}
        </div>
      </div>

      <div className="montage-section montage-preview">
        <div className="montage-section-header">
          <strong>Kesit secimi</strong>
          <small>{activeAsset?.file.name || "Kaynak secin"}</small>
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
        ) : <p className="montage-empty">Onizleme icin bir kaynak secin.</p>}
        <div className="montage-cut-fields">
          <label>
            <span className="montage-field-label">
              In (ms)
              <HelpTip id="montage-in-help" label="In noktası yardımı">
                In, kesitin başlayacağı zamandır. Videoyu istediğiniz kareye
                getirip “In = oynatıcı” düğmesini kullanabilirsiniz.
              </HelpTip>
            </span>
            <input
              type="number"
              min="0"
              step="1"
              value={inMs}
              disabled={disabled || !activeAsset}
              onChange={(event) => setInMs(event.target.value)}
            />
          </label>
          <label>
            <span className="montage-field-label">
              Out (ms)
              <HelpTip id="montage-out-help" label="Out noktası yardımı">
                Out, kesitin biteceği zamandır ve In değerinden en az 100 ms
                ileride olmalıdır.
              </HelpTip>
            </span>
            <input
              type="number"
              min="1"
              step="1"
              value={outMs}
              disabled={disabled || !activeAsset}
              onChange={(event) => setOutMs(event.target.value)}
            />
          </label>
        </div>
        <div className="montage-inline-actions">
          <ControlHint
            id="montage-set-in-help"
            text="Oynatıcının mevcut zamanını kesitin başlangıcı olarak kullanır."
          >
            <button type="button" disabled={disabled || !activeAsset} onClick={() => useCurrentTime(setInMs)}>
              In = oynatici
            </button>
          </ControlHint>
          <ControlHint
            id="montage-set-out-help"
            text="Oynatıcının mevcut zamanını kesitin bitişi olarak kullanır."
          >
            <button type="button" disabled={disabled || !activeAsset} onClick={() => useCurrentTime(setOutMs)}>
              Out = oynatici
            </button>
          </ControlHint>
          <ControlHint
            id="montage-add-clip-help"
            text="Seçili In ve Out aralığını timeline sonuna ekler."
          >
            <button type="button" disabled={disabled || !activeAsset || draft.clips.length >= MAX_CLIPS} onClick={addClip}>
              Kesit ekle
            </button>
          </ControlHint>
        </div>
      </div>

      <div className="montage-section montage-timeline-section">
        <label>
          Cikti profili
          <select
            value={draft.outputProfile}
            disabled={disabled}
            onChange={(event) => onChange({ ...draft, outputProfile: event.target.value })}
          >
            <option value="landscape_1080p30">Yatay 1920 x 1080 · 30 FPS</option>
            <option value="portrait_1080p30">Dikey 1080 x 1920 · 30 FPS</option>
            <option value="square_1080p30">Kare 1080 x 1080 · 30 FPS</option>
          </select>
        </label>
        <div className="montage-section-header montage-summary">
          <span className="montage-section-title">
            <strong>Timeline</strong>
            <HelpTip
              id="montage-timeline-help"
              label="Timeline yardımı"
              placement="end"
            >
              Timeline sırası final videonun sırasıdır. Yukarı ve Aşağı
              düğmeleriyle kesitlerin yerini değiştirebilirsiniz.
            </HelpTip>
          </span>
          <small>{formatDuration(totalDurationMs)} · {draft.clips.length} / 30</small>
        </div>
        <small>Maksimum 30 kesit</small>
        <p className="montage-help-copy">
          Timeline sırası final videonun sırasıdır. Kesitleri Yukarı ve Aşağı
          düğmeleriyle düzenleyin.
        </p>
        <ol className="montage-clip-list" id="desktopMontageTimeline">
          {draft.clips.length ? draft.clips.map((clip, index) => {
            const source = draft.assets.find((asset) => asset.id === clip.assetId);
            return (
              <li className="montage-clip-row" key={clip.id}>
                <div>
                  <strong>{source?.file.name || "Kaynak kaldirildi"}</strong>
                  <small>
                    {clip.inMs} - {clip.outMs} ms · {formatDuration(clip.outMs - clip.inMs)}
                  </small>
                </div>
                <div className="montage-clip-actions">
                  <ControlHint
                    id={`montage-move-up-${clip.id}`}
                    text="Bu kesiti final videoda bir sıra önceye taşır."
                  >
                    <button type="button" disabled={disabled || index === 0} aria-label="Kesiti yukari tasi" onClick={() => moveClip(index, -1)}>
                      Yukari
                    </button>
                  </ControlHint>
                  <ControlHint
                    id={`montage-move-down-${clip.id}`}
                    text="Bu kesiti final videoda bir sıra sonraya taşır."
                  >
                    <button type="button" disabled={disabled || index === draft.clips.length - 1} aria-label="Kesiti asagi tasi" onClick={() => moveClip(index, 1)}>
                      Asagi
                    </button>
                  </ControlHint>
                  <ControlHint
                    id={`montage-delete-${clip.id}`}
                    text="Bu kesiti timeline’dan kaldırır; kaynak video korunur."
                  >
                    <button type="button" disabled={disabled} aria-label="Kesiti sil" onClick={() => removeClip(clip.id)}>
                      Sil
                    </button>
                  </ControlHint>
                </div>
              </li>
            );
          }) : <li className="montage-empty">Henuz timeline kesiti eklenmedi.</li>}
        </ol>
      </div>

      {localError || error ? (
        <div className="montage-error" role="alert">{localError || error}</div>
      ) : null}
    </section>
  );
}
