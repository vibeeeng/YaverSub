import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  AudioWaveform,
  Blocks,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Download,
  FileText,
  FileType,
  FolderOpen,
  Languages,
  KeyRound,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  Scissors,
  Trash2,
  UploadCloud,
  Cpu,
  XCircle,
  Eye,
  Zap,
  AlertCircle,
  AlertTriangle,
  Maximize
} from "lucide-react";
import { DownloaderWorkspace } from "./downloader.jsx";
import { buildMontageManifest, createEmptyMontageDraft, validateMontageDraft } from "./montage.jsx";
import { MontageWorkspace } from "./montage-workspace.jsx";
import "./styles.css";

const languages = [
  { code: "tr", label: "Turkce" },
  { code: "en", label: "Ingilizce" },
  { code: "de", label: "Almanca" },
  { code: "fr", label: "Fransizca" },
  { code: "es", label: "Ispanyolca" },
  { code: "it", label: "Italyanca" },
  { code: "pt", label: "Portekizce" },
  { code: "nl", label: "Hollandaca" },
  { code: "ar", label: "Arapca" },
  { code: "ru", label: "Rusca" },
  { code: "uk", label: "Ukraynaca" },
  { code: "fa", label: "Farsca" },
  { code: "ja", label: "Japonca" },
  { code: "ko", label: "Korece" },
  { code: "zh", label: "Cince" }
];

const terminalStatuses = new Set(["subtitle_generated", "rendered", "failed", "interrupted"]);
const activeDeleteStatuses = new Set([
  "created",
  "montage_rendering",
  "audio_extracting",
  "chunking",
  "transcribing",
  "translating",
  "subtitle_generating",
  "rendering"
]);
const supportedVideoExtensions = new Set([".mp4", ".mov", ".webm", ".mkv"]);
const montageRetrySuffix = "/montage/retry";
const supportedAudioExtensions = new Set([".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"]);
const renderPresets = [
  { value: "source", label: "Orijinal (GPU)" },
  { value: "fullhd_1080p_60", label: "1080p 60fps (GPU)" },
  { value: "fullhd_1080p_30", label: "1080p 30fps (GPU)" },
  { value: "hd_720p_60", label: "720p 60fps (GPU)" },
  { value: "hd_720p_30", label: "720p 30fps (GPU)" },
  { value: "sd_480p_30", label: "480p (GPU)" },
  { value: "cpu_quality", label: "CPU Quality" }
];
const renderPresetLabels = {
  source: "Orijinal (GPU)",
  fullhd_1080p_60: "1080p 60fps (GPU)",
  fullhd_1080p_30: "1080p 30fps (GPU)",
  hd_720p_60: "720p 60fps (GPU)",
  hd_720p_30: "720p 30fps (GPU)",
  sd_480p_30: "480p (GPU)",
  cpu_quality: "CPU Quality"
};
const subtitleStylePresets = [
  {
    value: "color_band",
    label: "Renkli bant",
    style: {
      style_preset: "color_band",
      position_x: 50,
      position_y: 88,
      font_size: 52,
      text_color: "#ffffff",
      outline_color: "#000000",
      box_color: "#1d4ed8",
      box_enabled: true,
      box_opacity: 60
    }
  },
  {
    value: "classic_white",
    label: "Klasik beyaz",
    style: {
      style_preset: "classic_white",
      position_x: 50,
      position_y: 86,
      font_size: 36,
      text_color: "#ffffff",
      outline_color: "#000000",
      box_color: "#000000",
      box_enabled: false,
      box_opacity: 70
    }
  },
  {
    value: "black_box",
    label: "\u015eeffaf siyah bant",
    style: {
      style_preset: "black_box",
      position_x: 50,
      position_y: 88,
      font_size: 52,
      text_color: "#ffffff",
      outline_color: "#000000",
      box_color: "#000000",
      box_enabled: true,
      box_opacity: 70
    }
  },
  {
    value: "yellow_pop",
    label: "Sar\u0131 vurgu",
    style: {
      style_preset: "yellow_pop",
      position_x: 50,
      position_y: 88,
      font_size: 54,
      text_color: "#ffd84d",
      outline_color: "#111111",
      box_color: "#000000",
      box_enabled: false,
      box_opacity: 70
    }
  },
  {
    value: "social_large",
    label: "B\u00fcy\u00fck sosyal",
    style: {
      style_preset: "social_large",
      position_x: 50,
      position_y: 72,
      font_size: 72,
      text_color: "#ffffff",
      outline_color: "#101010",
      box_color: "#111111",
      box_enabled: true,
      box_opacity: 75
    }
  }
];
const defaultSubtitleStyle = subtitleStylePresets[0].style;
const subtitleStyleLabels = Object.fromEntries(subtitleStylePresets.map((preset) => [preset.value, preset.label]));
const fallbackTranslationModels = {
  default_model: "qwen/qwen3-32b",
  models: [
    "qwen/qwen3-32b",
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant"
  ],
  fallback_order: [
    "qwen/qwen3-32b",
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant"
  ]
};
const statusLabels = {
  created: "Olusturuldu",
  montage_rendering: "Montaj render",
  audio_extracting: "Ses ayriliyor",
  audio_extracted: "Ses hazir",
  chunking: "Parcalaniyor",
  chunked: "Parcalar hazir",
  transcribing: "Transcript",
  transcribed: "Transcript hazir",
  translating: "Ceviri",
  translated: "Ceviri hazir",
  subtitle_generating: "SRT",
  subtitle_generated: "SRT hazir",
  rendering: "Render",
  rendered: "Render hazir",
  interrupted: "Kesildi",
  failed: "Hata"
};
const defaultPreviewVideoSize = { width: 1920, height: 1080 };
const defaultPreviewFrameRect = { left: 0, top: 0, width: 100, height: 100 };
const defaultPlayResX = 1920;
const defaultPlayResY = 1080;
const editSpeedPresets = [0.25, 0.5, 1, 1.25, 1.5, 2, 4];

function getLanguageLabel(code) {
  return languages.find((item) => item.code === code)?.label || code || "-";
}

function renderDownloadVersion(job, lang) {
  const settings = job?.extra?.render_settings?.[lang] || {};
  return `${job?.updated_at || ""}:${JSON.stringify(settings)}`;
}

function editVideoVersion(job, lang) {
  const editedVideo = job?.files?.edited_videos?.[lang] || "";
  const settings = job?.extra?.edit_settings?.[lang] || {};
  const imports = job?.extra?.edit_imports?.[lang] || [];
  const activeSource = job?.extra?.active_edit_source?.[lang] || {};
  return `${job?.updated_at || ""}:${editedVideo}:${JSON.stringify(settings)}:${JSON.stringify(activeSource)}:${JSON.stringify(imports)}`;
}

function activeImportId(job, lang) {
  const source = job?.extra?.active_edit_source?.[lang];
  return source?.kind === "import" ? source.id : "";
}

function isEditProgressRunning(job) {
  return job?.extra?.progress?.stages?.edit?.state === "running";
}

function isRenderProgressRunning(job) {
  return job?.extra?.progress?.stages?.render?.state === "running";
}

function renderProgressFailure(job) {
  const renderStage = job?.extra?.progress?.stages?.render;
  if (renderStage?.state !== "failed") {
    return "";
  }
  return renderStage.detail || job?.error || "Render failed";
}

function hasEditGpuEncoder(healthPayload) {
  const editEncoders = healthPayload?.edit_transform_encoders || {};
  return Boolean(editEncoders.gpu_available) || Boolean(editEncoders.available?.length);
}

function shouldContinuePolling(job) {
  return Boolean(job && (!terminalStatuses.has(job.status) || isEditProgressRunning(job) || isRenderProgressRunning(job)));
}

function canResumeJob(job) {
  return Boolean(job && (job.status === "failed" || job.status === "interrupted"));
}

function needsMontageRetry(job) {
  const state = job?.extra?.montage_progress?.state;
  return Boolean(
    job?.files?.montage_manifest
    && !job?.files?.video
    && (state === "failed" || state === "interrupted")
  );
}

function buildDownloadUrl(apiBaseUrl, jobId, kind, lang, version) {
  const url = new URL(`/jobs/${jobId}/download/${kind}`, apiBaseUrl);
  if (lang) {
    url.searchParams.set("lang", lang);
  }
  if (["render", "edited_video", "separated_video", "separated_audio"].includes(kind) && version) {
    url.searchParams.set("v", version);
  }
  return url.toString();
}

function buildEditPreviewUrl(apiBaseUrl, jobId, lang, version) {
  const url = new URL(`/jobs/${jobId}/edit/${lang}/preview`, apiBaseUrl);
  if (version) {
    url.searchParams.set("v", version);
  }
  return url.toString();
}

function formatSeconds(seconds) {
  const value = Math.max(0, Number(seconds) || 0);
  const minutes = Math.floor(value / 60);
  const wholeSeconds = Math.floor(value % 60);
  const tenths = Math.floor((value % 1) * 10);
  return `${minutes}:${String(wholeSeconds).padStart(2, "0")}.${tenths}`;
}

function formatFileSize(bytes) {
  const value = Number(bytes || 0);
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${value} B`;
}

function trimRangeStyle(trim) {
  const duration = Math.max(1, trim.duration || 1);
  const end = trim.trimEnd ?? trim.duration;
  return {
    "--trim-start": `${Math.max(0, Math.min(100, (trim.trimStart / duration) * 100))}%`,
    "--trim-end": `${Math.max(0, Math.min(100, (end / duration) * 100))}%`
  };
}

function summarizeJobError(error) {
  if (!error) {
    return "";
  }
  const text = String(error).trim();
  const lowerText = text.toLowerCase();

  // Specific common errors
  if (lowerText.includes("no render encoder") || lowerText.includes("failed to find encoder")) {
    return "Ekran karti (GPU) render destegi bulunamadi. Lutfen render preset menusunden 'CPU Quality' secin.";
  }
  if (lowerText.includes("width not divisible by 2")) {
    return "Video boyutu uyumsuzlugu: Genislik veya yukseklik tek sayi (pixel) olamaz. Lutfen farkli bir preset veya video kullanin.";
  }
  if (lowerText.includes("groq json validation failed")) {
    return "Ceviri servisi gecici olarak beklenen formati uretemedi. Lutfen tekrar deneyin.";
  }
  if (lowerText.includes("timeout") || lowerText.includes("deadline exceeded")) {
    return "Islem zaman asimina ugradi. Internet baglantinizi kontrol edip tekrar deneyin.";
  }

  const firstLine = text.split(/\r?\n/).find(Boolean) || text;
  const compact = firstLine.replace(/\s+/g, " ").trim();
  return compact.length > 140 ? `${compact.slice(0, 137)}...` : compact;
}

async function readError(response) {
  try {
    const payload = await response.json();
    return payload.detail || response.statusText;
  } catch {
    return response.statusText;
  }
}

function parseSrtTime(timeStr) {
  if (!timeStr) return 0;
  const [h, m, rest] = timeStr.split(':');
  if (!rest) return 0;
  const [s, ms] = rest.split(',');
  return parseInt(h, 10) * 3600 + parseInt(m, 10) * 60 + parseInt(s, 10) + parseInt(ms || 0, 10) / 1000;
}

function parseHashRoute(hash = window.location.hash) {
  const value = hash.replace(/^#/, "");
  const [view, jobId, lang] = value.split("/").map((part) => decodeURIComponent(part || ""));
  if (view === "edit" && jobId && lang) {
    return { view: "edit", jobId, lang };
  }
  if (view === "job" && jobId) {
    return { view: "job", jobId };
  }
  return { view: "main" };
}

function setJobHash(jobId) {
  window.location.hash = `#job/${encodeURIComponent(jobId)}`;
}

function setEditHash(jobId, lang) {
  window.location.hash = `#edit/${encodeURIComponent(jobId)}/${encodeURIComponent(lang)}`;
}

function App() {
  const [route, setRoute] = useState(() => parseHashRoute());
  const [backendConfigDialog, setBackendConfigDialog] = useState(false);
  const [activeTab, setActiveTab] = useState("project");
  const [projectsExpanded, setProjectsExpanded] = useState(false);
  const [backend, setBackend] = useState({ apiBaseUrl: "", status: "starting", ready: false, jobsDir: "" });
  const [health, setHealth] = useState(null);
  const [groqKeyStatus, setGroqKeyStatus] = useState(null);
  const [groqKeyDialogMode, setGroqKeyDialogMode] = useState(null);
  const [groqApiKey, setGroqApiKey] = useState("");
  const [groqKeyError, setGroqKeyError] = useState("");
  const [groqKeyBusy, setGroqKeyBusy] = useState(false);
  const [jobs, setJobs] = useState([]);
  const [activeJob, setActiveJob] = useState(null);
  const [notice, setNotice] = useState("");
  const [uploadNotice, setUploadNotice] = useState("");
  const [uploadProgress, setUploadProgress] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editorSourceDoc, setEditorSourceDoc] = useState(null);
  const [editorTargetDoc, setEditorTargetDoc] = useState(null);
  const [editorTargetLang, setEditorTargetLang] = useState(null);
  const [savingEditor, setSavingEditor] = useState(false);
  const [targetMenuOpen, setTargetMenuOpen] = useState(false);
  const [renderPreset, setRenderPreset] = useState("source");
  const [subtitleStyle, setSubtitleStyle] = useState(defaultSubtitleStyle);
  const [showErrorBubble, setShowErrorBubble] = useState(false);
  const [renderError, setRenderError] = useState(null);
  const [editWorkspace, setEditWorkspace] = useState(null);
  const [editTrim, setEditTrim] = useState({ trimStart: 0, trimEnd: null, duration: 0, speed: 1 });
  const [editTransformMode, setEditTransformMode] = useState(null);
  const [importedEditClips, setImportedEditClips] = useState([]);
  const [translationModels, setTranslationModels] = useState(fallbackTranslationModels);
  const [montageDraft, setMontageDraft] = useState(() => createEmptyMontageDraft());
  const [form, setForm] = useState({
    sourceLang: "tr",
    targets: ["en"],
    translationEnabled: true,
    translationModel: fallbackTranslationModels.default_model,
    file: null
  });
  const [localVideoUrl, setLocalVideoUrl] = useState(null);
  const renderFailure = renderError || renderProgressFailure(activeJob);

  useEffect(() => {
    if (form.file) {
      const url = URL.createObjectURL(form.file);
      setLocalVideoUrl(url);
      return () => URL.revokeObjectURL(url);
    }
    setLocalVideoUrl(null);
  }, [form.file]);
  const pollingRef = useRef(null);
  const targetMenuRef = useRef(null);
  const projectNameRef = useRef("");
  const editAudioInputRef = useRef(null);
  const editConcatInputRef = useRef(null);

  const apiBaseUrl = backend.apiBaseUrl;

  function applyBackendInfo(info) {
    setBackend({
      apiBaseUrl: info?.apiBaseUrl || window.location.origin,
      status: info?.status || (window.yaversub ? "starting" : "browser"),
      jobsDir: info?.jobsDir || "",
      jobsDirSource: info?.jobsDirSource || "",
      migratedJobs: info?.migratedJobs || 0,
      ready: true
    });
  }

  const request = useCallback(
    async (path, options = {}) => {
      if (!apiBaseUrl) {
        throw new Error("Backend bilgisi bekleniyor.");
      }
      const response = await fetch(`${apiBaseUrl}${path}`, options);
      if (!response.ok) {
        throw new Error(await readError(response));
      }
      return response.json();
    },
    [apiBaseUrl]
  );

  const uploadJob = useCallback(
    (body, path = "/jobs") =>
      new Promise((resolve, reject) => {
        if (!apiBaseUrl) {
          reject(new Error("Backend bilgisi bekleniyor."));
          return;
        }
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${apiBaseUrl}${path}`);
        xhr.responseType = "json";
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable) {
            setUploadProgress(Math.max(0, Math.min(100, Math.round((event.loaded / event.total) * 100))));
          }
        };
        xhr.onload = () => {
          const payload = xhr.response;
          if (xhr.status >= 200 && xhr.status < 300) {
            setUploadProgress(100);
            resolve(payload);
            return;
          }
          reject(new Error(payload?.detail || xhr.statusText || "Upload failed"));
        };
        xhr.onerror = () => reject(new Error("Upload failed"));
        xhr.onabort = () => reject(new Error("Upload cancelled"));
        xhr.send(body);
      }),
    [apiBaseUrl]
  );

  const refreshHealth = useCallback(async ({ clearNotice = false } = {}) => {
    try {
      setHealth(await request("/health"));
      if (clearNotice) {
        setNotice("");
        setUploadNotice("");
      }
    } catch (error) {
      setHealth({ status: "down", ffmpeg_ready: false, dependencies: { ffmpeg: false, ffprobe: false } });
      setNotice(error.message);
    }
  }, [request]);

  const refreshJobs = useCallback(async ({ clearNotice = false } = {}) => {
    try {
      setJobs(await request("/jobs"));
      if (clearNotice) {
        setNotice("");
        setUploadNotice("");
      }
    } catch (error) {
      setNotice(error.message);
    }
  }, [request]);

  const refreshTranslationModels = useCallback(async () => {
    try {
      const catalog = await request("/translation-models");
      setTranslationModels(catalog);
      setForm((current) => ({
        ...current,
        translationModel: catalog.models.includes(current.translationModel)
          ? current.translationModel
          : catalog.default_model
      }));
    } catch {
      setTranslationModels(fallbackTranslationModels);
    }
  }, [request]);

  const loadJob = useCallback(
    async (jobId) => {
      if (!jobId) {
        return null;
      }
      const job = await request(`/jobs/${jobId}`);
      setActiveJob(job);
      return job;
    },
    [request]
  );

  useEffect(() => {
    function handleHashChange() {
      setRoute(parseHashRoute());
    }
    window.addEventListener("hashchange", handleHashChange);
    handleHashChange();
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  useEffect(() => {
    let mounted = true;
    async function boot() {
      let info;
      let keyStatus = null;
      try {
        info = window.yaversub
          ? await window.yaversub.getBackendInfo()
          : { apiBaseUrl: window.location.origin, status: "browser" };
      } catch (error) {
        info = { apiBaseUrl: window.location.origin, status: "browser", error: error.message };
      }
      if (window.yaversub?.getGroqKeyStatus) {
        try {
          keyStatus = await window.yaversub.getGroqKeyStatus();
        } catch {
          keyStatus = {
            stored: false,
            storageAvailable: false,
            storageBackend: null,
            storageError: "secure_storage_unavailable"
          };
        }
      }
      if (mounted) {
        applyBackendInfo(info);
        setGroqKeyStatus(keyStatus);
        if (info?.migratedJobs > 0) {
          setNotice(`${info.migratedJobs} eski proje yeni cikti klasorune tasindi.`);
        }
      }
    }
    boot();
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    if (!backend.ready || !apiBaseUrl) {
      return;
    }
    refreshHealth();
    refreshJobs();
    refreshTranslationModels();
  }, [backend.ready, apiBaseUrl, refreshHealth, refreshJobs, refreshTranslationModels]);

  useEffect(() => {
    if (!backend.ready || !apiBaseUrl) {
      return;
    }
    if (route.view === "job" && route.jobId) {
      setEditWorkspace(null);
      setEditTransformMode(null);
      setImportedEditClips([]);
      loadJob(route.jobId).catch((error) => setNotice(error.message));
    }
    if (route.view === "edit" && route.jobId && route.lang) {
      setEditWorkspace({ lang: route.lang });
      setEditTrim({ trimStart: 0, trimEnd: null, duration: 0, speed: 1 });
      setEditTransformMode(null);
      setImportedEditClips([]);
      loadJob(route.jobId).catch((error) => setNotice(error.message));
    }
  }, [route, backend.ready, apiBaseUrl, loadJob]);

  useEffect(() => {
    if (!activeJob?.job_id) {
      return;
    }
    clearInterval(pollingRef.current);
    pollingRef.current = setInterval(async () => {
      try {
        const job = await loadJob(activeJob.job_id);
        if (!shouldContinuePolling(job)) {
          clearInterval(pollingRef.current);
          refreshJobs();
        }
      } catch (error) {
        setNotice(error.message);
      }
    }, 2500);
    return () => clearInterval(pollingRef.current);
  }, [activeJob?.job_id, activeJob?.extra?.progress?.stages?.edit?.state, loadJob, refreshJobs]);

  useEffect(() => {
    const lang = route.view === "edit" ? route.lang : editWorkspace?.lang;
    const imports = lang ? activeJob?.extra?.edit_imports?.[lang] || [] : [];
    if (!imports.length) {
      return;
    }
    setImportedEditClips((current) => {
      const byImportId = new Map(current.filter((clip) => clip.importId).map((clip) => [clip.importId, clip]));
      const pending = current.filter((clip) => !clip.importId);
      const serverClips = imports.map((item) => byImportId.get(item.id) || {
        id: `import-${item.id}`,
        importId: item.id,
        name: item.name,
        size: item.size || 0
      });
      return [...serverClips, ...pending];
    });
  }, [activeJob?.job_id, activeJob?.updated_at, activeJob?.extra?.edit_imports, route.view, route.lang, editWorkspace?.lang]);

  useEffect(() => {
    if (!targetMenuOpen) {
      return undefined;
    }
    function closeOnOutsideClick(event) {
      if (targetMenuRef.current && !targetMenuRef.current.contains(event.target)) {
        setTargetMenuOpen(false);
      }
    }
    function closeOnEscape(event) {
      if (event.key === "Escape") {
        setTargetMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [targetMenuOpen]);

  const outputLanguages = useMemo(() => {
    if (!activeJob) {
      return [];
    }
    const files = activeJob.files || {};
    return Array.from(new Set([
      ...(files.source_subtitle || files.edited_source_subtitle ? ["source"] : []),
      ...Object.keys(files.subtitles || {}),
      ...Object.keys(files.edited_subtitles || {})
    ]));
  }, [activeJob]);

  async function submitJob(event) {
    event.preventDefault();
    setNotice("");
    setUploadNotice("");
    setUploadProgress(0);
    if (!form.file) {
      setUploadNotice("Video dosyasi secilmedi.");
      return;
    }
    const extension = `.${form.file.name.split(".").pop() || ""}`.toLowerCase();
    if (!supportedVideoExtensions.has(extension)) {
      setUploadNotice(`Unsupported video extension: ${extension}`);
      return;
    }
    if (!form.sourceLang) {
      setUploadNotice("Kaynak dil secilmedi.");
      return;
    }
    setBusy(true);
    try {
      const body = new FormData();
      body.append("file", form.file);
      body.append("project_name", projectNameRef.current);
      body.append("source_lang", form.sourceLang);
      body.append("target_languages", form.targets.join(","));
      body.append("translation_enabled", form.translationEnabled ? "true" : "false");
      body.append("translation_model", form.translationModel);
      const job = await uploadJob(body);
      setActiveJob(job);
      setEditorSourceDoc(null);
      setEditorTargetDoc(null);
      setEditorTargetLang(null);
      setNotice("");
      setUploadNotice("");
      await refreshJobs();
      setJobHash(job.job_id);
    } catch (error) {
      setUploadNotice(error.message);
    } finally {
      setBusy(false);
      window.setTimeout(() => setUploadProgress(null), 1200);
    }
  }

  async function submitMontageJob(event) {
    event.preventDefault();
    setNotice("");
    setUploadNotice("");
    setUploadProgress(0);

    const validationError = validateMontageDraft(montageDraft);
    if (validationError) {
      setUploadNotice(validationError);
      return;
    }
    if (!form.sourceLang) {
      setUploadNotice("Kaynak dil secilmedi.");
      return;
    }

    setBusy(true);
    try {
      const body = new FormData();
      body.append("project_name", projectNameRef.current);
      body.append("source_lang", form.sourceLang);
      body.append("target_languages", form.targets.join(","));
      body.append(
        "translation_enabled",
        form.translationEnabled ? "true" : "false"
      );
      body.append("translation_model", form.translationModel);

      montageDraft.assets.forEach((asset) => {
        body.append("files", asset.file);
      });
      const timeline = buildMontageManifest(montageDraft);
      body.append("timeline", JSON.stringify(timeline));

      const job = await uploadJob(body, "/jobs/montage");
      setActiveJob(job);
      setEditorSourceDoc(null);
      setEditorTargetDoc(null);
      setEditorTargetLang(null);
      setNotice("");
      setUploadNotice("");
      setMontageDraft(createEmptyMontageDraft());
      await refreshJobs();
      setActiveTab("project");
      setJobHash(job.job_id);
    } catch (error) {
      setUploadNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function selectJob(jobId) {
    setNotice("");
    setUploadNotice("");
    setEditorSourceDoc(null);
    setEditorTargetDoc(null);
    setEditorTargetLang(null);
    try {
      setJobHash(jobId);
      await loadJob(jobId);
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function deleteJob(event, job) {
    event.stopPropagation();
    if (!job || activeDeleteStatuses.has(job.status)) {
      return;
    }
    const name = job.project_name || job.project_slug || job.job_id;
    const confirmed = window.confirm(`"${name}" projesini silmek istiyor musunuz? Bu islem geri alinamaz.`);
    if (!confirmed) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    try {
      const response = await fetch(`${apiBaseUrl}/jobs/${job.job_id}`, { method: "DELETE" });
      if (!response.ok) {
        throw new Error(await readError(response));
      }
      if (activeJob?.job_id === job.job_id) {
        clearInterval(pollingRef.current);
        setActiveJob(null);
        setEditorSourceDoc(null);
        setEditorTargetDoc(null);
        setEditorTargetLang(null);
      }
      await refreshJobs();
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function resumeJob(jobId) {
    if (!jobId) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    setBusy(true);
    try {
      const selectedJob = activeJob?.job_id === jobId
        ? activeJob
        : jobs.find((item) => item.job_id === jobId);
      const path = needsMontageRetry(selectedJob)
        ? `/jobs/${jobId}${montageRetrySuffix}`
        : `/jobs/${jobId}/resume`;
      const job = await request(path, { method: "POST" });
      setActiveJob(job);
      setJobHash(jobId);
      await refreshJobs();
    } catch (error) {
      setNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function renderLanguage(lang) {
    if (!activeJob) {
      return;
    }
    const langLabel = lang === "source" ? "Source" : getLanguageLabel(lang);
    if (!window.confirm(`${langLabel} dilinde render alınacak. Onaylıyor musunuz?`)) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    setRenderError(null);
    setShowErrorBubble(false);
    setBusy(true);
    setActiveJob((current) => markLocalRenderProgress(current));
    const pollingId = window.setInterval(async () => {
      try {
        await loadJob(activeJob.job_id);
      } catch {
        // The render request error path below owns the user-visible message.
      }
    }, 1000);
    try {
      const job = await request(`/jobs/${activeJob.job_id}/render/${lang}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset: renderPreset, style: subtitleStyle })
      });
      setActiveJob(job);
      setNotice("");
      await refreshJobs();
    } catch (error) {
      setRenderError(error.message);
      setShowErrorBubble(true);
      setNotice("");
    } finally {
      window.clearInterval(pollingId);
      try {
        await loadJob(activeJob.job_id);
      } catch {
        // Keep the request error visible if the final metadata refresh fails.
      }
      setBusy(false);
    }
  }

  function uploadSubtitle(lang) {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".srt";
    input.onchange = async () => {
      const file = input.files?.[0];
      if (!file || !activeJob) {
        return;
      }
      setBusy(true);
      try {
        const body = new FormData();
        body.append("file", file);
        const job = await request(`/jobs/${activeJob.job_id}/subtitles/${lang}/upload`, { method: "POST", body });
        setActiveJob(job);
        setNotice("SRT yuklendi.");
      } catch (error) {
        setNotice(error.message);
      } finally {
        setBusy(false);
      }
    };
    input.click();
  }

  async function separateLanguage(lang) {
    if (!activeJob) {
      return;
    }
    const langLabel = lang === "source" ? "Source" : getLanguageLabel(lang);
    if (!window.confirm(`${langLabel} ön izlemedeki videodan ses ayrıştırılacak. Onaylıyor musunuz?`)) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    setBusy(true);
    try {
      const job = await request(`/jobs/${activeJob.job_id}/separate/${lang}`, {
        method: "POST"
      });
      setActiveJob(job);
      setNotice("");
      await refreshJobs();
      await loadJob(activeJob.job_id);
    } catch (error) {
      setNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  function openEditWorkspace(lang) {
    if (!activeJob?.job_id) {
      return;
    }
    setEditHash(activeJob.job_id, lang);
  }

  async function runEditRequest(path, options = {}) {
    if (!activeJob) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    setBusy(true);
    try {
      const job = await request(path, options);
      setActiveJob(job);
      await refreshJobs();
      await loadJob(activeJob.job_id);
    } catch (error) {
      setNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmEditCpuFallbackIfNeeded() {
    let currentHealth = health;
    if (!currentHealth?.edit_transform_encoders) {
      try {
        currentHealth = await request("/health");
        setHealth(currentHealth);
      } catch {
        currentHealth = null;
      }
    }
    if (hasEditGpuEncoder(currentHealth)) {
      return false;
    }
    return window.confirm("GPU bulunamadı, CPU ile devam etmek istiyor musunuz? Bu işlem daha uzun sürebilir.") ? true : null;
  }

  function chooseEditAudio() {
    setNotice("Ses dosyasi secin.");
    editAudioInputRef.current?.click();
  }

  async function replaceEditAudio(lang, selectedFile = null) {
    const file = selectedFile || editAudioInputRef.current?.files?.[0];
    if (!file) {
      setNotice("Ses dosyasi secin.");
      return;
    }
    const extension = `.${file.name.split(".").pop() || ""}`.toLowerCase();
    if (!supportedAudioExtensions.has(extension)) {
      setNotice("Desteklenmeyen ses formati.");
      return;
    }
    const body = new FormData();
    body.append("audio", file);
    await runEditRequest(`/jobs/${activeJob.job_id}/edit/${lang}/replace-audio`, { method: "POST", body });
    if (editAudioInputRef.current) {
      editAudioInputRef.current.value = "";
    }
  }

  function chooseConcatVideos() {
    setNotice("İçe aktarılacak video dosyasi secin.");
    editConcatInputRef.current?.click();
  }

  function importConcatEditVideos(selectedFiles = null) {
    const files = selectedFiles || Array.from(editConcatInputRef.current?.files || []);
    if (!files.length) {
      setNotice("İçe aktarılacak video dosyasi secin.");
      return;
    }
    const validClips = [];
    let rejected = false;
    for (const file of files) {
      const extension = `.${file.name.split(".").pop() || ""}`.toLowerCase();
      if (!supportedVideoExtensions.has(extension)) {
        setNotice("Desteklenmeyen video formati.");
        rejected = true;
        continue;
      }
      validClips.push({ id: `${Date.now()}-${Math.random().toString(16).slice(2)}`, file });
    }
    if (validClips.length) {
      setImportedEditClips((current) => [
        ...current,
        ...validClips.map((clip) => ({ ...clip, name: clip.file.name, size: clip.file.size }))
      ]);
      if (!rejected) {
        setNotice("");
      }
    }
    if (editConcatInputRef.current) {
      editConcatInputRef.current.value = "";
    }
  }

  function moveImportedClip(id, direction) {
    setImportedEditClips((current) => {
      const index = current.findIndex((clip) => clip.id === id);
      const nextIndex = index + direction;
      if (index < 0 || nextIndex < 0 || nextIndex >= current.length) return current;
      const clips = [...current];
      const [clip] = clips.splice(index, 1);
      clips.splice(nextIndex, 0, clip);
      return clips;
    });
  }

  function reorderImportedClip(draggedId, targetId) {
    setImportedEditClips((current) => {
      const fromIndex = current.findIndex((clip) => clip.id === draggedId);
      const toIndex = current.findIndex((clip) => clip.id === targetId);
      if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return current;
      const clips = [...current];
      const [clip] = clips.splice(fromIndex, 1);
      clips.splice(toIndex, 0, clip);
      return clips;
    });
  }

  async function concatEditVideos(lang) {
    const activeId = activeImportId(activeJob, lang);
    const files = importedEditClips.filter((clip) => clip.file && clip.importId !== activeId).map((clip) => clip.file);
    const persistedCount = importedEditClips.filter((clip) => clip.importId && clip.importId !== activeId).length;
    if (!files.length && !persistedCount) {
      setNotice("Uygulamak icin once video ice aktar.");
      return;
    }
    const body = new FormData();
    importedEditClips
      .filter((clip) => clip.importId)
      .forEach((clip) => body.append("import_ids", clip.importId));
    files.forEach((file) => body.append("files", file));
    await runEditRequest(`/jobs/${activeJob.job_id}/edit/${lang}/concat`, { method: "POST", body });
    setImportedEditClips([]);
    if (editConcatInputRef.current) {
      editConcatInputRef.current.value = "";
    }
  }

  async function selectImportedClip(lang, clip) {
    if (!clip || !activeJob?.job_id) return;
    const body = new FormData();
    if (clip.importId) {
      body.append("import_id", clip.importId);
    } else {
      body.append("file", clip.file);
    }
    const job = await request(`/jobs/${activeJob.job_id}/edit/${lang}/imports`, { method: "POST", body });
    setActiveJob(job);
    const source = job?.extra?.active_edit_source?.[lang];
    const imported = job?.extra?.edit_imports?.[lang]?.find((item) => item.id === source?.id);
    if (imported) {
      setImportedEditClips((current) => current.map((item) => item.id === clip.id ? {
        ...item,
        importId: imported.id,
        name: imported.name,
        size: imported.size || item.size
      } : item));
    }
    setEditTrim((current) => ({ ...current, trimStart: 0, trimEnd: null, duration: 0 }));
  }

  async function applyTrimEditVideo(lang) {
    const duration = Number(editTrim.duration || 0);
    const start = Number(editTrim.trimStart || 0);
    const resolvedEnd = editTrim.trimEnd === null ? duration : Number(editTrim.trimEnd);
    const end = duration > 0 ? resolvedEnd : null;
    if ((start !== null && (!Number.isFinite(start) || start < 0)) || (end !== null && (!Number.isFinite(end) || end < 0))) {
      setNotice("Kesme degerleri gecersiz.");
      return;
    }
    if (start !== null && end !== null && end <= start) {
      setNotice("Bitis saniyesi baslangictan buyuk olmali.");
      return;
    }
    const trimActive = start > 0.05 || (duration > 0 && end !== null && end < duration - 0.05);
    if (!trimActive) {
      setNotice("Tum video seciliyken kesme uygulanmaz.");
      return;
    }
    const confirmEnd = end === null ? duration : end;
    const confirmMessage = `Secili aralik ${formatSeconds(start)} - ${formatSeconds(confirmEnd)} kesilecek. Ön izlemedeki video guncellenecek. Onayliyor musunuz?`;
    if (!window.confirm(confirmMessage)) {
      return;
    }
    const allowCpuFallback = await confirmEditCpuFallbackIfNeeded();
    if (allowCpuFallback === null) {
      return;
    }
    await runEditRequest(`/jobs/${activeJob.job_id}/edit/${lang}/transform`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_seconds: start, end_seconds: end, speed: 1, allow_cpu_fallback: allowCpuFallback })
    });
  }

  async function applySpeedEditVideo(lang) {
    const speed = Number(editTrim.speed || 1);
    if (!Number.isFinite(speed) || speed < 0.25 || speed > 4) {
      setNotice("Hiz 0.25 ile 4.0 arasinda olmali.");
      return;
    }
    if (speed === 1) {
      setNotice("1x hiz zaten mevcut hizdir.");
      return;
    }
    const confirmMessage = `${speed}x hiz uygulanacak. Ön izlemedeki video guncellenecek. Onayliyor musunuz?`;
    if (!window.confirm(confirmMessage)) {
      return;
    }
    const allowCpuFallback = await confirmEditCpuFallbackIfNeeded();
    if (allowCpuFallback === null) {
      return;
    }
    await runEditRequest(`/jobs/${activeJob.job_id}/edit/${lang}/transform`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_seconds: null, end_seconds: null, speed, allow_cpu_fallback: allowCpuFallback })
    });
  }

  async function resetEditVideo(lang) {
    await runEditRequest(`/jobs/${activeJob.job_id}/edit/${lang}`, { method: "DELETE" });
    setImportedEditClips([]);
  }

  function updateEditDuration(duration) {
    if (!Number.isFinite(duration) || duration <= 0) {
      return;
    }
    setEditTrim((current) => ({
      ...current,
      duration,
      trimStart: 0,
      trimEnd: duration
    }));
  }

  function updateTrimStart(value) {
    const nextStart = Number(value);
    setEditTrim((current) => {
      const duration = current.duration || 0;
      const currentEnd = current.trimEnd === null ? duration : current.trimEnd;
      return {
        ...current,
        trimStart: Math.max(0, Math.min(nextStart, Math.max(0, currentEnd - 0.1)))
      };
    });
  }

  function updateTrimEnd(value) {
    const nextEnd = Number(value);
    setEditTrim((current) => ({
      ...current,
      trimEnd: Math.min(Math.max(nextEnd, current.trimStart + 0.1), current.duration || nextEnd)
    }));
  }

  async function openJobsDir() {
    if (!window.yaversub?.openJobsDir) {
      return;
    }
    const result = await window.yaversub.openJobsDir();
    if (typeof result === "string") {
      setNotice(result);
    }
  }

  async function selectJobsDir() {
    if (!window.yaversub?.selectJobsDir) {
      return;
    }
    if (activeJob?.status === "rendering") {
      setNotice("Render devam ederken cikti klasoru degistirilemez.");
      return;
    }
    setNotice("");
    setUploadNotice("");
    setBusy(true);
    try {
      const info = await window.yaversub.selectJobsDir();
      if (info?.cancelled) {
        if (info.error) {
          setNotice(info.error);
        }
        return;
      }
      applyBackendInfo(info);
      setActiveJob(null);
      setEditorSourceDoc(null);
      setEditorTargetDoc(null);
      setEditorTargetLang(null);
      setJobs([]);
    } catch (error) {
      setNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  function openGroqKeyDialog() {
    setGroqApiKey("");
    setGroqKeyError("");
    setGroqKeyDialogMode("change");
  }

  function closeGroqKeyDialog() {
    if (health?.groq_configured === false) {
      return;
    }
    setGroqApiKey("");
    setGroqKeyError("");
    setGroqKeyDialogMode(null);
  }

  async function saveGroqApiKey(event) {
    event.preventDefault();
    if (!groqApiKey.trim()) {
      setGroqKeyError("Groq API anahtarını girin.");
      return;
    }
    if (!window.yaversub?.saveGroqApiKey) {
      setGroqKeyError("Bu ayar yalnızca masaüstü uygulamasında kullanılabilir.");
      return;
    }

    setGroqKeyBusy(true);
    setGroqKeyError("");
    try {
      const result = await window.yaversub.saveGroqApiKey(groqApiKey);
      setGroqApiKey("");
      setGroqKeyStatus(result?.groq || null);
      setGroqKeyDialogMode(null);
      setHealth(null);
      applyBackendInfo(result?.backend);
      setActiveJob(null);
      setJobs([]);
    } catch (error) {
      const secureStorageUnavailable = error.message?.includes("Secure storage");
      setGroqKeyError(
        secureStorageUnavailable
          ? "Güvenli anahtar saklama kullanılamıyor. GROQ_API_KEY ortam değişkenini veya .env dosyasını kullanın."
          : "Groq API anahtarı kaydedilemedi. Tekrar deneyin."
      );
    } finally {
      setGroqKeyBusy(false);
    }
  }

  async function removeGroqApiKey() {
    if (!window.yaversub?.removeGroqApiKey || !groqKeyStatus?.stored) {
      return;
    }
    if (!window.confirm("Uygulamada güvenli olarak saklanan Groq API anahtarı kaldırılsın mı?")) {
      return;
    }

    setGroqKeyBusy(true);
    setGroqKeyError("");
    try {
      const result = await window.yaversub.removeGroqApiKey();
      setGroqApiKey("");
      setGroqKeyStatus(result?.groq || null);
      setGroqKeyDialogMode(null);
      setHealth(null);
      applyBackendInfo(result?.backend);
      setActiveJob(null);
      setJobs([]);
    } catch {
      setNotice("Groq API anahtarı kaldırılamadı. Tekrar deneyin.");
    } finally {
      setGroqKeyBusy(false);
    }
  }

  async function loadEditorPane(lang, setter) {
    if (!activeJob) {
      return;
    }
    setNotice("");
    setUploadNotice("");
    try {
      const doc = await request(`/jobs/${activeJob.job_id}/subtitles/${lang}/edit`);
      setter(doc);
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function loadEditor(targetLang) {
    if (!activeJob) {
      return;
    }
    setEditorTargetLang(targetLang);
    await loadEditorPane("source", setEditorSourceDoc);
    if (targetLang && targetLang !== "source") {
      await loadEditorPane(targetLang, setEditorTargetDoc);
    } else {
      setEditorTargetDoc(null);
    }
  }

  async function saveEditor() {
    if (!activeJob) {
      return;
    }
    setSavingEditor(true);
    setNotice("");
    setUploadNotice("");
    try {
      const saves = [];
      if (editorSourceDoc) {
        saves.push(
          request(`/jobs/${activeJob.job_id}/subtitles/source/edit`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ segments: editorSourceDoc.segments })
          }).then((saved) => setEditorSourceDoc(saved))
        );
      }
      if (editorTargetDoc && editorTargetLang && editorTargetLang !== "source") {
        saves.push(
          request(`/jobs/${activeJob.job_id}/subtitles/${editorTargetLang}/edit`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ segments: editorTargetDoc.segments })
          }).then((saved) => setEditorTargetDoc(saved))
        );
      }
      await Promise.all(saves);
      await loadJob(activeJob.job_id);
      setNotice("");
      await refreshJobs();
    } catch (error) {
      setNotice(error.message);
    } finally {
      setSavingEditor(false);
    }
  }

  function updateEditorSegment(which, index, field, value) {
    const setter = which === "source" ? setEditorSourceDoc : setEditorTargetDoc;
    setter((current) => {
      if (!current) {
        return current;
      }
      const segments = current.segments.map((segment, itemIndex) =>
        itemIndex === index ? { ...segment, [field]: value } : segment
      );
      return { ...current, segments };
    });
  }

  const backendOk = backend.status === "running" || backend.status === "browser" || health?.status === "ok";
  const backendReady = backend.ready && backendOk;
  const groqConfigured = health?.groq_configured === true;
  const groqSetupRequired = Boolean(window.yaversub && health?.groq_configured === false);
  const groqKeyDialogOpen = Boolean(window.yaversub && (groqSetupRequired || groqKeyDialogMode));
  const groqKeyChangeDisabled = groqKeyBusy || activeDeleteStatuses.has(activeJob?.status);
  const groqConfigurationLabel = groqConfigured
    ? (groqKeyStatus?.stored ? "Güvenli olarak saklanıyor" : ".env / ortam değişkeni ile tanımlı")
    : "Transkripsiyon için gerekli";
  const activeFiles = activeJob?.files || {};
  const hasSubtitles = Boolean(
    activeFiles.source_subtitle ||
    activeFiles.edited_source_subtitle ||
    Object.keys(activeFiles.subtitles || {}).length ||
    Object.keys(activeFiles.edited_subtitles || {}).length
  );
  const editEntryLanguages = Array.from(new Set([
    ...Object.keys(activeFiles.renders || {}),
    ...Object.keys(activeFiles.edited_videos || {})
  ])).sort();
  const targetLanguages = (activeJob?.target_languages || []).filter((l) => l !== "source");
  const subtitleActionLanguages = ["source", ...targetLanguages];
  const targetSummary = form.targets.length ? form.targets.map(getLanguageLabel).join(", ") : "Hedef dil sec";
  const montageValidation = validateMontageDraft(montageDraft);
  const activeProjectName = activeJob?.project_name || activeJob?.project_slug || activeJob?.job_id || "";

  function toggleTargetLanguage(code) {
    setForm((current) => {
      const selected = current.targets.includes(code);
      return {
        ...current,
        targets: selected ? current.targets.filter((target) => target !== code) : [...current.targets, code]
      };
    });
    setTargetMenuOpen(false);
  }

  function renderProjectSettings() {
    return (
      <>
        <label>
          Proje adi
          <input
            defaultValue={projectNameRef.current}
            disabled={busy}
            onChange={(event) => {
              projectNameRef.current = event.target.value;
            }}
            placeholder="Video adindan turetilir"
          />
        </label>

        <label>
          Kaynak dil
          <select
            value={form.sourceLang}
            disabled={busy}
            onChange={(event) => setForm({
              ...form,
              sourceLang: event.target.value
            })}
          >
            {languages.map((language) => (
              <option key={language.code} value={language.code}>
                {language.label}
              </option>
            ))}
          </select>
        </label>

        <label>
          Hedef diller
          <div className="targetDropdown" ref={targetMenuRef}>
            <button
              type="button"
              className="targetDropdownButton"
              aria-haspopup="listbox"
              aria-expanded={targetMenuOpen}
              disabled={busy}
              onClick={() => setTargetMenuOpen((open) => !open)}
            >
              <span>{targetSummary}</span>
              <ChevronDown size={16} />
            </button>
            {targetMenuOpen ? (
              <div
                className="targetDropdownMenu"
                role="listbox"
                aria-multiselectable="true"
              >
                {languages.map((language) => {
                  const selected = form.targets.includes(language.code);
                  return (
                    <button
                      key={language.code}
                      type="button"
                      className={`targetOption ${selected ? "selected" : ""}`}
                      role="option"
                      aria-selected={selected}
                      disabled={busy}
                      onClick={() => toggleTargetLanguage(language.code)}
                    >
                      <span>{language.label}</span>
                      {selected ? <CheckCircle2 size={15} /> : null}
                    </button>
                  );
                })}
              </div>
            ) : null}
          </div>
        </label>

        <label>
          <span className="checkboxLine">
            <input
              type="checkbox"
              checked={form.translationEnabled}
              disabled={busy}
              onChange={(event) => setForm({
                ...form,
                translationEnabled: event.target.checked
              })}
            />
            Ceviri yap
          </span>
        </label>

        <label>
          Ceviri modeli
          <select
            value={form.translationModel}
            disabled={busy || !form.translationEnabled}
            onChange={(event) => setForm({
              ...form,
              translationModel: event.target.value
            })}
          >
            {translationModels.models.map((model) => (
              <option key={model} value={model}>
                {model}
              </option>
            ))}
          </select>
        </label>
      </>
    );
  }

  const thumbnailUrl = activeJob?.files?.video && apiBaseUrl
    ? `${apiBaseUrl}/jobs/${activeJob.job_id}/thumbnail`
    : null;

  const videoUrl = activeJob?.files?.video && apiBaseUrl
    ? `${apiBaseUrl}/jobs/${activeJob.job_id}/video`
    : localVideoUrl;

  const editLang = route.view === "edit" ? route.lang : editWorkspace?.lang;
  const editHasVideo = Boolean(
    editLang &&
    (activeJob?.files?.renders?.[editLang] || activeJob?.files?.edited_videos?.[editLang])
  );

  function goBackToJob() {
    if (activeJob?.job_id || route.jobId) {
      setJobHash(activeJob?.job_id || route.jobId);
      return;
    }
    window.location.hash = "";
  }

  function renderEditView() {
    const lang = editLang;
    return (
      <div className="appShell editRouteShell">
        <main className="workspace editRouteWorkspace">
          <section className="jobHero">
            <div className="jobHeroContent">
              <div className="jobHeroLeft">
                <p className="eyebrow">Video edit</p>
                <h2>{activeJob?.project_name || activeJob?.project_slug || route.jobId || "Proje yukleniyor"}</h2>
              </div>
              <div className="jobHeroRight">
                <button className="primarySmall secondary" onClick={goBackToJob}>
                  <XCircle size={14} />
                  <span>Geri</span>
                </button>
              </div>
            </div>
          </section>

          {notice ? <div className="workspaceNotice">{notice}</div> : null}

          {!activeJob ? (
            <div className="panel panelEditVideo wide">
              <div className="emptyState">Job metadata yukleniyor.</div>
            </div>
          ) : !editHasVideo ? (
            <div className="panel panelEditVideo wide">
              <div className="emptyState">Bu dil icin duzenlenebilir video bulunamadi.</div>
              <button className="primarySmall secondary" onClick={goBackToJob}>
                <XCircle size={14} />
                <span>Geri</span>
              </button>
            </div>
          ) : (
            <div className="panel panelEditVideo wide">
              <div className="editorHeader">
                <div className="editorHeaderLeft">
                  <Scissors size={15} />
                  <span>Video Edit - {lang === "source" ? "Source" : getLanguageLabel(lang)}</span>
                </div>
                <div className="editVideoActions">
                  <a
                    className="primarySmall linkButton"
                    href={buildDownloadUrl(
                      apiBaseUrl,
                      activeJob.job_id,
                      activeJob.files?.edited_videos?.[lang] ? "edited_video" : "render",
                      lang,
                      activeJob.files?.edited_videos?.[lang] ? editVideoVersion(activeJob, lang) : renderDownloadVersion(activeJob, lang)
                    )}
                  >
                    <Download size={14} />
                    <span>Indir</span>
                  </a>
                  <button className="primarySmall secondary" disabled={busy} onClick={() => resetEditVideo(lang)}>
                    <RotateCcw size={14} />
                    <span>Reset</span>
                  </button>
                  <button className="primarySmall secondary" disabled={busy} onClick={goBackToJob}>
                    <XCircle size={14} />
                    <span>Geri</span>
                  </button>
                </div>
              </div>
              <div className="editPreviewLayout">
                <video
                  key={`${lang}:${editVideoVersion(activeJob, lang)}`}
                  className="editPreviewVideo"
                  src={buildEditPreviewUrl(apiBaseUrl, activeJob.job_id, lang, editVideoVersion(activeJob, lang))}
                  controls
                  onLoadedMetadata={(event) => updateEditDuration(event.currentTarget.duration)}
                />
              </div>
              <div className="editVideoToolbar">
                <input
                  ref={editAudioInputRef}
                  className="visuallyHidden"
                  type="file"
                  accept=".mp3,.wav,.m4a,.aac,.flac,.ogg,.opus,.wma"
                  onChange={(event) => replaceEditAudio(lang, event.target.files?.[0])}
                />
                <input
                  ref={editConcatInputRef}
                  className="visuallyHidden"
                  type="file"
                  multiple
                  accept=".mp4,.mov,.webm,.mkv"
                  onChange={(event) => importConcatEditVideos(Array.from(event.target.files || []))}
                />
                <button className="actionButton" disabled={busy} onClick={chooseEditAudio}>
                  <AudioWaveform size={16} />
                  <span>Farkli ses</span>
                </button>
                <button className="actionButton" disabled={busy} onClick={chooseConcatVideos}>
                  <UploadCloud size={16} />
                  <span>İçe aktar</span>
                </button>
                <button
                  className={`actionButton ${editTransformMode === "trim" ? "active" : ""}`}
                  disabled={busy}
                  onClick={() => setEditTransformMode((current) => (current === "trim" ? null : "trim"))}
                  aria-expanded={editTransformMode === "trim"}
                >
                  <Scissors size={16} />
                  <span>Kes</span>
                </button>
                <button
                  className={`actionButton ${editTransformMode === "speed" ? "active" : ""}`}
                  disabled={busy}
                  onClick={() => setEditTransformMode((current) => (current === "speed" ? null : "speed"))}
                  aria-expanded={editTransformMode === "speed"}
                >
                  <Zap size={16} />
                  <span>Hız</span>
                </button>
                <button className="actionButton" disabled={busy} onClick={() => separateLanguage(lang)}>
                  <Scissors size={16} />
                  <span>Ön izlemeden sesi ayır</span>
                </button>
              </div>
              <div className="importedClipsPanel">
                <div className="importedClipsHeader">
                  <span>İçe aktarılan klipler</span>
                  <button className="actionButton" disabled={busy} onClick={() => concatEditVideos(lang)}>
                    <CheckCircle2 size={16} />
                    <span>Uygula</span>
                  </button>
                </div>
                {importedEditClips.length ? (
                  <div className="importedClipsList">
                    {importedEditClips.map((clip, index) => (
                      <div
                        className={`importedClip ${clip.importId && clip.importId === activeImportId(activeJob, lang) ? "active" : ""}`}
                        key={clip.id}
                        draggable
                        onClick={() => selectImportedClip(lang, clip)}
                        onDragStart={(event) => {
                          event.dataTransfer.setData("text/plain", clip.id);
                          event.dataTransfer.effectAllowed = "move";
                        }}
                        onDragOver={(event) => event.preventDefault()}
                        onDrop={(event) => {
                          event.preventDefault();
                          reorderImportedClip(event.dataTransfer.getData("text/plain"), clip.id);
                        }}
                      >
                        <div className="importedClipInfo">
                          <strong>{clip.name || clip.file?.name}</strong>
                          <span>{formatFileSize(clip.size || clip.file?.size)} · {index + 1}. klip{clip.importId ? "" : " · yuklenmedi"}</span>
                        </div>
                        <div className="importedClipActions">
                          <button
                            className="iconButton"
                            type="button"
                            disabled={busy || index === 0}
                            onClick={(event) => {
                              event.stopPropagation();
                              moveImportedClip(clip.id, -1);
                            }}
                            aria-label="Yukari tasi"
                          >
                            <ChevronUp size={15} />
                          </button>
                          <button
                            className="iconButton"
                            type="button"
                            disabled={busy || index === importedEditClips.length - 1}
                            onClick={(event) => {
                              event.stopPropagation();
                              moveImportedClip(clip.id, 1);
                            }}
                            aria-label="Asagi tasi"
                          >
                            <ChevronDown size={15} />
                          </button>
                          <button
                            className="iconButton danger"
                            type="button"
                            disabled={busy}
                            onClick={(event) => {
                              event.stopPropagation();
                              setImportedEditClips((current) => current.filter((item) => item.id !== clip.id));
                            }}
                            aria-label="Kaldir"
                          >
                            <Trash2 size={15} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="emptyState compact">İçe aktarilan klip yok.</div>
                )}
              </div>
              {editTransformMode === "trim" ? (
                <div className="editTransformPanel">
                  <div className="editTimeline">
                    <div className="editTimelineLabels">
                      <span>{formatSeconds(editTrim.trimStart)}</span>
                      <strong>{formatSeconds(Math.max(0, (editTrim.trimEnd ?? editTrim.duration) - editTrim.trimStart))}</strong>
                      <span>{formatSeconds(editTrim.trimEnd ?? editTrim.duration)}</span>
                    </div>
                    <div className="dualRange" style={trimRangeStyle(editTrim)}>
                      <input
                        type="range"
                        min="0"
                        max={Math.max(1, editTrim.duration || 1)}
                        step="0.1"
                        value={editTrim.trimStart}
                        onChange={(event) => updateTrimStart(event.target.value)}
                        aria-label="Kesme baslangici"
                      />
                      <input
                        type="range"
                        min="0"
                        max={Math.max(1, editTrim.duration || 1)}
                        step="0.1"
                        value={editTrim.trimEnd ?? editTrim.duration}
                        onChange={(event) => updateTrimEnd(event.target.value)}
                        aria-label="Kesme bitisi"
                      />
                    </div>
                  </div>
                  <button className="actionButton" disabled={busy} onClick={() => applyTrimEditVideo(lang)}>
                    <Scissors size={16} />
                    <span>Uygula</span>
                  </button>
                </div>
              ) : null}
              {editTransformMode === "speed" ? (
                <div className="editTransformPanel">
                <div className="speedPresetGroup" aria-label="Hiz">
                  {editSpeedPresets.map((speed) => (
                    <button
                      key={speed}
                      type="button"
                      className={`speedPreset ${editTrim.speed === speed ? "active" : ""}`}
                      disabled={busy}
                      onClick={() => setEditTrim((current) => ({ ...current, speed }))}
                    >
                      {speed}x
                    </button>
                  ))}
                </div>
                <button className="actionButton" disabled={busy} onClick={() => applySpeedEditVideo(lang)}>
                  <Zap size={16} />
                  <span>Uygula</span>
                </button>
                </div>
              ) : null}
            </div>
          )}
        </main>
      </div>
    );
  }

  const groqKeyDialog = groqKeyDialogOpen ? (
    <GroqKeyDialog
      required={groqSetupRequired}
      storageAvailable={groqKeyStatus?.storageAvailable === true}
      storageError={groqKeyStatus?.storageError || null}
      apiKey={groqApiKey}
      error={groqKeyError}
      busy={groqKeyBusy}
      onApiKeyChange={(value) => {
        setGroqApiKey(value);
        setGroqKeyError("");
      }}
      onCancel={closeGroqKeyDialog}
      onSubmit={saveGroqApiKey}
    />
  ) : null;

  if (route.view === "edit") {
    return (
      <>
        {renderEditView()}
        {groqKeyDialog}
      </>
    );
  }

  function getEditEntryStatus(lang) {
    if (isEditProgressRunning(activeJob)) return "Edit devam ediyor";
    if (activeJob?.files?.edited_videos?.[lang]) return "Düzenlenmiş video var";
    return "Render hazır";
  }

  function handleDownloadedProjectCreated(job) {
    setActiveJob(job);
    refreshJobs();
    setActiveTab("project");
    setJobHash(job.job_id);
  }

  return (
    <div
      className={[
        "appShell",
        activeTab === "downloader" ? "downloaderMode" : "",
        activeTab === "montage" ? "montageMode" : ""
      ].filter(Boolean).join(" ")}
    >
      <aside className="sidebar">
        <div className="brand">
          <div className="brandMark">YS</div>
          <div>
            <h1>YaverSub</h1>
            <p>Desktop kontrol paneli</p>
          </div>
        </div>

        <div className="modeSwitch" aria-label="Çalışma alanı">
          <button
            className={activeTab === "project" ? "active" : ""}
            type="button"
            onClick={() => setActiveTab("project")}
          >
            <span>Projeler</span>
          </button>
          <button
            className={activeTab === "montage" ? "active" : ""}
            type="button"
            onClick={() => setActiveTab("montage")}
          >
            <span>Montaj</span>
          </button>
          <button
            className={activeTab === "downloader" ? "active" : ""}
            type="button"
            onClick={() => setActiveTab("downloader")}
          >
            <span>Downloader</span>
          </button>
        </div>

        {activeTab === "project" ? (
          <>
        <form className="uploadPanel" onSubmit={submitJob}>
          {renderProjectSettings()}

          <label>
            Video
            <input
              type="file"
              accept=".mp4,.mov,.webm,.mkv"
              onChange={(event) => setForm({
                ...form,
                file: event.target.files?.[0] || null
              })}
            />
          </label>

          <button
            className="primaryButton"
            disabled={busy || !backendReady}
            type="submit"
          >
            <UploadCloud size={18} />
            <span>{busy ? "Calisiyor" : "Yukle"}</span>
          </button>
          {uploadNotice ? <div className="uploadNotice">{uploadNotice}</div> : null}
        </form>

        <div className="storagePanel">
          <span>Cikti klasoru</span>
          <strong title={backend.jobsDir || "Tarayici modunda mevcut origin kullanilir"}>
            {backend.jobsDir || "Tarayici modu"}
          </strong>
          {window.yaversub ? (
            <div className="storageActions">
              <button type="button" className="ghostButton" onClick={openJobsDir}>
                <FolderOpen size={16} />
                <span>Ac</span>
              </button>
              <button
                type="button"
                className="ghostButton"
                onClick={selectJobsDir}
                disabled={busy || backend.jobsDirSource === "env"}
                title={backend.jobsDirSource === "env" ? "JOBS_DIR aktifken uygulama icinden degistirilemez" : "Cikti klasoru degistir"}
              >
                <span>Degistir</span>
              </button>
            </div>
          ) : null}
        </div>

        {window.yaversub ? (
          <div className="storagePanel groqSettingsPanel">
            <div className="groqSettingsHeader">
              <span>Groq API</span>
              <span className={`groqStatusBadge ${groqConfigured ? "configured" : "missing"}`}>
                {groqConfigured ? "Tanımlı" : "Eksik"}
              </span>
            </div>
            <strong>{groqConfigured ? "Groq API anahtarı tanımlı" : "Groq API anahtarı eksik"}</strong>
            <small>{groqConfigurationLabel}</small>
            <div className="storageActions">
              <button
                type="button"
                className="ghostButton"
                onClick={openGroqKeyDialog}
                disabled={groqKeyChangeDisabled}
                title={groqKeyChangeDisabled ? "Devam eden iş tamamlandıktan sonra değiştirilebilir" : "Yeni Groq API anahtarı gir"}
              >
                <span>Değiştir</span>
              </button>
              <button
                type="button"
                className="ghostButton groqRemoveButton"
                onClick={removeGroqApiKey}
                disabled={groqKeyChangeDisabled || !groqKeyStatus?.stored}
                title={groqKeyStatus?.stored ? "Uygulamada saklanan anahtarı kaldır" : "Uygulamada saklanan anahtar yok"}
              >
                <span>Kaldır</span>
              </button>
            </div>
          </div>
        ) : null}

        <div className="projectsHeader">
          <span>Kayitli projeler</span>
          <button className="iconButton" title="Yenile" onClick={() => refreshJobs({ clearNotice: true })}>
            <RefreshCw size={16} />
          </button>
        </div>
        <div className="projectList">
          {(projectsExpanded ? jobs : jobs.slice(0, 3)).map((job) => {
            const deleteDisabled = activeDeleteStatuses.has(job.status);
            return (
              <div
                key={job.job_id}
                role="button"
                tabIndex={0}
                className={`projectItem ${activeJob?.job_id === job.job_id ? "selected" : ""}`}
                onClick={() => selectJob(job.job_id)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    selectJob(job.job_id);
                  }
                }}
              >
                <FolderOpen size={16} />
                <span>
                  <strong>{job.project_name || job.project_slug || job.job_id}</strong>
                  <small>{statusLabels[job.status] || job.status}</small>
                </span>
                <button
                  type="button"
                  className="projectDeleteButton"
                  disabled={deleteDisabled}
                  title={deleteDisabled ? "Devam eden proje silinemez" : "Sil"}
                  aria-label={`${job.project_name || job.project_slug || job.job_id} projesini sil`}
                  onClick={(event) => deleteJob(event, job)}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            );
          })}
          {jobs.length > 3 && (
            <button
              className="ghostButton"
              style={{ width: "100%", marginTop: "4px" }}
              onClick={() => setProjectsExpanded(!projectsExpanded)}
            >
              {projectsExpanded ? "Daha Az Göster" : "Tümünü Gör"}
            </button>
          )}
        </div>
          </>
        ) : activeTab === "montage" ? (
          <p className="modeHelp">
            Kaynak videoları, kesit seçimini ve timeline sırasını sağdaki geniş
            çalışma alanında yönetin.
          </p>
        ) : (
          <p className="modeHelp">
            Bağlantı önizleme, indirme geçmişi ve yt-dlp yönetimi sağdaki
            çalışma alanında.
          </p>
        )}
      </aside>

      {activeTab === "downloader" ? (
        <DownloaderWorkspace
          apiBaseUrl={apiBaseUrl}
          backendReady={backendReady}
          languages={languages}
          translationModels={translationModels}
          onProjectCreated={handleDownloadedProjectCreated}
        />
      ) : activeTab === "montage" ? (
        <MontageWorkspace
          draft={montageDraft}
          onDraftChange={(nextDraft) => {
            setMontageDraft(nextDraft);
            setUploadNotice("");
          }}
          disabled={busy}
          error={uploadNotice || montageValidation}
          settingsSlot={renderProjectSettings()}
          onSubmit={submitMontageJob}
          canSubmit={
            backendReady
            && Boolean(form.sourceLang)
            && !montageValidation
          }
          uploadProgress={uploadProgress}
        />
      ) : (
      <main className="workspace">
        <section className="jobHero">
          <div className="jobHeroContent">
            <div className="jobHeroLeft">
              <div className="jobHeroLabelLine">
                <p className="eyebrow">Aktif is</p>
                <button className="refreshSmall" onClick={() => { refreshHealth({ clearNotice: true }); refreshJobs({ clearNotice: true }); }}>
                  <RefreshCw size={12} />
                  <span>Yenile</span>
                </button>
              </div>
              <h2>{activeJob?.project_name || activeJob?.project_slug || activeJob?.job_id || "Secili proje yok"}</h2>
            </div>

            {(activeJob?.status === "failed" || renderFailure) && (
              <div className="jobHeroErrorContainer">
                <button className="jobHeroError" onClick={() => setShowErrorBubble(!showErrorBubble)}>
                  <AlertTriangle size={18} />
                  <span>Render Basarisiz</span>
                </button>
                {showErrorBubble && (
                  <div className="errorBubble">
                    <div className="errorBubbleHeader">
                      <strong>Render Hatasi</strong>
                      <button onClick={() => setShowErrorBubble(false)}>Kapat</button>
                    </div>
                    <p>{summarizeJobError(renderFailure || activeJob?.error)}</p>
                    <pre>{String(renderFailure || activeJob?.error || "")}</pre>
                  </div>
                )}
              </div>
            )}

            <div className="jobHeroRight">
              <StatusPill ok={backendOk} label="Backend" detail={backend.apiBaseUrl || "bekleniyor"} />
              <StatusPill ok={health?.status === "ok"} label="API" detail={health?.status || "bekleniyor"} />
              <StatusPill ok={health?.ffmpeg_ready} label="ffmpeg" detail={health?.ffmpeg_ready ? "hazir" : "kontrol"} />
              <ModelIndicator model={form.translationModel} enabled={form.translationEnabled} />
              <div className={`statusBadge status-${activeJob?.status || "idle"}`}>
                <Activity size={16} />
                <span>{statusLabels[activeJob?.status] || activeJob?.status || "Beklemede"}</span>
              </div>
              {canResumeJob(activeJob) ? (
                <button className="ghostButton" type="button" disabled={busy} onClick={() => resumeJob(activeJob.job_id)}>
                  <RotateCcw size={16} />
                  <span>Devam et</span>
                </button>
              ) : null}
            </div>
          </div>
        </section>

        <section className="grid">
          <div className="panel panelWorkflow">
            <div className="panelTitle">
              <Blocks size={18} />
              <h3>Is akisi</h3>
            </div>
            <Progress job={activeJob} uploadProgress={uploadProgress} />
          </div>

          <div className="panel panelOutputs">
            <div className="panelTitle">
              <Download size={18} />
              <h3>Ciktilar</h3>
            </div>
            <Outputs job={activeJob} apiBaseUrl={apiBaseUrl} />
          </div>

          <div className="panel panelActions">
            <div className="panelTitle">
              <Zap size={18} />
              <h3>Export / Render</h3>
            </div>
            <div className="actionsLayout">
              <label className="renderPreset">
                <select value={renderPreset} onChange={(event) => setRenderPreset(event.target.value)}>
                  {renderPresets.map((preset) => (
                    <option key={preset.value} value={preset.value}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
              <div className="renderRow">
                {subtitleActionLanguages.map((lang) => {
                  const hasSubtitle = outputLanguages.includes(lang);
                  const rendered = Boolean(activeJob?.files?.renders?.[lang]);
                  return (
                    <div className="renderActionItem" key={lang}>
                      <span className="renderLangLabel">{lang === "source" ? "Source" : getLanguageLabel(lang)}</span>
                      <div className="renderActionButtons">
                        {hasSubtitle ? (
                          <button
                            className="actionButton"
                            disabled={!hasSubtitles || busy}
                            onClick={() => renderLanguage(lang)}
                          >
                            <Play size={14} />
                            <span>{rendered ? "Yeniden" : "Render"}</span>
                          </button>
                        ) : null}
                        <button className="actionButton ghost" disabled={busy} onClick={() => uploadSubtitle(lang)}>
                          <UploadCloud size={14} />
                          <span>{hasSubtitle ? "Değiştir" : "Yükle"}</span>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
            {renderPreset === "source" ? (
              <span className="renderHint">GPU hatasinda CPU Quality secin.</span>
            ) : null}
            <div className="renderInfoLine">
              <span className="renderHint">{getRenderSettingsLabel(activeJob)}</span>
            </div>
          </div>

          <div className="panel panelPreview">
            <div className="panelTitle">
              <Eye size={18} />
              <h3>Studio Onizleme</h3>
            </div>
            <div className="studioLayout">
              <div className="studioPreviewArea">
                <SubtitlePreview
                  style={subtitleStyle}
                  sampleText={getPreviewText(editorTargetDoc || editorSourceDoc)}
                  thumbnailUrl={thumbnailUrl}
                  videoUrl={videoUrl}
                  segments={editorTargetDoc?.segments || editorSourceDoc?.segments || []}
                />
              </div>

              <div className="studioSettingsArea">
                <div className="renderControls">
                  <SubtitleStyleControls style={subtitleStyle} onChange={setSubtitleStyle} />
                </div>
                {editEntryLanguages.length ? (
                  <div className="panelVideoEditEntry">
                    <div className="panelTitle compactTitle">
                      <Scissors size={16} />
                      <h3>Video düzenleme</h3>
                    </div>
                    <div className="videoEditProject" title={activeProjectName}>{activeProjectName}</div>
                    <div className="videoEditEntries">
                      {editEntryLanguages.map((lang) => {
                        const hasEdited = Boolean(activeJob?.files?.edited_videos?.[lang]);
                        const downloadKind = hasEdited ? "edited_video" : "render";
                        const downloadVersion = hasEdited ? editVideoVersion(activeJob, lang) : renderDownloadVersion(activeJob, lang);
                        const langLabel = lang === "source" ? "Source" : getLanguageLabel(lang);
                        return (
                          <details className="videoEditEntry" key={lang}>
                            <summary className="videoEditEntrySummary">
                              <span className="videoEditEntryMain">
                                <strong title={langLabel}>{langLabel}</strong>
                                <span title={getEditEntryStatus(lang)}>{getEditEntryStatus(lang)}</span>
                              </span>
                              <button
                                className="actionButton"
                                disabled={busy}
                                onClick={(event) => {
                                  event.preventDefault();
                                  openEditWorkspace(lang);
                                }}
                              >
                                <Scissors size={15} />
                                <span>Videoyu düzenle</span>
                              </button>
                            </summary>
                            <div className="videoEditEntryBody">
                              <span className="videoEditEntryProject" title={activeProjectName}>{activeProjectName}</span>
                              <a
                                className="videoEditDownloadLink"
                                href={buildDownloadUrl(apiBaseUrl, activeJob.job_id, downloadKind, lang, downloadVersion)}
                              >
                                <Download size={14} />
                                <span>MP4 indir</span>
                              </a>
                            </div>
                          </details>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          </div>

          <div className="panel panelEditor wide">
            <div className="editorHeader">
              <div className="editorHeaderLeft">
                <FileText size={15} />
                <span>Subtitle Editor</span>
              </div>
              <div className="editorLangTabs">
                {targetLanguages.map((lang) => (
                  <button
                    key={lang}
                    className={`editorLangTab ${editorTargetLang === lang ? "active" : ""}`}
                    disabled={!hasSubtitles}
                    onClick={() => loadEditor(lang)}
                  >
                    {getLanguageLabel(lang)}
                  </button>
                ))}
                {!targetLanguages.length && hasSubtitles && (
                  <button
                    className={`editorLangTab ${editorTargetLang === null ? "active" : ""}`}
                    onClick={() => loadEditor(null)}
                  >
                    Source
                  </button>
                )}
              </div>
              <button
                className="primarySmall"
                disabled={(!editorSourceDoc && !editorTargetDoc) || savingEditor}
                onClick={saveEditor}
              >
                <Save size={14} />
                <span>{savingEditor ? "Kaydediliyor" : "Kaydet"}</span>
              </button>
            </div>
            <div className="dualEditorLayout">
              {editorTargetDoc && (
                <div className="editorPane">
                  <div className="editorPaneLabel">
                    {getLanguageLabel(editorTargetLang)}
                    {editorTargetDoc.is_edited && <span className="editedBadge">düzenlendi</span>}
                  </div>
                  <Editor doc={editorTargetDoc} which="target" onChange={updateEditorSegment} />
                </div>
              )}
              {editorSourceDoc && (
                <div className="editorPane">
                  <div className="editorPaneLabel">
                    Source
                    {editorSourceDoc.is_edited && <span className="editedBadge">düzenlendi</span>}
                  </div>
                  <Editor doc={editorSourceDoc} which="source" onChange={updateEditorSegment} />
                </div>
              )}
              {!editorSourceDoc && !editorTargetDoc && (
                <div className="emptyState editorEmptyHint">
                  {hasSubtitles ? "Dil seçin" : "Subtitle hazır olduğunda dil seçin"}
                </div>
              )}
            </div>
          </div>
        </section>
      </main>
      )}
      {groqKeyDialog}
    </div>
  );
}

function GroqKeyDialog({
  required,
  storageAvailable,
  storageError,
  apiKey,
  error,
  busy,
  onApiKeyChange,
  onCancel,
  onSubmit
}) {
  const groqDialogRef = useRef(null);
  const onCancelRef = useRef(onCancel);
  const storageMessage = storageError === "insecure_linux_backend"
    ? "Linux anahtar deposu şifreleme sunmadığı için anahtar uygulamada saklanamaz. GROQ_API_KEY ortam değişkenini veya .env dosyasını kullanıp uygulamayı yeniden başlatın."
    : "Bu sistemde güvenli anahtar saklama kullanılamıyor. GROQ_API_KEY ortam değişkenini veya .env dosyasını kullanıp uygulamayı yeniden başlatın.";

  useEffect(() => {
    onCancelRef.current = onCancel;
  }, [onCancel]);

  useEffect(() => {
    const dialog = groqDialogRef.current;
    if (!dialog) {
      return undefined;
    }
    const previouslyFocused = document.activeElement;
    const focusableSelector = "button:not(:disabled), input:not(:disabled)";
    const initialTarget = dialog.querySelector(focusableSelector) || dialog;
    initialTarget.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape" && !required) {
        event.preventDefault();
        onCancelRef.current();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }

      const focusable = Array.from(dialog.querySelectorAll(focusableSelector));
      if (!focusable.length) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      previouslyFocused?.focus?.();
    };
  }, [required, storageAvailable]);

  return (
    <div className="groqKeyDialogBackdrop">
      <section
        ref={groqDialogRef}
        className="groqKeyDialog"
        role="dialog"
        tabIndex="-1"
        aria-modal="true"
        aria-labelledby="groq-key-dialog-title"
        aria-describedby="groq-key-dialog-description"
      >
        <div className="groqKeyDialogIcon" aria-hidden="true">
          <KeyRound size={22} />
        </div>
        <div className="groqKeyDialogCopy">
          <h2 id="groq-key-dialog-title">
            {required ? "Groq API anahtarı gerekli" : "Groq API anahtarını değiştir"}
          </h2>
          <p id="groq-key-dialog-description">
            {required
              ? "Transkripsiyona başlayabilmek için anahtarınızı bir kez girin. Anahtar işletim sisteminin güvenli deposuyla şifrelenir."
              : "Yeni anahtarı girin. Kayıtlı anahtar güvenlik nedeniyle gösterilmez."}
          </p>
        </div>

        {storageAvailable ? (
          <form className="groqKeyForm" onSubmit={onSubmit}>
            <label htmlFor="groq-api-key">
              Groq API anahtarı
              <input
                id="groq-api-key"
                type="password"
                autoComplete="new-password"
                spellCheck="false"
                value={apiKey}
                onChange={(event) => onApiKeyChange(event.target.value)}
                placeholder="gsk_…"
                autoFocus
                disabled={busy}
              />
            </label>
            {error ? <div className="groqKeyError" role="alert">{error}</div> : null}
            <div className="groqKeyDialogActions">
              {!required ? (
                <button type="button" className="groqDialogCancel" onClick={onCancel} disabled={busy}>
                  Vazgeç
                </button>
              ) : null}
              <button type="submit" className="groqDialogSave" disabled={busy || !apiKey.trim()}>
                {busy ? "Kaydediliyor…" : "Güvenli kaydet"}
              </button>
            </div>
          </form>
        ) : (
          <div className="groqStorageFallback">
            <div className="groqStorageUnavailable" role="alert">
              <AlertTriangle size={18} aria-hidden="true" />
              <p>{storageMessage}</p>
            </div>
            {!required ? (
              <div className="groqKeyDialogActions">
                <button type="button" className="groqDialogCancel" onClick={onCancel}>
                  Kapat
                </button>
              </div>
            ) : null}
          </div>
        )}
      </section>
    </div>
  );
}

function StatusPill({ ok, label, detail }) {
  return (
    <div className={`statusPill ${ok ? "ok" : "bad"}`} title={`${label}: ${detail}`}>
      {ok ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
      <span>{label}</span>
    </div>
  );
}

function ModelIndicator({ model, enabled = true }) {
  if (!enabled) {
    return (
      <div className="modelIndicator" title="Ceviri kapali">
        <Cpu size={13} />
        <span>Ceviri kapali</span>
      </div>
    );
  }
  return (
    <div className="modelIndicator" title={`${model} modeli kullaniliyor`}>
      <Cpu size={13} />
      <span>{model}</span>
    </div>
  );
}

function JobError({ error }) {
  if (!error) {
    return null;
  }
  const summary = summarizeJobError(error);
  return (
    <div className="jobError" role="alert">
      <p>{summary}</p>
      <details>
        <summary>Teknik detay</summary>
        <pre>{String(error)}</pre>
      </details>
    </div>
  );
}

const progressStages = [
  ["upload", "Upload", UploadCloud],
  ["audio", "Audio", AudioWaveform],
  ["chunk", "Chunk", Blocks],
  ["transcription", "Transcript", FileText],
  ["translation", "Ceviri", Languages],
  ["subtitle", "SRT", FileType],
  ["render", "Render", Clapperboard],
  ["edit", "Edit", Scissors]
];

function markLocalRenderProgress(job) {
  if (!job) {
    return job;
  }
  const progress = buildProgressFromJob({ ...job, status: "rendering" });
  progress.stages.render = {
    ...progress.stages.render,
    percent: 0,
    state: "running",
    detail: "Render basladi"
  };
  progress.current_stage = "render";
  return {
    ...job,
    status: "rendering",
    extra: {
      ...(job.extra || {}),
      progress
    }
  };
}

function Progress({ job, uploadProgress }) {
  const progress = buildProgressFromJob(job, uploadProgress);
  const montage = !job?.files?.video ? job?.extra?.montage_progress : null;
  return (
    <div className="progressStack">
      {montage ? (
        <div className={`progressStage montage ${montage.state || "pending"} ${montage.state === "running" ? "active" : ""}`}>
          <div className="progressStageHeader">
            <strong><Clapperboard size={15} />Montaj</strong>
            <small>{montage.detail || `${clampPercent(montage.percent)}%`}</small>
          </div>
          <div className="progressBar" aria-label={`Montaj ${clampPercent(montage.percent)}%`}>
            <span style={{ width: `${clampPercent(montage.percent)}%` }} />
          </div>
        </div>
      ) : null}
      {progressStages.map(([stage, fallbackLabel, Icon]) => {
        const item = progress.stages[stage] || {};
        const percent = clampPercent(item.percent);
        const state = item.state || "pending";
        const isActive = progress.current_stage === stage && state === "running";
        return (
          <div className={`progressStage ${state} ${isActive ? "active" : ""}`} key={stage}>
            <div className="progressStageHeader">
              <strong><Icon size={15} />{item.label || fallbackLabel}</strong>
              <small>{item.detail || `${percent}%`}</small>
            </div>
            <div className="progressBar" aria-label={`${item.label || fallbackLabel} ${percent}%`}>
              <span style={{ width: `${percent}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function buildProgressFromJob(job, uploadProgress = null) {
  const metadataProgress = job?.extra?.progress;
  if (metadataProgress?.stages) {
    const progress = {
      current_stage: metadataProgress.current_stage,
      stages: { ...metadataProgress.stages }
    };
    if (uploadProgress !== null && progress.stages.upload?.state !== "completed") {
      progress.stages.upload = {
        ...progress.stages.upload,
        percent: uploadProgress,
        detail: `${uploadProgress}%`,
        state: uploadProgress >= 100 ? "completed" : "running"
      };
      progress.current_stage = "upload";
    }
    return progress;
  }
  const status = job?.status;
  const order = [
    "created",
    "audio_extracting",
    "audio_extracted",
    "chunking",
    "chunked",
    "transcribing",
    "transcribed",
    "translating",
    "translated",
    "subtitle_generating",
    "subtitle_generated",
    "rendering",
    "rendered"
  ];
  const stageStatus = {
    upload: "created",
    audio: "audio_extracted",
    chunk: "chunked",
    transcription: "transcribed",
    translation: "translated",
    subtitle: "subtitle_generated",
    render: "rendered",
    edit: "rendered"
  };
  const runningStatus = {
    audio_extracting: "audio",
    chunking: "chunk",
    transcribing: "transcription",
    translating: "translation",
    subtitle_generating: "subtitle",
    rendering: "render"
  };
  const currentIndex = order.indexOf(status);
  const stages = Object.fromEntries(
    progressStages.map(([stage, label]) => {
      const complete = currentIndex >= order.indexOf(stageStatus[stage]);
      const running = runningStatus[status] === stage;
      let percent = complete ? 100 : 0;
      let state = complete ? "completed" : "pending";
      if (running) {
        percent = 35;
        state = "running";
      }
      return [stage, { label, percent, detail: running ? "Calisiyor" : `${percent}%`, state }];
    })
  );
  if (uploadProgress !== null) {
    stages.upload = {
      ...stages.upload,
      percent: uploadProgress,
      detail: `${uploadProgress}%`,
      state: uploadProgress >= 100 ? "completed" : "running"
    };
  }
  if (status === "failed") {
    const failedStage = Object.entries(stages).find(([, item]) => item.state === "running")?.[0] || "upload";
    stages[failedStage] = { ...stages[failedStage], state: "failed", detail: "Hata" };
  }
  return { current_stage: runningStatus[status] || (uploadProgress !== null ? "upload" : null), stages };
}

function clampPercent(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return 0;
  }
  return Math.max(0, Math.min(100, Math.round(numeric)));
}

function Outputs({ job, apiBaseUrl }) {
  if (!job) {
    return <div className="emptyState">Proje secilmedi</div>;
  }
  const files = job.files || {};
  const links = [];
  if (files.source_transcript || files.edited_source_transcript) {
    links.push(["Source JSON", "source_json"]);
  }
  if (files.source_text) {
    links.push(["Source TXT", "source_txt"]);
  }
  if (files.source_subtitle || files.edited_source_subtitle) {
    links.push(["Source SRT", "source_srt"]);
  }
  for (const lang of Object.keys(files.translations || {})) {
    links.push([`${getLanguageLabel(lang)} JSON`, "translation", lang]);
  }
  for (const lang of Object.keys(files.subtitles || {})) {
    links.push([`${getLanguageLabel(lang)} SRT`, "subtitle", lang]);
  }
  for (const lang of Object.keys(files.edited_subtitles || {})) {
    if (!files.subtitles?.[lang]) {
      links.push([`${getLanguageLabel(lang)} SRT`, "subtitle", lang]);
    }
  }
  for (const lang of Object.keys(files.renders || {})) {
    links.push([`${getLanguageLabel(lang)} MP4`, "render", lang]);
  }
  for (const lang of Object.keys(files.edited_videos || {})) {
    links.push([`${getLanguageLabel(lang)} edited MP4`, "edited_video", lang]);
  }
  for (const lang of Object.keys(files.separated_videos || {})) {
    links.push([`${getLanguageLabel(lang)} sessiz video MP4`, "separated_video", lang]);
  }
  for (const lang of Object.keys(files.separated_audios || {})) {
    links.push([`${getLanguageLabel(lang)} ayri ses M4A`, "separated_audio", lang]);
  }

  return (
    <div className="outputList">
      {links.map(([label, kind, lang]) => (
        <a
          key={`${kind}-${lang || "source"}`}
          href={buildDownloadUrl(
            apiBaseUrl,
            job.job_id,
            kind,
            lang,
            ["render", "edited_video", "separated_video", "separated_audio"].includes(kind) ? renderDownloadVersion(job, lang) : undefined
          )}
        >
          <Download size={16} />
          <span>{label}</span>
        </a>
      ))}
      {!links.length ? <div className="emptyState">Cikti bekleniyor</div> : null}
    </div>
  );
}

function getRenderSettingsLabel(job) {
  const settings = job?.extra?.render_settings || {};
  const entries = Object.entries(settings);
  if (!entries.length) {
    return "Son render bilgisi yok";
  }
  return entries
    .map(([lang, value]) => {
      const preset = renderPresetLabels[value?.preset] || value?.preset || "-";
      const encoder = value?.encoder || "-";
      const style = subtitleStyleLabels[value?.style?.style_preset] || value?.style?.style_preset;
      return `${lang === "source" ? "Source" : getLanguageLabel(lang)}: ${preset}, ${encoder}${style ? `, ${style}` : ""}`;
    })
    .join(" | ");
}

function getPreviewText(editor) {
  const segmentText = editor?.segments?.find((segment) => segment.text?.trim())?.text?.trim();
  return segmentText || "Bu altyazi secilen stile gore gorunur";
}

function computeContainRect(frameRect, mediaSize) {
  if (!frameRect?.width || !frameRect?.height || !mediaSize?.width || !mediaSize?.height) {
    return frameRect || defaultPreviewFrameRect;
  }
  const frameAspect = frameRect.width / frameRect.height;
  const mediaAspect = mediaSize.width / mediaSize.height;
  if (mediaAspect > frameAspect) {
    const height = frameRect.width / mediaAspect;
    return {
      left: frameRect.left,
      top: frameRect.top + (frameRect.height - height) / 2,
      width: frameRect.width,
      height
    };
  }
  const width = frameRect.height * mediaAspect;
  return {
    left: frameRect.left + (frameRect.width - width) / 2,
    top: frameRect.top,
    width,
    height: frameRect.height
  };
}

function resolvePreviewPlayRes(mediaSize) {
  if (!mediaSize?.width || !mediaSize?.height || mediaSize.width <= 0 || mediaSize.height <= 0) {
    return { width: defaultPlayResX, height: defaultPlayResY };
  }
  const aspect = mediaSize.width / mediaSize.height;
  if (aspect >= 1) {
    return { width: defaultPlayResX, height: defaultPlayResY };
  }
  const playResX = Math.round(defaultPlayResY * aspect);
  return { width: playResX + (playResX % 2), height: defaultPlayResY };
}

function scalePreviewFontSize(fontSize, playResX) {
  if (playResX >= defaultPlayResX) {
    return fontSize;
  }
  const ratio = playResX / defaultPlayResX;
  const scaleFactor = 0.4 + 0.6 * ratio;
  return Math.max(18, Math.round(fontSize * scaleFactor));
}

function normalizePreviewText(text) {
  return String(text || "").replace(/\s+/g, " ").trim();
}

function fitSingleLinePreviewFontSize(baseFontSize, text, availableWidth) {
  const normalizedText = normalizePreviewText(text);
  if (!normalizedText || !availableWidth || availableWidth <= 0) {
    return baseFontSize;
  }
  const paddedWidth = Math.max(20, availableWidth - 20);
  const estimatedTextWidth = normalizedText.length * baseFontSize * 0.56;
  if (estimatedTextWidth <= paddedWidth) {
    return baseFontSize;
  }
  return Math.max(8, Math.floor(paddedWidth / (normalizedText.length * 0.56)));
}

function SubtitlePreview({ style, sampleText, thumbnailUrl, videoUrl, segments }) {
  const [previewExpanded, setPreviewExpanded] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [videoNaturalSize, setVideoNaturalSize] = useState(null);
  const [frameRect, setFrameRect] = useState(defaultPreviewFrameRect);
  const [largeFrameRect, setLargeFrameRect] = useState(defaultPreviewFrameRect);
  const videoRef = useRef(null);
  const containerRef = useRef(null);
  const largeContainerRef = useRef(null);

  const activeSegment = segments?.find(s => {
    const start = parseSrtTime(s.start);
    const end = parseSrtTime(s.end);
    return currentTime >= start && currentTime <= end;
  });

  const isVideoPlaying = Boolean(videoUrl);
  const sampleOrDefault = normalizePreviewText(activeSegment
    ? activeSegment.text
    : isVideoPlaying
      ? ""
      : (sampleText || "Bu altyazi secilen stile gore videoda boyle gorunur"));

  const bgStyle = thumbnailUrl && !videoUrl
    ? { backgroundImage: `url(${thumbnailUrl})`, backgroundSize: "cover", backgroundPosition: "center" }
    : {};

  const previewMediaSize = videoUrl ? videoNaturalSize : defaultPreviewVideoSize;
  const contentRect = videoUrl && videoNaturalSize
    ? computeContainRect(frameRect, videoNaturalSize)
    : frameRect;
  const previewPlayRes = resolvePreviewPlayRes(previewMediaSize);
  const effectiveFontSize = scalePreviewFontSize(style.font_size, previewPlayRes.width);

  function hexToRgba(hex, alpha) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function buildTextStyle(rect = contentRect, scale = 1) {
    const outlineColor = style.outline_color;
    const maxTextWidth = Math.max(40, rect.width * 0.88);
    const baseFontSize = (effectiveFontSize / defaultPlayResY) * rect.height * scale;
    const fontSize = fitSingleLinePreviewFontSize(baseFontSize, sampleOrDefault, maxTextWidth);
    const boxAlpha = (style.box_opacity ?? 70) / 100;
    return {
      left: `${rect.left + (rect.width * style.position_x) / 100}px`,
      top: `${rect.top + (rect.height * style.position_y) / 100}px`,
      maxWidth: `${maxTextWidth}px`,
      color: style.text_color,
      background: style.box_enabled ? hexToRgba(style.box_color, boxAlpha) : "transparent",
      fontSize: `${fontSize}px`,
      WebkitTextStroke: style.box_enabled ? "0" : `${Math.max(1, fontSize * 0.04)}px ${outlineColor}`,
      paintOrder: "stroke fill",
      textShadow: style.box_enabled ? "none" : `0 2px 8px rgba(0,0,0,0.55)`
    };
  }

  const largeGuideStyle = {
    left: `${largeFrameRect.left + (largeFrameRect.width * style.position_x) / 100}px`,
    top: `${largeFrameRect.top + (largeFrameRect.height * style.position_y) / 100}px`
  };

  function openPreview() {
    if (videoUrl) return; // Cannot expand live video preview right now
    setPreviewExpanded(true);
  }

  function closePreview() {
    setPreviewExpanded(false);
  }

  function handlePreviewKeyDown(event) {
    if (videoUrl) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openPreview();
    }
  }

  function handleOverlayClick(event) {
    if (event.target === event.currentTarget) {
      closePreview();
    }
  }

  useEffect(() => {
    if (!previewExpanded) {
      return undefined;
    }
    function onKeyDown(event) {
      if (event.key === "Escape") {
        closePreview();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [previewExpanded]);

  const handleTimeUpdate = (e) => setCurrentTime(e.target.currentTime);

  const handleLoadedMetadata = (event) => {
    const { videoWidth, videoHeight } = event.currentTarget;
    if (videoWidth > 0 && videoHeight > 0) {
      setVideoNaturalSize({ width: videoWidth, height: videoHeight });
    }
  };

  useEffect(() => {
    const node = containerRef.current;
    if (!node) {
      return undefined;
    }

    function updateFrameRect() {
      setFrameRect({ left: 0, top: 0, width: node.clientWidth || 100, height: node.clientHeight || 100 });
    }

    updateFrameRect();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", updateFrameRect);
      return () => window.removeEventListener("resize", updateFrameRect);
    }

    const observer = new ResizeObserver(updateFrameRect);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!previewExpanded) {
      return undefined;
    }
    const node = largeContainerRef.current;
    if (!node) {
      return undefined;
    }

    function updateFrameRect() {
      setLargeFrameRect({ left: 0, top: 0, width: node.clientWidth || 100, height: node.clientHeight || 100 });
    }

    updateFrameRect();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", updateFrameRect);
      return () => window.removeEventListener("resize", updateFrameRect);
    }

    const observer = new ResizeObserver(updateFrameRect);
    observer.observe(node);
    return () => observer.disconnect();
  }, [previewExpanded]);

  useEffect(() => {
    setCurrentTime(0);
    setVideoNaturalSize(null);
  }, [videoUrl]);

  function handleFullscreenToggle(event) {
    if (event) event.stopPropagation();
    if (!videoUrl) return;
    if (!document.fullscreenElement) {
      containerRef.current?.requestFullscreen?.();
    } else {
      document.exitFullscreen?.();
    }
  }

  function handleVideoClick(event) {
    if (event) event.stopPropagation();
    if (!videoUrl || !videoRef.current) return;
    if (videoRef.current.paused) {
      videoRef.current.play();
    } else {
      videoRef.current.pause();
    }
  }

  return (
    <>
      <div className="subtitlePreview" aria-label="Altyazi onizleme">
        <div
          ref={containerRef}
          className="subtitlePreviewFrame"
          role={videoUrl ? undefined : "button"}
          tabIndex={videoUrl ? undefined : 0}
          onClick={videoUrl ? undefined : openPreview}
          onKeyDown={videoUrl ? undefined : handlePreviewKeyDown}
          aria-label={videoUrl ? undefined : "Altyazi onizlemeyi buyut"}
          style={bgStyle}
        >
          {videoUrl ? (
            <>
              <video
                ref={videoRef}
                src={videoUrl}
                className="subtitlePreviewVideo"
                controls
                controlsList="nofullscreen"
                onLoadedMetadata={handleLoadedMetadata}
                onTimeUpdate={handleTimeUpdate}
              />
              <div
                className="videoInteractionOverlay"
                onClick={handleVideoClick}
                onDoubleClick={handleFullscreenToggle}
              />
            </>
          ) : (
            !thumbnailUrl && <div className="subtitlePreviewNoise" />
          )}
          <div className="subtitlePreviewText" style={buildTextStyle(contentRect, 1)}>
            {sampleOrDefault}
          </div>
          {videoUrl && (
            <button className="customFullscreenButton" onClick={handleFullscreenToggle} title="Tam Ekran" type="button">
              <Maximize size={16} />
            </button>
          )}
        </div>
      </div>
      {previewExpanded && !videoUrl ? (
        <div className="subtitlePreviewOverlay" role="dialog" aria-modal="true" onClick={handleOverlayClick}>
          <div className="subtitlePreviewModal">
            <button className="subtitlePreviewClose" type="button" onClick={closePreview} aria-label="Onizlemeyi kapat">
              Kapat
            </button>
            <div ref={largeContainerRef} className="subtitlePreviewFrame subtitlePreviewFrameLarge" style={bgStyle}>
              {!thumbnailUrl && <div className="subtitlePreviewNoise" />}
              <div className="subtitlePreviewGuide" style={largeGuideStyle} />
              <div className="subtitlePreviewText subtitlePreviewTextLarge" style={buildTextStyle(largeFrameRect, 1.15)}>
                {sampleOrDefault}
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

function SubtitleStyleControls({ style, onChange }) {


  const selectedPreset = subtitleStylePresets.find((preset) => preset.value === style.style_preset) || subtitleStylePresets[0];

  function updateField(field, value) {
    onChange((current) => ({ ...current, [field]: value }));
  }

  return (
    <div className="subtitleStylePanel">
      <div className="styleControlsGrid">
        <label>
          Altyazi stili
          <select
            value={selectedPreset.value}
            onChange={(event) => {
              const next = subtitleStylePresets.find((preset) => preset.value === event.target.value);
              if (next) {
                onChange({ ...next.style });
              }
            }}
          >
            {subtitleStylePresets.map((preset) => (
              <option key={preset.value} value={preset.value}>
                {preset.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          X konum
          <input
            type="range"
            min="0"
            max="100"
            value={style.position_x}
            onChange={(event) => updateField("position_x", Number(event.target.value))}
          />
        </label>
        <label>
          Y konum
          <input
            type="range"
            min="0"
            max="100"
            value={style.position_y}
            onChange={(event) => updateField("position_y", Number(event.target.value))}
          />
        </label>
        <label>
          Boyut
          <input
            type="number"
            min="18"
            max="96"
            value={style.font_size}
            onChange={(event) => updateField("font_size", Number(event.target.value))}
          />
        </label>
        <label>
          Yazi
          <input type="color" value={style.text_color} onChange={(event) => updateField("text_color", event.target.value)} />
        </label>
        <label>
          Cizgi
          <input type="color" value={style.outline_color} onChange={(event) => updateField("outline_color", event.target.value)} />
        </label>
        <label>
          Arka plan
          <input type="color" value={style.box_color} onChange={(event) => updateField("box_color", event.target.value)} />
        </label>
        <label className="styleToggle">
          <input
            type="checkbox"
            checked={style.box_enabled}
            onChange={(event) => updateField("box_enabled", event.target.checked)}
          />
          Bant
        </label>
        <label>
          Kutu opaklığı
          <div className="rangeWithValue">
            <input
              type="range"
              min="0"
              max="100"
              value={style.box_opacity ?? 70}
              onChange={(event) => updateField("box_opacity", Number(event.target.value))}
            />
            <span>{style.box_opacity ?? 70}%</span>
          </div>
        </label>
      </div>
    </div>
  );
}

function Editor({ doc, which, onChange }) {
  if (!doc) {
    return null;
  }
  return (
    <div className="editorList">
      {doc.segments.map((segment, index) => (
        <div className="editorRow" key={segment.id}>
          <span className="editorSegId">{segment.id}</span>
          <input
            className="editorTimestamp"
            value={segment.start}
            onChange={(event) => onChange(which, index, "start", event.target.value)}
          />
          <input
            className="editorTimestamp"
            value={segment.end}
            onChange={(event) => onChange(which, index, "end", event.target.value)}
          />
          <textarea
            className="editorText"
            value={segment.text}
            onChange={(event) => onChange(which, index, "text", event.target.value)}
          />
        </div>
      ))}
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
