from pathlib import Path


RENDERER_SOURCE = Path(__file__).resolve().parents[1] / "desktop" / "renderer" / "src" / "main.jsx"
RENDERER_STYLE = Path(__file__).resolve().parents[1] / "desktop" / "renderer" / "src" / "styles.css"
MONTAGE_SOURCE = Path(__file__).resolve().parents[1] / "desktop" / "renderer" / "src" / "montage.jsx"
MONTAGE_TIME_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "desktop"
    / "renderer"
    / "src"
    / "montage-time.mjs"
)
MONTAGE_TIME_TEST_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "desktop"
    / "renderer"
    / "src"
    / "montage-time.test.mjs"
)
MONTAGE_WORKSPACE_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "desktop"
    / "renderer"
    / "src"
    / "montage-workspace.jsx"
)
DOWNLOADER_SOURCE = Path(__file__).resolve().parents[1] / "desktop" / "renderer" / "src" / "downloader.jsx"
MAIN_SOURCE = Path(__file__).resolve().parents[1] / "desktop" / "main" / "main.js"
PRELOAD_SOURCE = Path(__file__).resolve().parents[1] / "desktop" / "preload" / "preload.js"
WEB_SOURCE = Path(__file__).resolve().parents[1] / "app" / "static" / "index.html"
README_SOURCE = Path(__file__).resolve().parents[1] / "README.md"
FEATURE_SOURCE = Path(__file__).resolve().parents[1] / "docs" / "feature.md"
TECH_SOURCE = Path(__file__).resolve().parents[1] / "docs" / "tech.md"
NOTICES_SOURCE = Path(__file__).resolve().parents[1] / "THIRD_PARTY_NOTICES.md"
PIPELINE_SOURCE = Path(__file__).resolve().parents[1] / "app" / "jobs" / "pipeline.py"
JOB_STORE_SOURCE = Path(__file__).resolve().parents[1] / "app" / "jobs" / "store.py"
RECOVERY_SOURCE = Path(__file__).resolve().parents[1] / "app" / "jobs" / "recovery.py"
GROQ_SOURCE = Path(__file__).resolve().parents[1] / "app" / "providers" / "groq_provider.py"
MONTAGE_SERVICE_SOURCE = (
    Path(__file__).resolve().parents[1] / "app" / "montage" / "service.py"
)
MONTAGE_ROUTES_SOURCE = (
    Path(__file__).resolve().parents[1] / "app" / "api" / "montage_routes.py"
)
FFMPEG_SOURCE = Path(__file__).resolve().parents[1] / "app" / "audio" / "ffmpeg_utils.py"


def test_desktop_downloader_workspace_has_approved_states_and_actions():
    source = DOWNLOADER_SOURCE.read_text(encoding="utf-8")

    assert "export function DownloaderWorkspace" in source
    assert "<h1>Video Downloader</h1>" in source
    assert "Best quality · MP4" in source
    assert "Up to 1080p · MP4" in source
    assert "Up to 720p · MP4" in source
    assert "Audio · M4A" in source
    assert "Download a specific range" in source
    assert "Minutes" in source
    assert "Seconds" in source
    assert "Milliseconds" in source
    assert "Until the end of the video" in source
    assert "function timePartsToSeconds" in source
    assert "end_at_media_end: range.endAtMediaEnd" in source
    assert "Check for updates" in source
    assert "Create a YaverSub project" in source
    assert 'record.preset !== "m4a"' in source
    assert "window.yaversub.installYtDlp" in source
    assert "window.yaversub.updateYtDlp" in source
    assert 'status.source === "system"' in source
    assert "System yt-dlp" in source
    assert 'status?.source === "managed"' in source
    assert "/downloads/preview" in source
    assert "/cancel" in source
    assert "/retry" in source


def test_previewing_url_clears_selected_download_record():
    source = DOWNLOADER_SOURCE.read_text(encoding="utf-8")
    preview_handler = source[
        source.index("async function previewUrl") : source.index(
            "async function startDownload"
        )
    ]

    assert "setRecord(null)" in preview_handler


def test_desktop_navigation_mounts_downloader_outside_edit_routes():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")
    style = RENDERER_STYLE.read_text(encoding="utf-8")

    assert 'import { DownloaderWorkspace } from "./downloader.jsx"' in source
    assert ">Projects<" in source
    assert ">Downloader<" in source
    assert 'activeTab === "downloader"' in source
    assert "apiBaseUrl={apiBaseUrl}" in source
    assert "backendReady={backendReady}" in source
    assert "languages={languages}" in source
    assert "translationModels={translationModels}" in source
    assert "onProjectCreated={handleDownloadedProjectCreated}" in source
    assert source.index('if (route.view === "edit")') < source.index(
        'activeTab === "downloader"'
    )

    for class_name in (
        ".modeSwitch",
        ".downloaderShell",
        ".downloaderSidebar",
        ".downloaderWorkspace",
        ".downloadPreviewCard",
        ".downloadProgress",
    ):
        assert class_name in style
    assert "@media (max-width: 900px)" in style


def test_desktop_has_multi_video_montage_editor_contract():
    main_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    workspace_source = MONTAGE_WORKSPACE_SOURCE.read_text(encoding="utf-8")
    montage_source = MONTAGE_SOURCE.read_text(encoding="utf-8")

    assert 'import { MontageWorkspace }' in main_source
    assert "<MontageEditor" in workspace_source
    assert 'uploadJob(body, "/jobs/montage")' in main_source
    assert 'body.append("files", asset.file)' in main_source
    assert 'body.append("timeline", JSON.stringify(' in main_source
    assert '"/montage/retry"' in main_source
    assert "Maximum 20 videos" in montage_source
    assert "Maximum 30 clips" in montage_source
    assert "output_profile: draft.outputProfile" in montage_source
    assert "in_ms:" in montage_source and "out_ms:" in montage_source


def test_desktop_montage_uses_human_minute_second_cut_fields():
    source = MONTAGE_SOURCE.read_text(encoding="utf-8")

    for text in (
        "Start",
        "End",
        "Minutes",
        "Seconds",
        "Use the player's current time as the clip start.",
        "Use the player's current time as the clip end.",
        "The clip must be at least 0.1 seconds long.",
    ):
        assert text in source

    assert "In (ms)" not in source
    assert "Out (ms)" not in source
    assert "must be 100 ms" not in source
    assert "timeFieldsToMilliseconds" in source
    assert "millisecondsToTimeFields" in source
    assert "formatHumanTime" in source


def test_montage_time_copy_and_test_names_are_english():
    source = MONTAGE_TIME_SOURCE.read_text(encoding="utf-8")
    test_source = MONTAGE_TIME_TEST_SOURCE.read_text(encoding="utf-8")

    assert 'return `${fields.minutes} min ${fields.seconds} sec`' in source
    assert '"converts minutes and decimal seconds to milliseconds"' in test_source
    assert '"splits player time into minute and second fields"' in test_source
    assert '"rejects invalid field values"' in test_source
    assert '"formats timeline time for display"' in test_source
    assert '"1 min 12.5 sec"' in test_source
    assert '"0 min 20 sec"' in test_source


def test_product_owned_backend_and_web_runtime_copy_is_english():
    sources = {
        "pipeline": PIPELINE_SOURCE.read_text(encoding="utf-8"),
        "store": JOB_STORE_SOURCE.read_text(encoding="utf-8"),
        "recovery": RECOVERY_SOURCE.read_text(encoding="utf-8"),
        "groq": GROQ_SOURCE.read_text(encoding="utf-8"),
        "montage": MONTAGE_SERVICE_SOURCE.read_text(encoding="utf-8"),
        "montage_routes": MONTAGE_ROUTES_SOURCE.read_text(encoding="utf-8"),
        "ffmpeg": FFMPEG_SOURCE.read_text(encoding="utf-8"),
        "web": WEB_SOURCE.read_text(encoding="utf-8"),
    }

    expected_copy = {
        "pipeline": (
            "Extracting audio",
            "Preparing chunks",
            "Translation disabled",
            "No target language",
        ),
        "store": ("Translation", "Audio extraction"),
        "recovery": ("The application closed or the job was interrupted.",),
        "groq": ("waiting", "model entered cooldown; trying fallback"),
        "montage": (
            "Montage render in progress.",
            "GPU render failed; trying CPU.",
            "Montage completed.",
        ),
        "montage_routes": ("Montage queued.",),
        "ffmpeg": ("FFmpeg error:", "ffprobe error:"),
        "web": ("ffmpeg not found", "API unavailable"),
    }
    for source_name, strings in expected_copy.items():
        for text in strings:
            assert text in sources[source_name]



def test_desktop_montage_is_a_first_class_dedicated_workspace():
    main_source = RENDERER_SOURCE.read_text(encoding="utf-8")

    nav_start = main_source.index('<div className="modeSwitch"')
    nav_end = main_source.index("</div>", nav_start)
    nav = main_source[nav_start:nav_end]
    assert nav.index("<span>Projects</span>") < nav.index("<span>Montage</span>")
    assert nav.index("<span>Montage</span>") < nav.index("<span>Downloader</span>")
    assert 'setActiveTab("montage")' in nav

    sidebar_start = main_source.index('<aside className="sidebar">')
    sidebar_end = main_source.index("</aside>", sidebar_start)
    sidebar = main_source[sidebar_start:sidebar_end]
    assert "<MontageEditor" not in sidebar
    assert "inputModeSwitch" not in sidebar
    assert "Montage project" not in sidebar

    assert 'activeTab === "montage"' in main_source
    assert "<MontageWorkspace" in main_source
    assert MONTAGE_WORKSPACE_SOURCE.is_file()


def test_desktop_montage_workspace_has_persistent_guidance_and_accessible_help():
    workspace = MONTAGE_WORKSPACE_SOURCE.read_text(encoding="utf-8")
    editor = MONTAGE_SOURCE.read_text(encoding="utf-8")
    combined = workspace + editor

    for text in (
        "Add videos",
        "Create clips",
        "Arrange and submit",
        "The timeline order is the final video order",
    ):
        assert text in combined

    assert 'role="tooltip"' in combined
    assert "aria-describedby={id}" in combined
    assert 'aria-label={label}' in combined
    assert 'className="helpTip"' in combined
    assert "function ControlHint" in editor
    assert "<HelpTip" in editor
    assert "<ControlHint" in editor
    assert 'className="montage-section montage-sources"' in editor
    assert 'className="montage-section montage-preview"' in editor
    assert 'className="montage-section montage-timeline-section"' in editor


def test_desktop_montage_workspace_has_wide_and_responsive_layout():
    style = RENDERER_STYLE.read_text(encoding="utf-8")

    assert ".montageWorkspace" in style
    assert ".montageWorkspace .montage-editor" in style
    assert "minmax(240px, 0.8fr)" in style
    assert "minmax(420px, 1.8fr)" in style
    assert "minmax(280px, 1fr)" in style
    assert ".helpTip:hover .helpTooltip" in style
    assert ".helpTip:focus-within .helpTooltip" in style
    assert "@media (max-width: 1180px)" in style
    assert "@media (max-width: 760px)" in style
    assert "@media (prefers-reduced-motion: reduce)" in style


def test_desktop_montage_submission_preserves_draft_on_failure_and_routes_success():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "async function submitMontageJob(event)" in source
    assert 'uploadJob(body, "/jobs/montage")' in source
    assert 'body.append("files", asset.file)' in source
    assert 'body.append("timeline", JSON.stringify(timeline))' in source
    assert 'setActiveTab("project")' in source

    submit_start = source.index("async function submitMontageJob(event)")
    submit_end = source.index("\n  async function selectJob", submit_start)
    submit = source[submit_start:submit_end]
    success_end = submit.index("} catch (error)")
    success = submit[:success_end]
    failure = submit[success_end:]
    assert "setMontageDraft(createEmptyMontageDraft())" in success
    assert "setActiveTab(\"project\")" in success
    assert "setJobHash(job.job_id)" in success
    assert "setMontageDraft" not in failure

    montage_click = source.index('setActiveTab("montage")')
    click_end = source.index("</button>", montage_click)
    assert "setMontageDraft" not in source[montage_click:click_end]


def test_desktop_montage_workspace_reuses_common_settings_and_upload_lock():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")
    workspace = MONTAGE_WORKSPACE_SOURCE.read_text(encoding="utf-8")

    assert "function renderProjectSettings()" in source
    assert "settingsSlot={renderProjectSettings()}" in source
    assert "<form" in workspace
    assert "onSubmit={onSubmit}" in workspace
    assert "disabled={disabled || !canSubmit}" in workspace
    assert "uploadProgress" in workspace
    assert 'aria-label="Montage upload progress"' in workspace


def test_desktop_montage_busy_state_locks_shared_settings():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")
    settings_start = source.index("function renderProjectSettings()")
    settings_end = source.index("\n  const thumbnailUrl", settings_start)
    settings = source[settings_start:settings_end]

    assert settings.count("disabled={busy}") >= 5
    assert "disabled={busy || !form.translationEnabled}" in settings


def test_desktop_montage_upload_exposes_progressbar_semantics():
    workspace = MONTAGE_WORKSPACE_SOURCE.read_text(encoding="utf-8")

    assert 'role="progressbar"' in workspace
    assert "aria-valuemin={0}" in workspace
    assert "aria-valuemax={100}" in workspace
    assert "aria-valuenow={Math.round(normalizedUploadProgress)}" in workspace
    assert 'aria-live="polite"' in workspace


def test_desktop_montage_collapses_before_minimum_columns_overflow():
    style = RENDERER_STYLE.read_text(encoding="utf-8")

    assert """
@media (max-width: 980px) {
  .appShell.montageMode,
  .montageWorkspace .montage-editor {
    grid-template-columns: minmax(0, 1fr);
  }
""" in style


def test_readme_describes_the_dedicated_desktop_montage_workspace():
    readme = README_SOURCE.read_text(encoding="utf-8")

    assert "**Montage** tab" in readme
    assert "Add videos" in readme
    assert "Create clips" in readme
    assert "Arrange and submit" in readme
    assert "when you hover over" in readme


def test_desktop_montage_editor_has_responsive_styles():
    style = RENDERER_STYLE.read_text(encoding="utf-8")

    assert ".montage-editor" in style
    assert ".montage-clip-list" in style
    responsive = style[style.index("@media (max-width: 900px)") :]
    assert ".montage-editor" in responsive


def test_subtitle_preview_tracks_video_metadata():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "const [videoNaturalSize, setVideoNaturalSize] = useState(null)" in source
    assert "onLoadedMetadata={handleLoadedMetadata}" in source
    assert "setVideoNaturalSize({ width: videoWidth, height: videoHeight })" in source


def test_project_name_typing_does_not_update_app_state():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert 'const projectNameRef = useRef("")' in source
    assert 'projectName: ""' not in source
    assert "value={form.projectName}" not in source
    assert "projectNameRef.current = event.target.value" in source
    assert 'body.append("project_name", projectNameRef.current)' in source


def test_subtitle_preview_uses_contain_content_rect_for_overlay():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "function computeContainRect(frameRect, mediaSize)" in source
    assert "const contentRect = videoUrl && videoNaturalSize" in source
    assert "computeContainRect(frameRect, videoNaturalSize)" in source
    assert "left: `${rect.left + (rect.width * style.position_x) / 100}px`" in source
    assert "top: `${rect.top + (rect.height * style.position_y) / 100}px`" in source


def test_subtitle_preview_limits_text_to_visible_video_width():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "const maxTextWidth = Math.max(40, rect.width * 0.88)" in source
    assert "maxWidth: `${maxTextWidth}px`" in source
    assert "resolvePreviewPlayRes(previewMediaSize)" in source
    assert "scalePreviewFontSize(style.font_size, previewPlayRes.width)" in source


def test_subtitle_preview_text_is_single_line_in_react_and_web():
    renderer_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    renderer_style = RENDERER_STYLE.read_text(encoding="utf-8")
    web_source = WEB_SOURCE.read_text(encoding="utf-8")

    react_block = renderer_style[
        renderer_style.index(".subtitlePreviewText {") : renderer_style.index(".subtitlePreviewOverlay", renderer_style.index(".subtitlePreviewText {"))
    ]
    web_block = web_source[
        web_source.index(".subtitle-preview-text {") : web_source.index(".subtitle-preview-frame:focus-visible", web_source.index(".subtitle-preview-text {"))
    ]

    for block in (react_block, web_block):
        assert "white-space: nowrap" in block
        assert "overflow-wrap: normal" in block
        assert "word-break: normal" in block
        assert "overflow-wrap: anywhere" not in block

    assert "function fitSingleLinePreviewFontSize" in renderer_source
    assert "fitSingleLinePreviewFontSize(baseFontSize, sampleOrDefault, maxTextWidth)" in renderer_source
    assert "function fitSingleLinePreviewFontSize" in web_source
    assert "previewFontSizeForElement(preview, previewText)" in web_source
    assert 'replace(/\\s+/g, " ").trim()' in renderer_source
    assert 'replace(/\\s+/g, " ").trim()' in web_source


def test_ui_default_classic_white_style_matches_backend_default():
    renderer_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    web_source = WEB_SOURCE.read_text(encoding="utf-8")

    for source in (renderer_source, web_source):
        classic_start = source.index('style_preset: "classic_white"')
        classic_block = source[classic_start : classic_start + 240]
        assert "position_x: 50" in classic_block
        assert "position_y: 86" in classic_block
        assert "font_size: 36" in classic_block
        assert 'text_color: "#ffffff"' in classic_block
        assert 'outline_color: "#000000"' in classic_block
        assert "box_enabled: false" in classic_block


def test_srt_upload_actions_cover_source_and_all_target_languages():
    renderer_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    web_source = WEB_SOURCE.read_text(encoding="utf-8")

    assert 'const subtitleActionLanguages = ["source", ...targetLanguages];' in renderer_source
    assert 'const subtitleActionLanguages = ["source", ...(metadata.target_languages || [])];' in web_source

    assert "manualSubtitleLanguages" not in renderer_source
    assert "missingManualLangs" not in web_source


def test_render_actions_are_compact_and_stay_on_one_line():
    renderer_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    renderer_style = RENDERER_STYLE.read_text(encoding="utf-8")
    web_source = WEB_SOURCE.read_text(encoding="utf-8")

    assert '<span>{hasSubtitle ? "Replace" : "Upload"}</span>' in renderer_source
    assert 'hasSubtitle ? "Replace" : "Upload"' in web_source

    react_actions = renderer_style[
        renderer_style.index(".renderActionButtons {") : renderer_style.index(".renderLangLabel", renderer_style.index(".renderActionButtons {"))
    ]
    assert "flex-wrap: nowrap" in react_actions
    assert ".renderActionButtons .actionButton {" in react_actions
    assert "height: 26px" in react_actions

    web_actions = web_source[
        web_source.index(".render-item-actions {") : web_source.index(".video-edit-entry-main", web_source.index(".render-item-actions {"))
    ]
    assert "flex-wrap: nowrap" in web_actions
    assert ".render-item-actions .btn {" in web_actions
    assert "min-height: 28px" in web_actions


def test_video_edit_uses_hash_route_and_isolated_view():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "function parseHashRoute(hash = window.location.hash)" in source
    assert 'return { view: "edit", jobId, lang }' in source
    assert "window.addEventListener(\"hashchange\", handleHashChange)" in source
    assert "setEditHash(activeJob.job_id, lang)" in source
    assert "setJobHash(activeJob?.job_id || route.jobId)" in source
    assert "panelVideoEditEntry" in source
    assert "editEntryLanguages" in source
    assert "Edit video" in source
    assert "Ready to render" in source
    assert "Edited video available" in source
    assert "Edit in progress" in source
    assert "<span>Edit</span>" not in source
    assert "window.confirm(confirmMessage)" in source

    studio_start = source.index('<div className="studioSettingsArea">')
    studio_end = source.index('<div className="panel panelEditor wide">', studio_start)
    studio_settings = source[studio_start:studio_end]
    assert "panelVideoEditEntry" in studio_settings
    assert "SubtitleStyleControls" in studio_settings
    assert "setEditHash(activeJob.job_id, lang)" in source
    assert "renderActionItem" in source
    assert "Render again" not in source

    edit_start = source.index("function renderEditView")
    edit_end = source.index('if (route.view === "edit")', edit_start)
    edit_view = source[edit_start:edit_end]
    assert "panelEditVideo" in edit_view
    assert "panelPreview" not in edit_view
    assert "panelEditor" not in edit_view


def test_video_edit_preview_version_uses_edit_metadata():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "function editVideoVersion(job, lang)" in source
    assert "job?.files?.edited_videos?.[lang]" in source
    assert "job?.extra?.edit_settings?.[lang]" in source
    assert "buildEditPreviewUrl(apiBaseUrl, activeJob.job_id, lang, editVideoVersion(activeJob, lang))" in source


def test_video_edit_polling_continues_while_edit_stage_runs():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "function isEditProgressRunning(job)" in source
    assert "job?.extra?.progress?.stages?.edit?.state === \"running\"" in source
    assert "function shouldContinuePolling(job)" in source
    assert "!terminalStatuses.has(job.status) || isEditProgressRunning(job)" in source


def test_render_failure_uses_progress_stage_detail():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "function isRenderProgressRunning(job)" in source
    assert "job?.extra?.progress?.stages?.render?.state === \"running\"" in source
    assert "function renderProgressFailure(job)" in source
    assert "renderStage?.state !== \"failed\"" in source
    assert "renderStage.detail || job?.error || \"Render failed\"" in source
    assert "const renderFailure = renderError || renderProgressFailure(activeJob)" in source
    assert "renderFailure || activeJob?.error" in source
    assert "isRenderProgressRunning(job)" in source


def test_video_edit_separates_trim_and_speed_actions():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "Trim / speed" not in source
    assert "function hasEditGpuEncoder(healthPayload)" in source
    assert "async function confirmEditCpuFallbackIfNeeded()" in source
    assert "No GPU was found. Do you want to continue with the CPU?" in source
    assert "setEditTransformMode" in source
    assert 'editTransformMode === "trim"' in source
    assert 'editTransformMode === "speed"' in source
    assert "function applyTrimEditVideo(lang)" in source
    assert "body: JSON.stringify({ start_seconds: start, end_seconds: end, speed: 1, allow_cpu_fallback: allowCpuFallback })" in source
    assert "function applySpeedEditVideo(lang)" in source
    assert "body: JSON.stringify({ start_seconds: null, end_seconds: null, speed, allow_cpu_fallback: allowCpuFallback })" in source
    assert "No trim is applied when the whole video is selected." in source
    assert "1x speed is already the current speed." in source
    edit_start = source.index("function renderEditView")
    edit_end = source.index('if (route.view === "edit")', edit_start)
    edit_view = source[edit_start:edit_end]
    assert 'type="number"' not in edit_view


def test_video_edit_imports_clips_before_concat_apply():
    source = RENDERER_SOURCE.read_text(encoding="utf-8")

    assert "const [importedEditClips, setImportedEditClips] = useState([])" in source
    assert "function importConcatEditVideos" in source
    assert "onChange={(event) => importConcatEditVideos(Array.from(event.target.files || []))}" in source
    assert "async function concatEditVideos(lang)" in source
    assert "async function selectImportedClip(lang, clip)" in source
    assert "activeImportId(activeJob, lang)" in source
    assert "/imports" in source
    assert "files.forEach((file) => body.append(\"files\", file))" in source
    assert "moveImportedClip" in source
    assert "reorderImportedClip" in source
    assert "draggable" in source
    assert "Import a video before applying." in source


def test_electron_groq_key_onboarding_uses_secure_ipc_and_never_prefills_the_key():
    renderer_source = RENDERER_SOURCE.read_text(encoding="utf-8")
    renderer_style = RENDERER_STYLE.read_text(encoding="utf-8")
    main_source = MAIN_SOURCE.read_text(encoding="utf-8")
    preload_source = PRELOAD_SOURCE.read_text(encoding="utf-8")

    assert "Groq API key required" in renderer_source
    assert "Groq API key configured" in renderer_source
    assert 'type="password"' in renderer_source
    assert 'autoComplete="new-password"' in renderer_source
    assert 'event.key === "Escape" && !required' in renderer_source
    assert 'event.key !== "Tab"' in renderer_source
    assert "groqDialogRef" in renderer_source
    assert "window.yaversub.saveGroqApiKey(groqApiKey)" in renderer_source
    assert "window.yaversub.removeGroqApiKey()" in renderer_source
    assert "groqKeyDialogBackdrop" in renderer_style
    assert "safeStorage" in main_source
    assert 'ipcMain.handle("groq-key:save"' in main_source
    assert 'ipcMain.handle("groq-key:remove"' in main_source
    assert 'ipcRenderer.invoke("groq-key:status")' in preload_source
    assert 'ipcRenderer.invoke("groq-key:save", apiKey)' in preload_source
    assert 'ipcRenderer.invoke("groq-key:remove")' in preload_source


def test_downloader_documentation_covers_user_flow_security_and_licensing():
    combined_user_docs = (
        README_SOURCE.read_text(encoding="utf-8")
        + FEATURE_SOURCE.read_text(encoding="utf-8")
    )
    tech = TECH_SOURCE.read_text(encoding="utf-8")
    notices = NOTICES_SOURCE.read_text(encoding="utf-8")

    assert "Documents/YaverSub/downloads" in combined_user_docs
    for preset in ("best_mp4", "mp4_1080", "mp4_720", "m4a"):
        assert preset in combined_user_docs
    assert "public" in combined_user_docs.lower()
    assert "cookie" in combined_user_docs.lower()

    assert "YAVERSUB_YTDLP_PATH" in tech
    assert "YAVERSUB_DOWNLOADS_DIR" in tech
    assert "YAVERSUB_DOWNLOAD_STATE_DIR" in tech

    assert "yt-dlp" in notices
    assert "Unlicense" in notices
    assert "THIRD_PARTY_LICENSES.txt" in notices
