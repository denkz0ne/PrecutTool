import unittest
from pathlib import Path


class ReviewTemplateTests(unittest.TestCase):
    def test_settings_exposes_confirmed_desktop_database_restore_action(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")

        self.assertIn('id="restoreDatabaseBackup"', html)
        self.assertIn('restoreDatabaseFromSettings()', html)
        self.assertIn('precutToolDesktop.restoreDatabase()', html)

    def test_sync_saves_current_uuid_before_requesting_match_history(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")

        sync = html.split("async function syncMatchesFromSettings(){", 1)[1].split("\n}", 1)[0]
        self.assertIn("saveGlobalSettings(false)", sync)
        self.assertLess(sync.index("saveGlobalSettings(false)"), sync.index('fetch("/api/matches/sync"'))
        self.assertIn("Settings could not be saved; matches were not synced.", sync)
        self.assertIn("async function saveGlobalSettings(refresh=true)", html)

    def test_blockfront_settings_use_masked_api_key_and_configurable_base_url(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")

        self.assertIn('id="settingBlockfrontApiUrl"', html)
        self.assertIn('id="settingBlockfrontApiKey" type="password"', html)
        self.assertIn('id="settingClearBlockfrontApiKey"', html)
        self.assertIn('blockfront_clear_api_key:', html)
        self.assertIn('values.blockfront_api_key = apiKeyInput.value.trim()', html)
        self.assertIn('apiKeyInput.placeholder = result.blockfront_api_key_configured', html)

    def test_settings_exposes_confirmed_cache_clearing_action(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")
        self.assertIn('id="clearTemporaryCache"', html)
        self.assertIn('clearTemporaryCacheFromSettings()', html)
        self.assertIn('precutToolDesktop.clearTemporaryCache()', html)

    def test_compact_layout_uses_exclusive_overlay_drawers(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")
        css = Path("src/bf_highlight/review/static/desktop.css").read_text(encoding="utf-8")
        workspaces = Path("src/bf_highlight/review/static/workspaces.js").read_text(encoding="utf-8")
        self.assertIn("innerWidth / scale <= 1278", workspaces)
        self.assertIn("compact-media-open .media-panel", css)
        self.assertIn("compact-inspector-open .inspector-panel", css)
        self.assertIn('app.classList.remove(other)', html)
        self.assertIn('event.key === "Escape"', html)

    def test_virtualized_lists_and_shortcut_focus_guards_are_present(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")
        self.assertIn('src="/static/list_virtualizer.js"', html)
        self.assertIn("renderVirtualRows(videoList, filtered, 82", html)
        self.assertIn("renderVirtualRows(videoList, clips, 74", html)
        self.assertIn("renderVirtualRows(clipList, clips, 76", html)
        self.assertIn('const focused = container.contains(document.activeElement)', html)
        self.assertIn('row.dataset.virtualIndex=String(index)', html)
        self.assertIn('target.tagName === "BUTTON" || target.tagName === "A"', html)
        self.assertIn("Shortcuts pause while a button, link, or text field has focus", html)

    def test_keyboard_shortcuts_are_present(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")

        expected_snippets = [
            'event.code === "Space"',
            'case "a":',
            'case "s":',
            'case "q":',
            'case "w":',
            'case "x":',
            'case "c":',
            'case "n":',
            'case "p":',
            'event.key === "ArrowLeft"',
            'event.key === "ArrowRight"',
            "startArrowHold",
            "finishArrowHold",
            "scrubTimeline",
            "isScrubbingTimeline",
            "workStart",
            "workEnd",
            "renderTimeRuler",
            "clipDrag",
            "beginClipDrag",
            "commitWorkBoundary",
            "manualTogglePlay",
            "clipEndStopArmed",
            ".media-panel { grid-column: 2;",
            ".workarea { grid-column: 3;",
            ".inspector-panel { grid-column: 4;",
            "syncRailButtons",
            'showLeft.classList.toggle("active"',
            'showRight.classList.toggle("active"',
            'id="showProject"',
            'id="showSettings"',
            'id="settingsView"',
            'id="downloadThirdPartyNotices"',
            'saveGlobalSettings',
            'refreshDiagnostics',
            'downloadDiagnosticsBundle',
            'id="downloadDiagnosticsBundle"',
            'settingAutoDetect',
            'settingRenderStability',
            'settingRenderDepth',
            'settingPreviewVolume',
            'settingUiScale',
            'id="projectView"',
            'id="projectSelector"',
            'activeProjectId = null',
            'last_active_project_id',
            '/api/projects/${activeProjectId}/activate',
            'detection.error',
            'aria-label="${escapeHtml(detectionTitle)}"',
            'id="projectToolbar"',
            'id="clipToolbar"',
            'id="projectInspector"',
            'id="clipInspector"',
            'id="projectName"',
            'id="projectInputFolders"',
            'id="projectVegasProject"',
            'id="projectRenderDirs"',
            'id="projectRenderStability"',
            'id="projectRenderDepth"',
            'id="projectVegasWidth"',
            'id="projectVegasHeight"',
            'id="projectVegasFps"',
            'id="batchVegasWidth"',
            'id="batchVegasHeight"',
            'id="batchVegasFps"',
            'Canvas: ${preflight.settings.vegas_width}',
            'settings=batchVegasSettings()',
            'id="refreshFinalRenders"',
            'renderProjectInspector(); autoRefreshProjectRenders();',
            '/final-renders/${render.id}/media',
            'Confirm final render',
            'Not a final render',
            'refreshFinalRenderList',
            'autoRefreshProjectRenders',
            'data-folder-target="projectInputFolders"',
            'id="projectExportFolder"',
            'data-folder-target="projectWorkFolder"',
            'data-folder-target="projectExportFolder"',
            "browseFolder",
            "/api/system/browse-folder",
            "saveProjectSettings",
            "scanProjectFolders",
            "/api/projects/${projectId}",
            "/api/projects/${projectId}/scan",
            'New project',
            'Archive project',
            'Delete project',
            'Scan folders',
            'id="mediaModeVideos"',
            'id="mediaModeClips"',
            'id="clipExportActions"',
            '.clip-export-actions[hidden] { display: none; }',
            '.clip-status-filters button.active',
            'id="clipStatusFilters"',
            'id="exportMarkedClips"',
            'Deselect',
            'exportSelection',
            'event.ctrlKey || event.metaKey',
            'toggleExportSelection',
            'exportMarkedClips',
            'data-clip-status-filter',
            ".app.project-mode .project-view",
            ".app.project-mode #projectToolbar",
            ".app.project-mode #projectInspector",
            'showLeft = document.getElementById("showLeft")',
            'showRight = document.getElementById("showRight")',
            'grid-template-rows: 58px auto 112px 1fr',
            'class="work-spacer"',
            "renderProjectView",
            "renderTagBadges",
            "addTagFromInput",
            "selectClipFromLibrary",
            "playClip",
            "data-play-clip",
            "Play this clip",
            "clip-navigator-row",
            "clip-navigator-select",
            "clip-navigator-header",
            "formatClipTime",
            "Clips in this video",
            'data-relink-video="${video.id}"',
            'role="button" tabindex="0" aria-label="Relink missing source video"',
            "async function relinkVideo(videoId, trigger)",
            'relinkButton.onkeydown = event => { if (event.key === "Enter" || event.key === " ")',
            'fetch("/api/system/browse-video", {method:"POST"})',
            "Review clips and markers were preserved.",
            "clip-export-one",
            "data-export-clip",
            "Export selected clip to VEGAS",
            "exportSelectedClip",
            "exportClipsToVegas",
            "/export/preflight",
            "preflight_token",
            "Remove ${removableIds.length} problem clip(s) from this batch and check again?",
            "Preflight passed for",
            'method: "DELETE"',
            "VEGAS export cancelled. Clip statuses were not changed.",
            "const validIds = (preflight.valid_ids || []).map(Number)",
            'id="detectEvents"',
            'id="sourceMeta"',
            'formatVideoMeta',
            'sourceMeta.textContent',
            'const nextVideo = orderedVideos[currentIndex + 1] || orderedVideos[currentIndex - 1] || null;',
            'player.removeAttribute("src"); player.load();',
            'await new Promise(resolve => setTimeout(resolve, 400));',
            "detectCurrentVideo",
            "refreshDetectionState",
            "completedNow",
            "await loadData(); return;",
            "/api/videos/${video.id}/detect",
            "workStart = 0; workEnd = durationLimit();",
            "player.currentTime = Number(clip.start);",
            "player.currentTime = Number(clip.end);",
        ]
        for snippet in expected_snippets:
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, html)
        self.assertNotIn("Start -1s", html)
        self.assertNotIn('id="prevClip"', html)
        self.assertNotIn('id="nextClip"', html)
        self.assertIn('id="markDoneTop"', html)
        self.assertIn('id="proposalPanel"', html)
        self.assertIn('class="settings-section proposal-panel" id="proposalPanel"', html)
        self.assertIn('Create ${clips.length} proposed draft clip(s)', html)
        self.assertIn('/api/videos/${video.id}/detection-proposals/${currentProposal.id}/apply', html)
        self.assertIn('Current event markers', html)
        self.assertIn('Proposed event markers', html)
        self.assertIn('Current clip ranges', html)
        self.assertIn('Proposed clip ranges', html)
        self.assertIn('Existing clips and manual edits stay unchanged.', html)
        self.assertIn('video?.event_count ? "Redetect" : "Detect events"', html)
        self.assertIn('video?.review_status === "done" ? "UnDONE" : "DONE"', html)
        self.assertIn('video.review_status === "done" ? "in_progress" : "done"', html)
        self.assertNotIn('id="collapseLeft"', html)
        self.assertNotIn('id="collapseRight"', html)
        self.assertNotIn('id="focusMode"', html)
        self.assertNotIn('class="transport"', html)


    def test_match_picker_handles_nullable_blockfront_match_timestamps(self):
        html = Path("src/bf_highlight/review/templates/index.html").read_text(encoding="utf-8")
        self.assertIn("function formatMatchEndedAt(match)", html)
        self.assertIn('"Time unavailable"', html)
        self.assertIn("formatMatchEndedAt(match)", html)
        self.assertNotIn('new Date(match.ended_at).toLocaleString()', html)
        workspaces = Path("src/bf_highlight/review/static/workspaces.js").read_text(encoding="utf-8")
        self.assertIn("candidate?.duration_seconds == null", workspaces)
        self.assertIn("return 'Match interval unavailable'", workspaces)


if __name__ == "__main__":
    unittest.main()
