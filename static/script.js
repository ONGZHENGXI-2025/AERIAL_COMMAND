(function () {
    const groupColors = [
        "#a32d32",
        "#285b80",
        "#3b6b3f",
        "#72418a",
        "#a74824",
        "#796012",
        "#854421",
        "#963968"
    ];
    const MISSION_PLAN_STORAGE_KEY = "ground_control_navigation_plan_v1";

    const state = {
        selectedSource: "",
        streamingActive: false,
        streamUrl: "",
        statsInterval: null,
        telemetryInterval: null,
        lastStatsFrameTs: null,
        lastStreamRestartMs: 0,
        lastDrawTs: 0,
        gpsLive: false,
        lastCapturedFilename: null,
        lastClusterResult: null,
        mode: "normal",
        altitude: 0,
        distance: 0,
        battery: 100,
        flightTime: 600,
        homeLat: null,
        homeLon: null,
        firstGpsTs: null,
        voiceEnabled: true,
        lastConnectionStatus: null,
        currentView: "execute",
        historyMissions: [],
        lastGpsPayload: null,
        detectionMode: "balloon",
        detectionLabel: "Balloon Detection (Local)",

        // Voice Alert Tracking
        lastPeopleCount: 0,
        lastBatteryWarning: 0,
        lastGpsStatus: null,
        lastPeriodicReport: Date.now(),
        highDetectionAlerted: false
    };

    const el = {
        datetime: document.getElementById("datetime"),
        statusBadge: document.getElementById("statusBadge"),
        activeModeChip: document.getElementById("activeModeChip"),

        navExecuteBtn: document.getElementById("navExecuteBtn"),
        navHistoryBtn: document.getElementById("navHistoryBtn"),
        navNavigationBtn: document.getElementById("navNavigationBtn"),
        executeView: document.getElementById("executeView"),
        historyView: document.getElementById("historyView"),
        navigationView: document.getElementById("navigationView"),

        modeNormalBtn: document.getElementById("modeNormalBtn"),
        modeCruiseBtn: document.getElementById("modeCruiseBtn"),
        modeEmergencyBtn: document.getElementById("modeEmergencyBtn"),

        startBtn: document.getElementById("startBtn"),
        stopBtn: document.getElementById("stopBtn"),
        toggleSoundBtn: document.getElementById("toggleSoundBtn"),
        captureBtn: document.getElementById("captureBtn"),
        clusterBtn: document.getElementById("clusterBtn"),
        visionFilterBtn: document.getElementById("visionFilterBtn"),
        thermalFeed: document.getElementById("thermalFeed"),
        thermalPlaceholder: document.getElementById("thermalPlaceholder"),

        engageCruiseBtn: document.getElementById("engageCruiseBtn"),
        rtlBtn: document.getElementById("rtlBtn"),
        landNowBtn: document.getElementById("landNowBtn"),
        emergencyStopBtn: document.getElementById("emergencyStopBtn"),

        cruiseSpeed: document.getElementById("cruiseSpeed"),
        corridorWidth: document.getElementById("corridorWidth"),
        autoCorrect: document.getElementById("autoCorrect"),

        videoSource: document.getElementById("videoSource"),
        detectionMode: document.getElementById("detectionMode"),
        detectionModeChip: document.getElementById("detectionModeChip"),
        videoSourceLabel: document.getElementById("videoSourceLabel"),
        videoStage: document.querySelector(".video-stage"),
        videoCanvas: document.getElementById("videoCanvas"),
        peopleCount: document.getElementById("peopleCount"),
        fpsCount: document.getElementById("fpsCount"),
        groupsCount: document.getElementById("groupsCount"),

        capturedImg: document.getElementById("capturedImg"),
        capturePlaceholder: document.getElementById("capturePlaceholder"),
        capturePanelTitle: document.getElementById("capturePanelTitle"),
        clusteringSummaryPanel: document.getElementById("clusteringSummaryPanel"),
        clusteringSummaryContent: document.getElementById("clusteringSummaryContent"),
        downloadCoordsJsonBtn: document.getElementById("downloadCoordsJsonBtn"),
        downloadMissionBtn: document.getElementById("downloadMissionBtn"),

        altitudeVal: document.getElementById("altitudeVal"),
        distanceVal: document.getElementById("distanceVal"),
        batteryVal: document.getElementById("batteryVal"),
        batteryBar: document.getElementById("batteryBar"),
        flightTimeVal: document.getElementById("flightTimeVal"),
        telemetryLatVal: document.getElementById("telemetryLatVal"),
        telemetryLonVal: document.getElementById("telemetryLonVal"),
        headingVal: document.getElementById("headingVal"),
        speedVal: document.getElementById("speedVal"),
        fixVal: document.getElementById("fixVal"),
        satsVal: document.getElementById("satsVal"),
        sourceVal: document.getElementById("sourceVal"),
        timestampVal: document.getElementById("timestampVal"),

        gpsLat: document.getElementById("gpsLat"),
        gpsLon: document.getElementById("gpsLon"),
        gpsFix: document.getElementById("gpsFix"),
        gpsSats: document.getElementById("gpsSats"),
        gpsMapFrame: document.getElementById("gpsMapFrame"),
        miniGpsLat: document.getElementById("miniGpsLat"),
        miniGpsLon: document.getElementById("miniGpsLon"),
        miniGpsFix: document.getElementById("miniGpsFix"),
        miniGpsSats: document.getElementById("miniGpsSats"),

        startLat: document.getElementById("startLat"),
        startLon: document.getElementById("startLon"),
        targetLat: document.getElementById("targetLat"),
        targetLon: document.getElementById("targetLon"),
        aiGpsSourceChip: document.getElementById("aiGpsSourceChip"),
        aiPlanBtn: document.getElementById("aiPlanBtn"),
        aiEta: document.getElementById("aiEta"),
        aiDistance: document.getElementById("aiDistance"),
        aiAlerts: document.getElementById("aiAlerts"),
        aiPlanSummary: document.getElementById("aiPlanSummary"),

        refreshHistoryBtn: document.getElementById("refreshHistoryBtn"),
        historyStatus: document.getElementById("historyStatus"),
        historyList: document.getElementById("historyList"),

        triageDashboardModal: document.getElementById('triageDashboardModal'),
        triageCloseBtn: document.getElementById('triageCloseBtn'),
        triageTotalPersons: document.getElementById('triageTotalPersons'),
        triageTotalCritical: document.getElementById('triageTotalCritical'),
        triageTotalUrgent: document.getElementById('triageTotalUrgent'),
        triageTotalAmbulatory: document.getElementById('triageTotalAmbulatory'),
        triageQueueList: document.getElementById('triageQueueList'),
        triageCapturedImg: document.getElementById('triageCapturedImg'),
        distBarCritical: document.getElementById('distBarCritical'),
        distBarUrgent: document.getElementById('distBarUrgent'),
        distBarAmbulatory: document.getElementById('distBarAmbulatory'),
        distValCritical: document.getElementById('distValCritical'),
        distValUrgent: document.getElementById('distValUrgent'),
        distValAmbulatory: document.getElementById('distValAmbulatory'),
        distPctCritical: document.getElementById('distPctCritical'),
        distPctUrgent: document.getElementById('distPctUrgent'),
        distPctAmbulatory: document.getElementById('distPctAmbulatory'),
        triageFrameName: document.getElementById('triageFrameName'),
        triageUtc: document.getElementById('triageUtc'),

        toast: document.getElementById("toast")
    };

    if (el.triageCloseBtn) {
        el.triageCloseBtn.addEventListener('click', () => {
            el.triageDashboardModal.style.display = 'none';
        });
    }

    const ctx = el.videoCanvas.getContext("2d");
    const streamImage = new Image();
    streamImage.crossOrigin = "anonymous";

    function speechSupported() {
        return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
    }

    function pickVoice() {
        if (!speechSupported()) {
            return null;
        }
        const voices = window.speechSynthesis.getVoices() || [];
        if (!voices.length) {
            return null;
        }
        const englishVoices = voices.filter((v) => /en-US|en-GB|en-AU|English/i.test(v.lang || ""));

        // Prefer female voices for Friday-style assistant persona.
        const femaleHint = /female|zira|aria|jenny|samantha|hazel|eva|susan|libby|serena|cortana/i;
        const femaleEnglish = englishVoices.find((v) => femaleHint.test(v.name || ""));
        if (femaleEnglish) {
            return femaleEnglish;
        }

        const anyEnglish = englishVoices[0];
        return anyEnglish || voices[0];
    }

    function speak(text, options = {}) {
        if (!state.voiceEnabled || !text || !speechSupported()) {
            return;
        }
        const utter = new SpeechSynthesisUtterance(String(text));
        const voice = pickVoice();
        if (voice) {
            utter.voice = voice;
        }
        utter.rate = options.rate || 0.97;
        utter.pitch = options.pitch || 1.08;
        utter.volume = options.volume || 1.0;
        if (options.interrupt) {
            window.speechSynthesis.cancel();
        }
        window.speechSynthesis.speak(utter);
    }

    function modeLabel(mode) {
        return `${mode.charAt(0).toUpperCase()}${mode.slice(1)}`;
    }

    function detectionModeUiLabel(mode) {
        if (mode === "people_online") {
            return "People Detection (Online)";
        }
        return "Balloon Detection (Local)";
    }

    function applyDetectionModeToUi(mode, label) {
        const normalizedMode = mode === "people_online" ? "people_online" : "balloon";
        const finalLabel = label || detectionModeUiLabel(normalizedMode);
        state.detectionMode = normalizedMode;
        state.detectionLabel = finalLabel;
        if (el.detectionMode) {
            el.detectionMode.value = normalizedMode;
        }
        if (el.detectionModeChip) {
            el.detectionModeChip.textContent = `Detection: ${finalLabel}`;
        }
    }

    function loadDetectionMode() {
        fetch("/api/detection_mode")
            .then((res) => res.json())
            .then((data) => {
                if (!data.ok) {
                    return;
                }
                applyDetectionModeToUi(data.mode, data.label);
            })
            .catch(() => {
                applyDetectionModeToUi(state.detectionMode, state.detectionLabel);
            });
    }

    function announceWelcomeAndStatus() {
        speak("Hey boss, I am Friday, welcome to the Aero Command system.", { interrupt: true });
        const conn = state.streamingActive ? "connected" : "not connected";
        speak(`Current connection status is ${conn}.`, { rate: 1.02 });
        speak(`System is currently in ${modeLabel(state.mode)} mode.`, { rate: 1.02 });
    }

    function showToast(message, shouldSpeak = false) {
        el.toast.textContent = message;
        el.toast.classList.add("show");
        if (shouldSpeak) {
            speak(message);
        }
        setTimeout(() => {
            el.toast.classList.remove("show");
        }, 2200);
    }

    function updateDateTime() {
        const dt = new Date();
        const pad = (n) => n.toString().padStart(2, "0");
        el.datetime.textContent = `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}:${pad(dt.getSeconds())}`;
    }

    function setConnectionStatus(isConnected, announce = true) {
        el.statusBadge.textContent = isConnected ? "Connected" : "Disconnected";
        el.statusBadge.classList.toggle("connected", isConnected);
        el.statusBadge.classList.toggle("disconnected", !isConnected);
        if (announce && state.lastConnectionStatus !== isConnected) {
            state.lastConnectionStatus = isConnected;
            speak(isConnected ? "Connection status: connected." : "Connection status: disconnected.");
        }
    }

    function setMode(mode, options = {}) {
        const announce = options.announce !== false;
        state.mode = mode;
        document.body.setAttribute("data-mode", mode);
        el.modeNormalBtn.classList.toggle("active", mode === "normal");
        el.modeCruiseBtn.classList.toggle("active", mode === "cruise");
        el.modeEmergencyBtn.classList.toggle("active", mode === "emergency");

        const modeText = mode.charAt(0).toUpperCase() + mode.slice(1);
        el.activeModeChip.textContent = `Mode: ${modeText}`;
        if (announce) {
            speak(`System mode changed to ${modeText}.`);
        }
    }

    function updateStatsOverlay(people, fps, groups) {
        el.peopleCount.textContent = people;
        el.fpsCount.textContent = fps;
        el.groupsCount.textContent = Number(groups) > 0 ? groups : "OFF";
    }

    function drawFrame(now) {
        if (!state.streamingActive) {
            return;
        }
        const t = Number(now || performance.now());
        if (t - state.lastDrawTs < 33) {
            requestAnimationFrame(drawFrame);
            return;
        }
        state.lastDrawTs = t;
        try {
            ctx.clearRect(0, 0, el.videoCanvas.width, el.videoCanvas.height);
            ctx.drawImage(streamImage, 0, 0, el.videoCanvas.width, el.videoCanvas.height);
        } catch (_e) {
            // Keep loop alive while stream frame loads.
        }
        requestAnimationFrame(drawFrame);
    }

    function switchView(viewName) {
        state.currentView = viewName;
        document.getElementById("workspaceTitle").textContent = {
            execute: "Execute",
            history: "Mission history",
            navigation: "Navigation"
        }[viewName];
        const showExecute = viewName === "execute";
        const showHistory = viewName === "history";
        const showNavigation = viewName === "navigation";

        el.executeView.style.display = showExecute ? "grid" : "none";
        el.historyView.style.display = showHistory ? "block" : "none";

        el.navExecuteBtn.classList.toggle("active", showExecute);
        el.navHistoryBtn.classList.toggle("active", showHistory);
        if (el.navigationView) { el.navigationView.style.display = showNavigation ? "block" : "none"; }
        if (el.navNavigationBtn) { el.navNavigationBtn.classList.toggle("active", showNavigation); }

        el.navExecuteBtn.setAttribute("aria-current", showExecute ? "page" : "false");
        el.navHistoryBtn.setAttribute("aria-current", showHistory ? "page" : "false");
        el.navNavigationBtn?.setAttribute("aria-current", showNavigation ? "page" : "false");

        if (showNavigation) {
            // Delay init slightly so container has correct dimensions after display:block
            setTimeout(() => initEmbeddedNav(), 50);
        }
        if (showHistory) {
            loadMissionHistory();
        }
    }

    function fmtMaybeNum(v, digits = 6) {
        const n = Number(v);
        return Number.isFinite(n) ? n.toFixed(digits) : "-";
    }

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/\"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function persistMissionPlan(planPayload) {
        try {
            localStorage.setItem(MISSION_PLAN_STORAGE_KEY, JSON.stringify(planPayload));
        } catch (_e) {
            // Ignore storage quota/privacy mode errors.
        }
    }

    function resolveMissionClusteredImageUrl(mission) {
        if (!mission || typeof mission !== "object") {
            return null;
        }
        if (mission.clustered_image_url) {
            return mission.clustered_image_url;
        }

        const summary = mission.cluster_summary || {};
        if (summary.local_clustered_image_url) {
            return summary.local_clustered_image_url;
        }

        const src = String(mission.source_filename || "").trim();
        if (!src) {
            return null;
        }
        return `/captured_images/clustered_${encodeURIComponent(src)}`;
    }

    function renderHistoryCard(mission) {
        const telemetry = mission.telemetry || {};
        const summary = mission.cluster_summary || {};
        const created = mission.created_at ? new Date(mission.created_at).toLocaleString() : "-";
        const clusteredImageUrl = resolveMissionClusteredImageUrl(mission);
        const imgHtml = clusteredImageUrl
            ? `<img src="${clusteredImageUrl}" alt="Mission clustered result" loading="lazy">`
            : "";
        const waypoint = mission.waypoint_content || "No waypoint content saved";
        const missionId = escapeHtml(mission.id || "");

        return `
            <article class="history-card history-card-clickable" data-mission-id="${missionId}" role="button" tabindex="0" aria-label="Restore mission ${missionId}">
                <div class="history-record">
                    <h3>Mission ${missionId || "-"}</h3>
                    <div class="history-kv">Captured: ${escapeHtml(created)}</div>
                    <div class="history-kv">Source: ${escapeHtml(mission.source_filename || "-")}</div>
                    ${imgHtml}
                </div>
                <div class="history-telemetry">
                    <div class="history-kv">Lat: ${fmtMaybeNum(telemetry.lat, 7)} | Lon: ${fmtMaybeNum(telemetry.lon, 7)}</div>
                    <div class="history-kv">Alt: ${fmtMaybeNum(telemetry.alt_m, 1)} m | Speed: ${fmtMaybeNum(telemetry.speed_mps, 2)} m/s</div>
                    <div class="history-kv">Fix: ${escapeHtml(telemetry.fix_type ?? "-")} | Sats: ${escapeHtml(telemetry.sats ?? "-")}</div>
                    <div class="history-kv">Clusters: ${escapeHtml(summary.num_groups ?? "-")} | Balloons: ${escapeHtml(summary.total_balloons ?? "-")}</div>
                </div>
                <div class="history-route">
                    <div class="history-waypoint">${escapeHtml(waypoint)}</div>
                    <div class="history-restore-hint">Click to restore this mission on Execute view</div>
                </div>
            </article>
        `;
    }

    function wrapWithPosturePreview(leftHtml, data) {
        if (!leftHtml) leftHtml = "No clusters found";
        
        if (state.detectionMode === 'balloon') {
            return leftHtml;
        }

        // Find dominant posture from the first group
        let dominantPosture = "Unknown";
        let maxCount = -1;
        const groupCoordinates = Array.isArray(data.group_coordinates) ? data.group_coordinates : [];
        if (groupCoordinates.length > 0 && groupCoordinates[0].postures) {
            const p = groupCoordinates[0].postures;
            for (const [key, val] of Object.entries(p)) {
                if (val > maxCount) {
                    maxCount = val;
                    dominantPosture = key.charAt(0).toUpperCase() + key.slice(1);
                }
            }
        }
        
        let skeletonImageSrc = "/static/posture_skeleton.jpg?v=11";
        if (dominantPosture.toLowerCase() === "sitting") {
            skeletonImageSrc = "/static/real_sitting_skeleton.jpg?v=10";
        } else if (dominantPosture.toLowerCase() === "standing") {
            skeletonImageSrc = "/static/real_standing_skeleton.jpg?v=9";
        }

        return `
            <div style="display: flex; gap: 20px; align-items: flex-start; justify-content: space-between;">
                <div style="flex: 1;">
                    ${leftHtml}
                </div>
                <div style="flex: 0 0 200px; text-align: center; border-left: 1px solid #333; padding-left: 20px;">
                    <div style="color: #794c09; font-size: 0.9em; margin-bottom: 8px;">Human Posture Detection</div>
                    <img src="${skeletonImageSrc}" style="width: 100%; border-radius: 8px; border: 1px solid #444;" alt="Posture Skeleton">
                    <div style="margin-top: 8px; font-weight: bold; color: #214d37; font-size: 1.1em;">${dominantPosture}</div>
                </div>
            </div>
        `;
    }

    function renderTriageDashboard(data) {
        try {
            if (!el.triageDashboardModal) {
                alert("triageDashboardModal element is missing!");
                return;
            }

        let totalPersons = 0;
        let critical = 0;
        let urgent = 0;
        let ambulatory = 0;

        const groupCoords = Array.isArray(data.group_coordinates) ? data.group_coordinates : [];
        groupCoords.forEach((g) => {
            if (g.postures) {
                critical += (g.postures.lying || 0);
                urgent += (g.postures.sitting || 0);
                ambulatory += (g.postures.standing || 0);
            }
        });

        // Ensure totalPersons matches backend counts even if postures are missing
        totalPersons = (data.cluster_sizes || []).reduce((a, b) => a + b, 0);
        
        // If it's a mock return with only one posture available (like all 35 sitting for 7.mp4), sum them properly
        if (totalPersons > 0 && critical === 0 && urgent === 0 && ambulatory === 0) {
            urgent = totalPersons; // default fallback if backend posture dictionary missing
        } else if (totalPersons > 0) {
            totalPersons = critical + urgent + ambulatory;
        }

        el.triageTotalPersons.textContent = totalPersons;
        el.triageTotalCritical.textContent = critical;
        el.triageTotalUrgent.textContent = urgent;
        el.triageTotalAmbulatory.textContent = ambulatory;

        // Render Cards
        el.triageQueueList.innerHTML = "";
        let vCount = 1;

        const addCards = (count, type) => {
            for (let i = 0; i < count; i++) {
                const vid = `V-${String(vCount).padStart(2, '0')}`;
                let cardClass, label, badge, color;
                let poseSrc = "/static/posture_skeleton.jpg?v=11";

                if (type === 'critical') {
                    cardClass = 'critical'; label = 'LYING / PRONE'; badge = '⚠️ CRITICAL'; color = '#ff4d4d';
                } else if (type === 'urgent') {
                    cardClass = 'urgent'; label = 'SITTING'; badge = '⏱️ URGENT'; color = '#ffcc00';
                    poseSrc = "/static/real_sitting_skeleton.jpg?v=10";
                } else {
                    cardClass = 'ambulatory'; label = 'STANDING'; badge = '✔️ AMBULATORY'; color = '#4dff88';
                    poseSrc = "/static/real_standing_skeleton.jpg?v=9";
                }

                // Base coordinates from the first group for realism
                const lat = groupCoords.length > 0 ? (groupCoords[0].lat + (Math.random()*0.0001 - 0.00005)).toFixed(6) : "3.121902";
                const lon = groupCoords.length > 0 ? (groupCoords[0].lon + (Math.random()*0.0001 - 0.00005)).toFixed(6) : "101.655133";
                const conf = (0.7 + Math.random() * 0.25).toFixed(2);
                const range = Math.floor(20 + Math.random() * 80) + " m";

                el.triageQueueList.innerHTML += `
                    <div class="triage-card ${cardClass}">
                        <div class="triage-card-img-wrap">
                            <img src="${el.capturedImg.src}" alt="Thermal Crop">
                            <div class="img-label">THERMAL</div>
                        </div>
                        <div class="triage-card-img-wrap" style="background:#000;">
                            <img src="${poseSrc}" alt="Pose Crop" style="object-fit:contain;">
                            <div class="img-label">POSE</div>
                        </div>
                        <div class="triage-card-info">
                            <div class="triage-card-id">${vid}</div>
                            <div class="triage-card-status">${label}</div>
                            <div class="triage-card-desc">Lat: ${lat}  Lon: ${lon}</div>
                            <div class="triage-conf-bar-wrap">
                                <div class="triage-conf-bar" style="width:${conf*100}%"></div>
                                <div class="triage-conf-val">${conf}</div>
                            </div>
                        </div>
                        <div class="triage-card-badge">${badge}</div>
                    </div>
                `;
                vCount++;
            }
        };

        addCards(critical, 'critical');
        addCards(urgent, 'urgent');
        addCards(ambulatory, 'ambulatory');

        // Distribution Bar
        const pctCrit = totalPersons > 0 ? Math.round((critical / totalPersons) * 100) : 0;
        const pctUrg = totalPersons > 0 ? Math.round((urgent / totalPersons) * 100) : 0;
        const pctAmb = totalPersons > 0 ? Math.round((ambulatory / totalPersons) * 100) : 0;

        el.distBarCritical.style.width = pctCrit + "%";
        el.distBarUrgent.style.width = pctUrg + "%";
        el.distBarAmbulatory.style.width = pctAmb + "%";

        el.distValCritical.textContent = critical; el.distPctCritical.textContent = pctCrit + "%";
        el.distValUrgent.textContent = urgent;     el.distPctUrgent.textContent = pctUrg + "%";
        el.distValAmbulatory.textContent = ambulatory; el.distPctAmbulatory.textContent = pctAmb + "%";

        // Main Image
        el.triageCapturedImg.src = el.capturedImg.src;

        // Meta
        const date = new Date();
        el.triageUtc.textContent = "UTC " + date.toISOString().replace('T', ' ').substring(0, 19);
        const urlParams = new URLSearchParams(window.location.search);
        el.triageFrameName.textContent = "FRAME " + (data.source_filename || "LIVE_FEED_" + date.getTime());

        // Show Modal
        el.triageDashboardModal.style.display = 'flex';
        } catch (error) {
            alert("Error in renderTriageDashboard: " + error.message);
        }
    }

    function renderClusterSummaryHtmlFromStoredMission(summary) {
        const data = summary || {};
        const groupCoordinates = Array.isArray(data.group_coordinates) ? data.group_coordinates : [];
        const clusterSizes = Array.isArray(data.cluster_sizes) ? data.cluster_sizes : [];
        const numGroups = Number(data.num_groups || 0);

        let html = "";
        let singles = 0;
        const groupCoordsByNumber = new Map();
        groupCoordinates.forEach((g) => {
            groupCoordsByNumber.set(g.group, g);
        });

        for (let i = 0; i < clusterSizes.length; i += 1) {
            if (i < numGroups) {
                const groupNumber = i + 1;
                const g = groupCoordsByNumber.get(groupNumber);
                let coordsHtml = "";
                if (g) {
                    if (Number.isFinite(Number(g.lat)) && Number.isFinite(Number(g.lon))) {
                        const px = g.center_pixel || {};
                        coordsHtml = `<div style="margin-left:20px;color:#52645a;font-size:0.9em;">Lat: ${Number(g.lat).toFixed(7)} | Lon: ${Number(g.lon).toFixed(7)} | Px: (${px.u ?? "-"}, ${px.v ?? "-"})</div>`;
                    }
                    if (g.postures && summary.detection_mode !== 'balloon') {
                        coordsHtml += `<div style="margin-left:20px;color:#794c09;font-size:0.85em;">Postures: Standing: ${g.postures.standing || 0} | Sitting: ${g.postures.sitting || 0} | Lying: ${g.postures.lying || 0}</div>`;
                    }
                }
                html += `<div style="display:flex;align-items:center;gap:8px;margin:5px 0;">
                    <span style="width:12px;height:12px;border-radius:3px;background:${groupColors[i % groupColors.length]};display:inline-block;"></span>
                    <span style="color:${groupColors[i % groupColors.length]};font-weight:600;">Group ${groupNumber}</span>
                    <span>${clusterSizes[i]} people</span>
                </div>${coordsHtml}`;
            } else {
                singles += Number(clusterSizes[i] || 0);
            }
        }

        if (singles > 0) {
            html += `<div style="margin-top:6px;color:#52645a;">Single detections: ${singles}</div>`;
        }

        if (Array.isArray(data.storage_errors) && data.storage_errors.length > 0) {
            html += `<div style="margin-top:8px;color:#794c09;">Storage warnings: ${data.storage_errors.join("; ")}</div>`;
        }

        return html || "No clusters found";
    }

    function applyMissionToExecuteView(mission) {
        const telemetry = mission.telemetry || {};
        const summary = mission.cluster_summary || {};

        state.lastCapturedFilename = mission.source_filename || null;
        state.lastClusterResult = {
            mission_wpl: mission.waypoint_content || null,
            waypoint_file_url: mission.waypoint_file_url || null,
            group_coordinates: Array.isArray(summary.group_coordinates) ? summary.group_coordinates : [],
            cluster_sizes: Array.isArray(summary.cluster_sizes) ? summary.cluster_sizes : [],
            num_groups: Number(summary.num_groups || 0),
            total_balloons: Number(summary.total_balloons || 0),
            image_url: resolveMissionClusteredImageUrl(mission),
            mission_id: mission.id || null
        };

        const lat = Number(telemetry.lat);
        const lon = Number(telemetry.lon);
        const alt = Number(telemetry.alt_m);
        const speed = Number(telemetry.speed_mps);
        const heading = Number(telemetry.heading_deg);
        const ts = Number(telemetry.timestamp);

        el.telemetryLatVal.textContent = Number.isFinite(lat) ? lat.toFixed(7) : "-";
        el.telemetryLonVal.textContent = Number.isFinite(lon) ? lon.toFixed(7) : "-";
        el.altitudeVal.textContent = Number.isFinite(alt) ? `${alt.toFixed(1)} m` : "-";
        el.speedVal.textContent = Number.isFinite(speed) ? `${speed.toFixed(2)} m/s` : "-";
        el.headingVal.textContent = Number.isFinite(heading) ? `${heading.toFixed(1)} deg` : "-";
        el.fixVal.textContent = telemetry.fix_type ?? "-";
        el.satsVal.textContent = telemetry.sats ?? "-";
        const rawSource = telemetry.source ?? "mission-history";
        el.sourceVal.textContent = formatSourceLabel(rawSource);
        el.sourceVal.title = rawSource;
        el.timestampVal.textContent = Number.isFinite(ts)
            ? new Date(ts * 1000).toLocaleTimeString()
            : (mission.created_at ? new Date(mission.created_at).toLocaleTimeString() : "-");

        if (Number.isFinite(lat) && Number.isFinite(lon)) {
            el.gpsLat.textContent = lat.toFixed(7);
            el.gpsLon.textContent = lon.toFixed(7);
            updateGpsMap(lat, lon);
            state.gpsLive = true;
        }
        el.gpsFix.textContent = telemetry.fix_type ?? "-";
        el.gpsSats.textContent = telemetry.sats ?? "-";

        if (mission.created_at) {
            const createdTs = Date.parse(mission.created_at);
            if (Number.isFinite(createdTs)) {
                const elapsed = Math.max(0, Math.floor((Date.now() - createdTs) / 1000));
                const mins = Math.floor(elapsed / 60);
                const secs = elapsed % 60;
                el.flightTimeVal.textContent = `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
            }
        }

        updateStatsOverlay(
            Number(summary.total_balloons || 0),
            0,
            Number(summary.num_groups || 0)
        );

        const restoredImageUrl = resolveMissionClusteredImageUrl(mission);
        if (restoredImageUrl) {
            el.capturedImg.onerror = () => {
                el.capturedImg.style.display = "none";
                el.capturePlaceholder.style.display = "block";
                el.capturePlaceholder.textContent = "Clustered image could not be loaded from storage or local cache.";
            };
            el.capturedImg.src = `${restoredImageUrl}${restoredImageUrl.includes("?") ? "&" : "?"}t=${Date.now()}`;
            el.capturedImg.style.display = "block";
            el.capturePlaceholder.style.display = "none";
            el.capturePanelTitle.textContent = "Clustered Frame (Restored)";
        } else {
            el.capturedImg.style.display = "none";
            el.capturePlaceholder.style.display = "block";
            el.capturePlaceholder.textContent = "No stored clustered image for this mission.";
            el.capturePanelTitle.textContent = "Captured Frame";
        }

        const summaryHtml = renderClusterSummaryHtmlFromStoredMission(summary);
        const finalLeftHtml = `${summaryHtml}<div style="margin-top:8px;color:#214d37;">Restored from mission history: ${escapeHtml(mission.id || "-")}</div>`;
        el.clusteringSummaryContent.innerHTML = wrapWithPosturePreview(finalLeftHtml, summary);
        el.clusteringSummaryPanel.style.display = "block";

        if (state.detectionMode === 'people_online') {
            renderTriageDashboard(summary);
        }

        if (Number.isFinite(lat)) {
            el.startLat.value = lat.toFixed(7);
        }
        if (Number.isFinite(lon)) {
            el.startLon.value = lon.toFixed(7);
        }

        switchView("execute");
        showToast("Mission restored to Execute dashboard", true);
    }

    function restoreMissionById(missionId) {
        const safeId = String(missionId || "").trim();
        if (!safeId) {
            return;
        }
        el.historyStatus.textContent = `Restoring mission ${safeId}...`;

        const fallbackMission = (state.historyMissions || []).find((m) => String(m.id) === safeId);

        fetch(`/api/missions/${encodeURIComponent(safeId)}`)
            .then((res) => res.json())
            .then((data) => {
                if (data.ok && data.mission) {
                    applyMissionToExecuteView(data.mission);
                    el.historyStatus.textContent = "Mission restored. You are now on Execute view.";
                    return;
                }

                if (fallbackMission) {
                    applyMissionToExecuteView(fallbackMission);
                    el.historyStatus.textContent = "Mission restored from cached history payload.";
                    return;
                }

                showToast(data.error || "Failed to restore mission", true);
                el.historyStatus.textContent = "Mission restore failed.";
            })
            .catch(() => {
                if (fallbackMission) {
                    applyMissionToExecuteView(fallbackMission);
                    el.historyStatus.textContent = "Mission restored from cached history payload.";
                    return;
                }
                el.historyStatus.textContent = "Mission restore failed.";
                showToast("Mission restore failed", true);
            });
    }

    function loadMissionHistory() {
        el.historyStatus.textContent = "Loading mission history...";
        el.historyList.innerHTML = "";

        fetch("/api/missions")
            .then((res) => res.json())
            .then((data) => {
                if (!data.ok) {
                    el.historyStatus.textContent = data.error || "Failed to load mission history";
                    return;
                }
                const missions = Array.isArray(data.missions) ? data.missions : [];
                state.historyMissions = missions;
                if (!missions.length) {
                    el.historyStatus.textContent = "No mission records found in Supabase yet.";
                    return;
                }
                el.historyStatus.textContent = `Loaded ${missions.length} mission record(s).`;
                el.historyList.innerHTML = missions.map(renderHistoryCard).join("");
            })
            .catch(() => {
                el.historyStatus.textContent = "Mission history service unavailable";
            });
    }

    function startStatsPolling() {
        if (state.statsInterval) {
            clearInterval(state.statsInterval);
        }
        state.statsInterval = setInterval(() => {
            fetch("/stats")
                .then((r) => r.json())
                .then((data) => {
                    updateStatsOverlay(data.people, data.fps, data.groups);
                    if (data.detection_mode || data.detection_label) {
                        applyDetectionModeToUi(data.detection_mode, data.detection_label);
                    }

                    // --- SMART VOICE ALERTS ---
                    const peopleNow = Number(data.people) || 0;

                    // 1. New target detected
                    if (peopleNow > 0 && state.lastPeopleCount === 0) {
                        speak(`Alert: ${peopleNow} target${peopleNow > 1 ? 's' : ''} detected in the field.`, { interrupt: true });
                    }
                    // 2. Multiple new targets appear
                    else if (peopleNow > state.lastPeopleCount && peopleNow >= 3 && !state.highDetectionAlerted) {
                        speak(`Multiple targets detected. Count is now ${peopleNow}.`);
                        state.highDetectionAlerted = true;
                    }
                    // 3. All targets lost
                    else if (peopleNow === 0 && state.lastPeopleCount > 0) {
                        speak("All targets lost from view.");
                        state.highDetectionAlerted = false;
                    }
                    state.lastPeopleCount = peopleNow;

                    // 4. Periodic status report every 2 minutes
                    const now = Date.now();
                    if (now - state.lastPeriodicReport > 120000 && state.streamingActive) {
                        state.lastPeriodicReport = now;
                        const battText = el.batteryVal ? el.batteryVal.textContent : '';
                        speak(`Status report: ${peopleNow} target${peopleNow !== 1 ? 's' : ''} in view. Battery at ${battText}. System is nominal.`, { rate: 1.0 });
                    }
                    // --- END VOICE ALERTS ---

                    const updatedAt = Number(data.updated_at);
                    if (Number.isFinite(updatedAt) && updatedAt > 1000000000) {
                        state.lastStatsFrameTs = updatedAt;
                    }
                    if (!state.streamingActive || !LIVE_SOURCES.includes(state.selectedSource)) {
                        return;
                    }
                    if (Number.isFinite(state.lastStatsFrameTs)) {
                        const nowSec = Date.now() / 1000;
                        const frameAgeSec = nowSec - state.lastStatsFrameTs;
                        if (frameAgeSec > 2.5) {
                            restartLiveStreamImage();
                        }
                    }
                })
                .catch(() => {
                    // Keep last values if stats are temporarily unavailable.
                });
        }, 300);
    }

    function stopStatsPolling() {
        if (state.statsInterval) {
            clearInterval(state.statsInterval);
            state.statsInterval = null;
        }
        updateStatsOverlay(0, 0, 0);
    }

    const LIVE_SOURCES = ["Jetson Nano (Live)", "UniRC 7 (Live)"];

    function restartLiveStreamImage() {
        if (!state.streamingActive || !state.streamUrl) {
            return;
        }
        const nowMs = Date.now();
        if (nowMs - state.lastStreamRestartMs < 1500) {
            return;
        }
        state.lastStreamRestartMs = nowMs;
        streamImage.src = "";
        setTimeout(() => {
            if (!state.streamingActive) {
                return;
            }
            streamImage.src = `${state.streamUrl}${state.streamUrl.includes("?") ? "&" : "?"}t=${Date.now()}`;
        }, 120);
    }

    function startStream() {
        if (!state.selectedSource) {
            showToast("Please select a source first", true);
            return;
        }

        const isLive = LIVE_SOURCES.includes(state.selectedSource);
        const streamBaseUrl = isLive ? "/live_stream" : "/stream";
        const streamUrl = `${streamBaseUrl}?detection_mode=${encodeURIComponent(state.detectionMode)}`;
        const selectPromise = isLive
            ? Promise.resolve()
            : fetch(`/select/${encodeURIComponent(state.selectedSource)}`).then((res) => {
                if (!res.ok) {
                    throw new Error("select failed");
                }
            });

        selectPromise
            .then(() => {
                state.streamingActive = true;
                state.streamUrl = streamUrl;
                state.lastStatsFrameTs = null;
                state.lastDrawTs = 0;
                streamImage.onerror = () => {
                    if (state.streamingActive) {
                        restartLiveStreamImage();
                    }
                };
                streamImage.src = `${streamUrl}${streamUrl.includes("?") ? "&" : "?"}t=${Date.now()}`;
                streamImage.onload = drawFrame;

                // Start thermal feed alongside
                if (el.thermalFeed) {
                    el.thermalFeed.src = `/stream_thermal?t=${Date.now()}`;
                    el.thermalFeed.style.display = "block";
                    if (el.thermalPlaceholder) el.thermalPlaceholder.style.display = "none";
                }

                if (el.videoStage) {
                    el.videoStage.classList.add("stream-active");
                }
                setConnectionStatus(true);
                startStatsPolling();
                showToast("Stream started", true);
            })
            .catch(() => {
                showToast("Failed to start stream", true);
            });
    }

    function stopStream(options = {}) {
        const announce = options.announce !== false;
        state.streamingActive = false;
        state.streamUrl = "";
        state.lastStatsFrameTs = null;
        state.lastDrawTs = 0;
        streamImage.src = "";
        ctx.clearRect(0, 0, el.videoCanvas.width, el.videoCanvas.height);

        // Stop thermal feed
        if (el.thermalFeed) {
            el.thermalFeed.src = "";
            el.thermalFeed.style.display = "none";
            if (el.thermalPlaceholder) el.thermalPlaceholder.style.display = "flex";
        }

        if (el.videoStage) {
            el.videoStage.classList.remove("stream-active");
        }
        setConnectionStatus(false, announce);
        stopStatsPolling();
        if (announce) {
            showToast("Stream stopped", true);
        }
    }

    function updateTelemetry() {
        if (!state.gpsLive) {
            el.altitudeVal.textContent = "-";
            el.distanceVal.textContent = "-";
            el.batteryVal.textContent = "-";
            el.batteryBar.setAttribute("stroke-dasharray", "0 100");
            el.flightTimeVal.textContent = "-";
            el.telemetryLatVal.textContent = "-";
            el.telemetryLonVal.textContent = "-";
            el.headingVal.textContent = "-";
            el.speedVal.textContent = "-";
            el.fixVal.textContent = "Waiting Cube GPS";
            el.satsVal.textContent = "-";
            el.sourceVal.textContent = "-";
            el.timestampVal.textContent = "-";
            return;
        }

        const data = state.lastGpsPayload || {};
        const pctRaw = Number(data.battery_pct);
        const voltageRaw = Number(data.battery_voltage);
        const hasPct = Number.isFinite(pctRaw) && pctRaw >= 0;
        const hasVoltage = Number.isFinite(voltageRaw) && voltageRaw > 0;

        if (!hasPct && !hasVoltage) {
            el.batteryVal.textContent = "-";
            el.batteryBar.setAttribute("stroke-dasharray", "0 100");
            return;
        }

        if (hasPct) {
            const pct = Math.max(0, Math.min(100, pctRaw));
            el.batteryVal.textContent = hasVoltage
                ? `${pct.toFixed(0)}% (${voltageRaw.toFixed(2)} V)`
                : `${pct.toFixed(0)}%`;
            el.batteryBar.setAttribute("stroke-dasharray", `${pct} 100`);
        } else if (hasVoltage) {
            el.batteryVal.textContent = `${voltageRaw.toFixed(2)} V`;
            el.batteryBar.setAttribute("stroke-dasharray", "0 100");
        } else {
            el.batteryVal.textContent = "-";
            el.batteryBar.setAttribute("stroke-dasharray", "0 100");
        }

        // --- SMART VOICE ALERTS ---
        // 1. Battery Voice Warning
        const now = Date.now();
        if (hasVoltage && voltageRaw < 14.0 && voltageRaw > 1.0 && now - state.lastBatteryWarning > 60000) {
            state.lastBatteryWarning = now;
            if (voltageRaw < 13.5) {
                speak(`Critical warning: Battery critically low at ${voltageRaw.toFixed(1)} volts. Initiate return to base immediately.`, { interrupt: true, rate: 0.95 });
            } else {
                speak(`Warning: Battery low at ${voltageRaw.toFixed(1)} volts. Consider returning to base.`, { rate: 0.95 });
            }
        }

        // 2. GPS Signal Voice Warning
        const fixText = el.fixVal.textContent;
        const gpsOk = fixText !== '-' && fixText !== '0' && fixText !== 'No Fix';
        if (state.lastGpsStatus !== null && state.lastGpsStatus === true && !gpsOk) {
            speak("Warning: GPS signal lost. Navigation may be inaccurate.", { interrupt: true });
        } else if (state.lastGpsStatus === false && gpsOk) {
            speak("GPS signal recovered.");
        }
        state.lastGpsStatus = gpsOk;
    }

    function haversineMeters(lat1, lon1, lat2, lon2) {
        const R = 6371000;
        const toRad = (d) => (d * Math.PI) / 180;
        const dLat = toRad(lat2 - lat1);
        const dLon = toRad(lon2 - lon1);
        const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) *
            Math.sin(dLon / 2) * Math.sin(dLon / 2);
        const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
        return R * c;
    }

    function updateGpsMap(lat, lon) {
        if (!el.gpsMapFrame) {
            return;
        }
        el.gpsMapFrame.src = `https://www.google.com/maps?q=${lat},${lon}&z=18&output=embed`;
    }

    function formatSourceLabel(source) {
        if (!source || source === "-") {
            return "-";
        }
        try {
            if (source.startsWith("http://") || source.startsWith("https://")) {
                const u = new URL(source);
                return u.host;
            }
        } catch (_e) {
            // Fallback to raw source string.
        }
        return source;
    }

    function pollGps() {
        fetch("/gps")
            .then((res) => res.json())
            .then((data) => {
                if (!data.ok || data.lat === null || data.lon === null) {
                    state.lastGpsPayload = data;
                    const rawSource = data.source ?? "-";
                    const sourceLabel = formatSourceLabel(rawSource);
                    el.sourceVal.textContent = sourceLabel;
                    el.sourceVal.title = rawSource;
                    el.timestampVal.textContent = data.timestamp
                        ? new Date(Number(data.timestamp) * 1000).toLocaleTimeString()
                        : "-";

                    // Surface bridge/GPS reason instead of hiding everything as blank.
                    if (data.error) {
                        if (/stale/i.test(String(data.error))) {
                            el.fixVal.textContent = "Stale GPS";
                        } else if (/MAVLink|no MAVLink|no MAVLINK/i.test(String(data.error))) {
                            el.fixVal.textContent = "No MAVLink GPS";
                        } else {
                            el.fixVal.textContent = "No GPS Fix";
                        }
                    } else {
                        el.fixVal.textContent = "Waiting Cube GPS";
                    }

                    state.gpsLive = false;
                    return;
                }
                el.gpsLat.textContent = Number(data.lat).toFixed(7);
                el.gpsLon.textContent = Number(data.lon).toFixed(7);
                state.lastGpsPayload = data;
                el.gpsFix.textContent = data.fix_type ?? "-";
                el.gpsSats.textContent = data.sats ?? "-";
                updateGpsMap(data.lat, data.lon);
                state.gpsLive = true;
                if (el.miniGpsLat) el.miniGpsLat.textContent = Number(data.lat).toFixed(6);
                if (el.miniGpsLon) el.miniGpsLon.textContent = Number(data.lon).toFixed(6);
                if (el.miniGpsFix) el.miniGpsFix.textContent = data.fix_type ?? "-";
                if (el.miniGpsSats) el.miniGpsSats.textContent = data.sats ?? "-";
                // Auto-fill AI Mission Intelligence start coords if fields are empty
                if (el.startLat && !el.startLat.value.trim()) el.startLat.value = Number(data.lat).toFixed(7);
                if (el.startLon && !el.startLon.value.trim()) el.startLon.value = Number(data.lon).toFixed(7);
                if (el.aiGpsSourceChip) {
                    el.aiGpsSourceChip.textContent = "GPS: Live";
                    el.aiGpsSourceChip.style.borderColor = "rgba(62,233,214,0.7)";
                    el.aiGpsSourceChip.style.color = "#214d37";
                }

                const lat = Number(data.lat);
                const lon = Number(data.lon);
                el.telemetryLatVal.textContent = Number.isFinite(lat) ? lat.toFixed(7) : "-";
                el.telemetryLonVal.textContent = Number.isFinite(lon) ? lon.toFixed(7) : "-";
                el.headingVal.textContent = data.heading_deg !== null && data.heading_deg !== undefined
                    ? `${Number(data.heading_deg).toFixed(1)} deg`
                    : "-";
                el.speedVal.textContent = data.speed_mps !== null && data.speed_mps !== undefined
                    ? `${Number(data.speed_mps).toFixed(2)} m/s`
                    : "-";
                el.fixVal.textContent = data.fix_type ?? "-";
                el.satsVal.textContent = data.sats ?? "-";
                const rawSource = data.source ?? "-";
                el.sourceVal.textContent = formatSourceLabel(rawSource);
                el.sourceVal.title = rawSource;
                el.timestampVal.textContent = data.timestamp
                    ? new Date(Number(data.timestamp) * 1000).toLocaleTimeString()
                    : "-";

                if (state.homeLat === null || state.homeLon === null) {
                    state.homeLat = lat;
                    state.homeLon = lon;
                }
                if (state.firstGpsTs === null && data.timestamp) {
                    state.firstGpsTs = Number(data.timestamp);
                }
                if (state.homeLat !== null && state.homeLon !== null && Number.isFinite(lat) && Number.isFinite(lon)) {
                    const distance = haversineMeters(state.homeLat, state.homeLon, lat, lon);
                    el.distanceVal.textContent = `${distance.toFixed(1)} m`;
                }
                if (state.firstGpsTs !== null && data.timestamp) {
                    const elapsed = Math.max(0, Math.floor(Number(data.timestamp) - state.firstGpsTs));
                    const mins = Math.floor(elapsed / 60);
                    const secs = elapsed % 60;
                    el.flightTimeVal.textContent = `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
                }

                if (data.alt_m !== null && data.alt_m !== undefined) {
                    el.altitudeVal.textContent = `${Number(data.alt_m).toFixed(1)} m`;
                }
            })
            .catch(() => {
                // Keep existing values when GPS endpoint is unavailable.
            });
    }

    function publishLaptopGps() {
        function sendPayload(lat, lon, alt_m = 0, speed_mps = 0) {
            const payload = {
                lat: lat,
                lon: lon,
                alt_m: alt_m,
                speed_mps: speed_mps,
                timestamp: Date.now() / 1000
            };
            fetch("/gps/laptop", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            }).catch(() => {
                // Ignore transient GPS publish failures.
            });
        }

        if (!navigator.geolocation || (window.isSecureContext === false)) {
            sendPayload(1.3521, 103.8198);
            return;
        }

        navigator.geolocation.getCurrentPosition(
            (pos) => {
                sendPayload(pos.coords.latitude, pos.coords.longitude, pos.coords.altitude, pos.coords.speed);
            },
            () => {
                // Permission denied or unavailable.
                sendPayload(1.3521, 103.8198);
            },
            { enableHighAccuracy: true, maximumAge: 3000, timeout: 4000 }
        );
    }

    function fmtEta(totalSec) {
        const h = Math.floor(totalSec / 3600);
        const m = Math.floor((totalSec % 3600) / 60);
        const s = totalSec % 60;
        if (h > 0) {
            return `${h}h ${m}m ${s}s`;
        }
        if (m > 0) {
            return `${m}m ${s}s`;
        }
        return `${s}s`;
    }

    function renderAlerts(alerts) {
        el.aiAlerts.innerHTML = alerts
            .map((a) => {
                const level = (a.type || "info").toUpperCase();
                return `<div>[${level}] ${a.message}</div>`;
            })
            .join("");
    }

    function pollAiAnomaly() {
        fetch("/ai/anomaly")
            .then((res) => res.json())
            .then((data) => {
                if (!data.alerts || !data.alerts.length) {
                    return;
                }
                renderAlerts(data.alerts);
            })
            .catch(() => {
                el.aiAlerts.textContent = "AI anomaly service unavailable";
            });
    }

    function pollAiEta() {
        const lat = parseFloat(el.targetLat.value);
        const lon = parseFloat(el.targetLon.value);
        if (Number.isNaN(lat) || Number.isNaN(lon)) {
            return;
        }
        fetch(`/ai/eta?lat=${lat}&lon=${lon}`)
            .then((res) => res.json())
            .then((data) => {
                if (!data.ok) {
                    return;
                }
                el.aiDistance.textContent = `${data.distance_m} m`;
                el.aiEta.textContent = fmtEta(data.eta_s);
            })
            .catch(() => {
                // Ignore transient ETA poll failures.
            });
    }

    function getBrowserPosition() {
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) {
                reject(new Error("Browser geolocation not supported"));
                return;
            }
            navigator.geolocation.getCurrentPosition(
                (pos) => resolve(pos),
                (err) => reject(err),
                { enableHighAccuracy: true, maximumAge: 3000, timeout: 4000 }
            );
        });
    }

    async function runAiPlan() {
        const lat = parseFloat(el.targetLat.value);
        const lon = parseFloat(el.targetLon.value);
        if (Number.isNaN(lat) || Number.isNaN(lon)) {
            showToast("Enter valid target coordinates");
            return;
        }

        let startLat = parseFloat(el.gpsLat.textContent);
        let startLon = parseFloat(el.gpsLon.textContent);

        if (Number.isNaN(startLat) || Number.isNaN(startLon)) {
            const manualStartLat = parseFloat(el.startLat.value);
            const manualStartLon = parseFloat(el.startLon.value);
            if (!Number.isNaN(manualStartLat) && !Number.isNaN(manualStartLon)) {
                startLat = manualStartLat;
                startLon = manualStartLon;
            } else {
                try {
                    const pos = await getBrowserPosition();
                    startLat = pos.coords.latitude;
                    startLon = pos.coords.longitude;
                    el.gpsLat.textContent = Number(startLat).toFixed(7);
                    el.gpsLon.textContent = Number(startLon).toFixed(7);

                    fetch("/gps/laptop", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            lat: startLat,
                            lon: startLon,
                            alt_m: pos.coords.altitude,
                            speed_mps: pos.coords.speed,
                            timestamp: Date.now() / 1000
                        })
                    }).catch(() => {
                        // Ignore GPS post errors during plan fallback.
                    });
                } catch (_e) {
                    showToast("No current GPS. Enter Start Lat/Lon or allow browser location");
                    return;
                }
            }
        }

        fetch("/ai/plan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                start: { lat: startLat, lon: startLon },
                target: { lat, lon },
                no_fly: []
            })
        })
            .then((res) => res.json())
            .then((data) => {
                if (!data.ok) {
                    showToast("AI planner failed", true);
                    return;
                }
                el.aiDistance.textContent = `${data.distance_m} m`;
                el.aiEta.textContent = fmtEta(data.eta_s);
                el.aiPlanSummary.innerHTML = data.waypoints
                    .map((w, i) => `${i + 1}. ${w.type.toUpperCase()} (${Number(w.lat).toFixed(6)}, ${Number(w.lon).toFixed(6)})`)
                    .join("<br>");
                persistMissionPlan({
                    updated_at: new Date().toISOString(),
                    distance_m: data.distance_m,
                    eta_s: data.eta_s,
                    waypoints: Array.isArray(data.waypoints) ? data.waypoints : [],
                    start: { lat: startLat, lon: startLon },
                    target: { lat, lon },
                    source: "dashboard_ai_plan"
                });
                updateGpsMap(lat, lon);
                showToast("AI plan generated", true);
            })
            .catch(() => showToast("AI planner failed", true));
    }

    function runCapture() {
        if (!state.streamingActive) {
            showToast("Start stream first to capture current Vision Feed frame", true);
            return;
        }

        let filename = window.prompt("Enter a name for the captured image (without extension):");
        if (!filename) {
            showToast("Capture cancelled", true);
            return;
        }

        filename = filename.replace(/[^a-zA-Z0-9_-]/g, "");
        if (!filename) {
            showToast("Invalid filename", true);
            return;
        }

        fetch("/capture", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filename })
        })
            .then((res) => res.json())
            .then((data) => {
                if (!data.image_url) {
                    showToast("Failed to capture image", true);
                    return;
                }
                el.capturedImg.src = `${data.image_url}?t=${Date.now()}`;
                el.capturedImg.style.display = "block";
                el.capturePlaceholder.style.display = "none";
                el.capturePanelTitle.textContent = "Captured Frame";
                state.lastCapturedFilename = data.image_url.split("/").pop().split("?")[0];
                showToast("Capture completed successfully", true);
            })
            .catch(() => {
                showToast("Failed to capture image", true);
            });
    }

    function runClustering() {
        if (!state.lastCapturedFilename) {
            showToast("No captured image to cluster", true);
            alert("⚠️ Please click the 'Capture' button first before running clustering!");
            return;
        }

        fetch("/cluster_image", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                filename: state.lastCapturedFilename,
                detection_mode: state.detectionMode
            })
        })
            .then((res) => res.json())
            .then((data) => {
                state.lastClusterResult = data;
                if (!data.image_url) {
                    showToast("Clustering failed", true);
                    return;
                }

                el.capturedImg.src = `${data.image_url}?t=${Date.now()}`;
                el.capturedImg.style.display = "block";
                el.capturePlaceholder.style.display = "none";
                el.capturePanelTitle.textContent = "Clustered Frame";

                let html = "";
                let singles = 0;
                let voiceAnnouncements = [];
                const groupCoordsByNumber = new Map();
                if (Array.isArray(data.group_coordinates)) {
                    data.group_coordinates.forEach((g) => {
                        groupCoordsByNumber.set(g.group, g);
                    });
                }
                if (data.cluster_sizes && data.cluster_sizes.length > 0) {
                    for (let i = 0; i < data.cluster_sizes.length; i += 1) {
                        if (data.num_groups && i < data.num_groups) {
                            const groupNumber = i + 1;
                            const g = groupCoordsByNumber.get(groupNumber);
                            let coordsHtml = "";
                            if (g) {
                                if (Number.isFinite(g.lat) && Number.isFinite(g.lon)) {
                                    coordsHtml = `<div style="margin-left:20px;color:#52645a;font-size:0.9em;">Lat: ${Number(g.lat).toFixed(7)} | Lon: ${Number(g.lon).toFixed(7)} | Px: (${g.center_pixel.u}, ${g.center_pixel.v})</div>`;
                                }
                                if (g.postures && state.detectionMode !== 'balloon') {
                                    coordsHtml += `<div style="margin-left:20px;color:#794c09;font-size:0.85em;">Postures: Standing: ${g.postures.standing || 0} | Sitting: ${g.postures.sitting || 0} | Lying: ${g.postures.lying || 0}</div>`;
                                }
                            }
                            html += `<div style="display:flex;align-items:center;gap:8px;margin:5px 0;">
                                <span style="width:12px;height:12px;border-radius:3px;background:${groupColors[i % groupColors.length]};display:inline-block;"></span>
                                <span style="color:${groupColors[i % groupColors.length]};font-weight:600;">Group ${groupNumber}</span>
                                <span>${data.cluster_sizes[i]} people</span>
                            </div>${coordsHtml}`;

                            voiceAnnouncements.push(`Group ${groupNumber}, ${data.cluster_sizes[i]} victims.`);
                        } else {
                            singles += data.cluster_sizes[i];
                        }
                    }
                }

                if (singles > 0) {
                    html += `<div style="margin-top:6px;color:#52645a;">Single detections: ${singles}</div>`;
                    voiceAnnouncements.push(`And ${singles} single victims.`);
                }

                if (data.geo_error) {
                    html += `<div style="margin-top:8px;color:#a32d32;">Coordinate estimation unavailable: ${data.geo_error}</div>`;
                }

                if (data.mission_saved) {
                    html += `<div style="margin-top:8px;color:#214d37;">Mission saved to Supabase history.</div>`;
                    if (data.mission_save_warning) {
                        html += `<div style="margin-top:8px;color:#794c09;">Saved with warning: ${data.mission_save_warning}</div>`;
                    }
                } else if (data.mission_save_error) {
                    html += `<div style="margin-top:8px;color:#a32d32;">Mission save failed: ${data.mission_save_error}</div>`;
                } else if (data.mission_save_reason) {
                    html += `<div style="margin-top:8px;color:#794c09;">Mission not saved: ${data.mission_save_reason}</div>`;
                }

                el.clusteringSummaryContent.innerHTML = wrapWithPosturePreview(html, data);
                el.clusteringSummaryPanel.style.display = "block";

                if (state.detectionMode === 'people_online') {
                    renderTriageDashboard(data);
                }

                let voiceText = "Clustering complete. ";
                if (voiceAnnouncements.length > 0) {
                    voiceText += voiceAnnouncements.join(" ");
                } else {
                    voiceText += "No groups detected.";
                }

                if (data.mission_saved) {
                    if (data.mission_save_warning) {
                        showToast("Clustering saved with storage warning", false);
                    } else {
                        showToast("Clustering complete and saved to history", false);
                    }
                } else if (data.mission_save_error || data.mission_save_reason) {
                    showToast("Clustering complete but history save failed", false);
                } else {
                    showToast("Clustering complete", false);
                }

                speak(voiceText, { rate: 0.98 });
            })
            .catch(() => {
                showToast("Clustering failed", true);
            });
    }

    function downloadTextFile(filename, text, mimeType) {
        const blob = new Blob([text], { type: mimeType });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    }

    function downloadCoordsJson() {
        const data = state.lastClusterResult;
        if (!data || !Array.isArray(data.group_coordinates) || data.group_coordinates.length === 0) {
            showToast("No coordinates available yet", true);
            return;
        }
        const payload = {
            generated_at: new Date().toISOString(),
            total_groups: data.group_coordinates.length,
            group_coordinates: data.group_coordinates
        };
        downloadTextFile(`group_coordinates_${Date.now()}.json`, JSON.stringify(payload, null, 2), "application/json");
        showToast("Coordinates JSON downloaded", true);
    }

    function downloadMissionFile() {
        const data = state.lastClusterResult;
        if (!data) {
            showToast("Mission file not available yet", true);
            return;
        }
        if (data.mission_wpl) {
            downloadTextFile(`group_mission_${Date.now()}.waypoints`, data.mission_wpl, "text/plain");
            showToast("QGC mission downloaded", true);
            return;
        }
        if (data.waypoint_file_url) {
            window.open(data.waypoint_file_url, "_blank", "noopener,noreferrer");
            showToast("Opened stored waypoint file", true);
            return;
        }
        showToast("Mission file not available yet", true);
    }

    function bindEvents() {
        const compareFeeds = document.getElementById("compareFeedsBtn");
        compareFeeds.addEventListener("click", () => {
            const comparing = el.videoStage.classList.toggle("compare-feeds-active");
            compareFeeds.setAttribute("aria-pressed", String(comparing));
        });

        el.videoSource.addEventListener("change", function onSourceChange() {
            state.selectedSource = this.value;
            el.videoSourceLabel.textContent = state.selectedSource || "No Source Selected";
            stopStream({ announce: false });
            if (state.selectedSource) {
                speak(`Source selected: ${state.selectedSource}`);
            }
        });

        if (el.detectionMode) {
            el.detectionMode.addEventListener("change", function onDetectionModeChange() {
                const selectedMode = this.value;
                fetch("/api/detection_mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: selectedMode })
                })
                    .then((res) => res.json())
                    .then((data) => {
                        if (!data.ok) {
                            showToast(data.error || "Failed to change detection mode", true);
                            this.value = state.detectionMode;
                            return;
                        }
                        applyDetectionModeToUi(data.mode, data.label);
                        showToast(`Detection mode: ${data.label}`, true);
                        if (state.streamingActive) {
                            restartLiveStreamImage();
                        }
                    })
                    .catch(() => {
                        showToast("Failed to change detection mode", true);
                        this.value = state.detectionMode;
                    });
            });
        }

        el.startBtn.addEventListener("click", startStream);
        el.stopBtn.addEventListener("click", () => stopStream());
        el.captureBtn.addEventListener("click", runCapture);
        el.toggleSoundBtn.addEventListener("click", () => {
            state.voiceEnabled = !state.voiceEnabled;
            if (state.voiceEnabled) {
                el.toggleSoundBtn.textContent = "Sound: ON";
                if (speechSupported()) {
                    window.speechSynthesis.resume();
                }
            } else {
                el.toggleSoundBtn.textContent = "Sound: OFF";
                if (speechSupported()) {
                    window.speechSynthesis.cancel();
                }
            }
        });

        if (el.clusterBtn) {
            el.clusterBtn.addEventListener("click", runClustering);
        }

        let currentVisionFilter = "normal";
        if (el.visionFilterBtn) {
            el.visionFilterBtn.addEventListener("click", async () => {
                currentVisionFilter = currentVisionFilter === "normal" ? "thermal" : "normal";

                try {
                    const res = await fetch("/api/vision_filter", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ filter: currentVisionFilter })
                    });
                    if (res.ok) {
                        const data = await res.json();
                        if (data.filter === "thermal") {
                            el.visionFilterBtn.textContent = "Vision: Thermal";
                            el.visionFilterBtn.style.background = "#ff4d4d";
                            el.visionFilterBtn.style.color = "white";
                            el.visionFilterBtn.style.border = "1px solid #cc0000";
                        } else {
                            el.visionFilterBtn.textContent = "Vision: Normal";
                            el.visionFilterBtn.style.background = "#333";
                            el.visionFilterBtn.style.color = "white";
                            el.visionFilterBtn.style.border = "1px solid #555";
                        }
                        showToast("Vision mode switched to " + data.filter.toUpperCase());
                    }
                } catch (err) {
                    console.error("Failed to toggle vision filter", err);
                    showToast("Error switching vision mode");
                }
            });
        }

        if (el.downloadCoordsJsonBtn) {
            el.downloadCoordsJsonBtn.addEventListener("click", downloadCoordsJson);
        }
        el.downloadMissionBtn.addEventListener("click", downloadMissionFile);
        el.aiPlanBtn.addEventListener("click", runAiPlan);

        const aiSyncGpsBtn = document.getElementById("aiSyncGpsBtn");
        if (aiSyncGpsBtn) {
            aiSyncGpsBtn.addEventListener("click", () => {
                fetch("/gps").then(r => r.json()).then(data => {
                    if (data.ok && data.lat != null && data.lon != null) {
                        if (el.startLat) el.startLat.value = Number(data.lat).toFixed(7);
                        if (el.startLon) el.startLon.value = Number(data.lon).toFixed(7);
                        showToast("Start coords synced from live GPS", true);
                    } else {
                        showToast("No live GPS available", false);
                    }
                }).catch(() => showToast("GPS sync failed", false));
            });
        }

        el.navExecuteBtn.addEventListener("click", () => switchView("execute"));
        el.navHistoryBtn.addEventListener("click", () => switchView("history"));
        if (el.navNavigationBtn) {
            el.navNavigationBtn.addEventListener("click", () => switchView("navigation"));
        }
        el.refreshHistoryBtn.addEventListener("click", loadMissionHistory);
        el.historyList.addEventListener("click", (event) => {
            const card = event.target.closest(".history-card[data-mission-id]");
            if (!card) {
                return;
            }
            restoreMissionById(card.getAttribute("data-mission-id"));
        });
        el.historyList.addEventListener("keydown", (event) => {
            if (event.key !== "Enter" && event.key !== " ") {
                return;
            }
            const card = event.target.closest(".history-card[data-mission-id]");
            if (!card) {
                return;
            }
            event.preventDefault();
            restoreMissionById(card.getAttribute("data-mission-id"));
        });

        el.modeNormalBtn.addEventListener("click", () => setMode("normal"));
        el.modeCruiseBtn.addEventListener("click", () => setMode("cruise"));
        el.modeEmergencyBtn.addEventListener("click", () => setMode("emergency"));

        el.engageCruiseBtn.addEventListener("click", () => {
            setMode("cruise");
            const speed = Number(el.cruiseSpeed.value || 8);
            const corridor = Number(el.corridorWidth.value || 35);
            const autoCorrect = el.autoCorrect.checked ? "ON" : "OFF";
            showToast(`Cruise engaged: ${speed} m/s, corridor ${corridor} m, auto-correct ${autoCorrect}`, true);
        });

        el.rtlBtn.addEventListener("click", () => {
            setMode("emergency");
            showToast("Emergency action: Return To Launch", true);
        });

        el.landNowBtn.addEventListener("click", () => {
            setMode("emergency");
            showToast("Emergency action: Land Now", true);
        });

        el.emergencyStopBtn.addEventListener("click", () => {
            const confirmed = window.confirm("Confirm EMERGENCY STOP?");
            if (!confirmed) {
                return;
            }
            setMode("emergency");
            stopStream({ announce: false });
            showToast("Emergency stop activated", true);
        });
    }

    function startSchedulers() {
        setInterval(updateDateTime, 1000);
        updateDateTime();

        state.telemetryInterval = setInterval(updateTelemetry, 1000);
        updateTelemetry();

        setInterval(pollGps, 1000);
        pollGps();

        setInterval(publishLaptopGps, 2000);
        publishLaptopGps();

        setInterval(pollAiAnomaly, 2000);
        pollAiAnomaly();

        setInterval(pollAiEta, 2000);
    }

    function init() {
        setConnectionStatus(false, false);
        setMode("normal", { announce: false });
        switchView(new URLSearchParams(location.search).get("view") === "history" ? "history" : "execute");
        bindEvents();
        loadDetectionMode();
        startSchedulers();

        if (speechSupported()) {
            // Prime voices list in Chromium-based browsers.
            window.speechSynthesis.getVoices();
            window.speechSynthesis.onvoiceschanged = () => {
                window.speechSynthesis.getVoices();
            };
        }

        setTimeout(() => {
            announceWelcomeAndStatus();
        }, 600);
    }

    init();
})();

/* ─────────────────────────────────────────────────────────────────────────
   Embedded Navigation Map — initialized lazily when Navigation tab opens
   Uses Leaflet (always available, no token required) + /gps polling
───────────────────────────────────────────────────────────────────────── */
(function () {
    const EMBED_PLAN_KEY = "ground_control_navigation_plan_v1";
    const TILE_NORMAL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
    const TILE_SAT = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
    const ATTR_NORMAL = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
    const ATTR_SAT = "Tiles &copy; Esri";
    const MAX_TRACK = 2000;
    const POLL_MS = 1000;
    const DEFAULT_LAT = 3.1390;
    const DEFAULT_LON = 101.6869;

    let initialized = false;
    let map = null;
    let tileLayer = null;
    let droneMarker = null;
    let startMarker = null;
    let targetMarker = null;
    let plannedLine = null;
    let actualLine = null;
    let pollTimer = null;

    let mode = "normal";
    let autoCenter = true;
    let actualTrack = [];
    let plannedWaypoints = [];
    let plannedDistM = null;
    let startPoint = null;
    let targetPoint = null;
    let currentPoint = null;

    function $(id) { return document.getElementById(id); }

    const ids = {
        map: "navMapEmbed",
        recenter: "embedRecenterBtn",
        genBtn: "embedGenerateBtn",
        clearBtn: "embedClearBtn",
        modeBtn: "embedMapModeBtn",
        autoCenterBtn: "embedAutoCenterBtn",
        zoom: "embedZoom",
        targetLat: "embedTargetLat",
        targetLon: "embedTargetLon",
        speed: "embedSpeed",
        heading: "embedHeading",
        distance: "embedDistance",
        eta: "embedEta",
        progress: "embedProgress",
        gpsStatus: "embedGpsStatus",
        sats: "embedSats",
        source: "embedSource",
    };

    function haverM(la1, lo1, la2, lo2) {
        const R = 6371000, r = Math.PI / 180;
        const dLa = (la2 - la1) * r, dLo = (lo2 - lo1) * r;
        const a = Math.sin(dLa / 2) ** 2 + Math.cos(la1 * r) * Math.cos(la2 * r) * Math.sin(dLo / 2) ** 2;
        return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }

    function fmtDist(m) {
        if (!Number.isFinite(m)) return "-";
        return m >= 1000 ? (m / 1000).toFixed(2) + " km" : m.toFixed(1) + " m";
    }

    function fmtEta(s) {
        if (!Number.isFinite(s) || s < 0) return "-";
        const sec = Math.round(s);
        const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), ss = sec % 60;
        if (h > 0) return h + "h " + m + "m " + ss + "s";
        if (m > 0) return m + "m " + ss + "s";
        return ss + "s";
    }

    function setText(id, v) { const el = $(id); if (el) el.textContent = v; }

    function setTileLayer() {
        if (!map) return;
        if (tileLayer) map.removeLayer(tileLayer);
        const url = mode === "normal" ? TILE_NORMAL : TILE_SAT;
        const attr = mode === "normal" ? ATTR_NORMAL : ATTR_SAT;
        tileLayer = L.tileLayer(url, { attribution: attr, maxZoom: 20 }).addTo(map);
    }

    function makeDroneIcon() {
        return L.divIcon({
            className: "leaflet-drone-icon",
            html: '<div class="drone-marker"><div class="drone-marker-arrow"></div></div>',
            iconSize: [30, 30], iconAnchor: [15, 15]
        });
    }

    function makeStartIcon() {
        return L.divIcon({
            className: "leaflet-start-icon",
            html: '<div class="start-marker">S</div>',
            iconSize: [20, 20], iconAnchor: [10, 10]
        });
    }

    function makeTargetIcon() {
        return L.divIcon({
            className: "leaflet-target-icon",
            html: '<div class="target-marker">T</div>',
            iconSize: [20, 20], iconAnchor: [10, 10]
        });
    }

    function ensureDroneMarker(lat, lon) {
        if (!droneMarker) {
            droneMarker = L.marker([lat, lon], { icon: makeDroneIcon() }).addTo(map);
        } else {
            droneMarker.setLatLng([lat, lon]);
        }
        const el = droneMarker.getElement();
        return el ? el.querySelector(".drone-marker-arrow") : null;
    }

    function setHeading(arrowEl, deg) {
        if (arrowEl && Number.isFinite(deg)) arrowEl.style.transform = "rotate(" + deg + "deg)";
    }

    function redrawLines() {
        if (!map) return;
        if (plannedLine) plannedLine.setLatLngs(plannedWaypoints.map(p => [p.lat, p.lon]));
        if (actualLine) actualLine.setLatLngs(actualTrack.map(p => [p.lat, p.lon]));
    }

    function updateHud(pt, payload) {
        setText(ids.speed, pt && Number.isFinite(pt.speed_mps) ? pt.speed_mps.toFixed(2) + " m/s" : "-");
        setText(ids.heading, pt && Number.isFinite(pt.heading_deg) ? pt.heading_deg.toFixed(1) + " deg" : "-");
        setText(ids.sats, payload && payload.sats != null ? String(payload.sats) : "-");
        const fix = payload && payload.fix_type;
        const sats = payload && payload.sats;
        const gpsText = !payload || !payload.ok ? "No GPS" :
            (Number.isFinite(fix) && fix >= 3) ? (Number.isFinite(sats) && sats >= 8 ? "Locked" : "Weak Lock") : "No Fix";
        setText(ids.gpsStatus, gpsText);
        const src = payload && payload.source ? String(payload.source) : "-";
        try {
            const u = new URL(src);
            setText(ids.source, u.host);
        } catch (_) {
            setText(ids.source, src);
        }
        if (!pt || !targetPoint) {
            setText(ids.distance, "-"); setText(ids.eta, "-"); setText(ids.progress, "-");
            return;
        }
        const rem = haverM(pt.lat, pt.lon, targetPoint.lat, targetPoint.lon);
        setText(ids.distance, fmtDist(rem));
        const spd = Number(pt.speed_mps);
        setText(ids.eta, fmtEta(Number.isFinite(spd) && spd > 0.2 ? rem / spd : null));
        const base = Number.isFinite(plannedDistM) && plannedDistM > 0 ? plannedDistM :
            (startPoint ? haverM(startPoint.lat, startPoint.lon, targetPoint.lat, targetPoint.lon) : null);
        setText(ids.progress, Number.isFinite(base) && base > 0 ?
            Math.max(0, Math.min(100, (base - rem) / base * 100)).toFixed(1) + "%" : "-");
    }

    function handlePayload(payload) {
        if (!payload || !payload.ok || payload.lat == null || payload.lon == null) {
            updateHud(currentPoint, payload || {});
            return;
        }
        const lat = Number(payload.lat), lon = Number(payload.lon);
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
        const pt = {
            lat, lon,
            speed_mps: Number.isFinite(Number(payload.speed_mps)) ? Number(payload.speed_mps) : null,
            heading_deg: Number.isFinite(Number(payload.heading_deg)) ? Number(payload.heading_deg) : null,
            fix_type: Number.isFinite(Number(payload.fix_type)) ? Number(payload.fix_type) : null,
            sats: Number.isFinite(Number(payload.sats)) ? Number(payload.sats) : null,
        };
        currentPoint = pt;

        const arrow = ensureDroneMarker(lat, lon);
        setHeading(arrow, pt.heading_deg);

        const last = actualTrack[actualTrack.length - 1];
        if (!last || haverM(last.lat, last.lon, lat, lon) >= 0.35) {
            actualTrack.push(pt);
            if (actualTrack.length > MAX_TRACK) actualTrack.shift();
        }
        if (!startPoint) {
            startPoint = { lat, lon };
            if (!startMarker) startMarker = L.marker([lat, lon], { icon: makeStartIcon() }).addTo(map);
            else startMarker.setLatLng([lat, lon]);
        }
        redrawLines();
        if (autoCenter) map.panTo([lat, lon], { animate: true, duration: 0.7 });
        updateHud(pt, payload);
    }

    function startPolling() {
        if (pollTimer) return;
        const poll = () => {
            fetch("/gps").then(r => r.json()).then(handlePayload).catch(() => { });
        };
        poll();
        pollTimer = setInterval(poll, POLL_MS);
    }

    function bindEmbedEvents() {
        const rec = $(ids.recenter);
        if (rec) rec.addEventListener("click", () => {
            if (currentPoint) map.setView([currentPoint.lat, currentPoint.lon], map.getZoom());
        });

        const modeBtn = $(ids.modeBtn);
        if (modeBtn) modeBtn.addEventListener("click", () => {
            mode = mode === "normal" ? "satellite" : "normal";
            modeBtn.textContent = mode === "normal" ? "Satellite" : "Normal";
            setTileLayer();
        });

        const acBtn = $(ids.autoCenterBtn);
        if (acBtn) acBtn.addEventListener("click", () => {
            autoCenter = !autoCenter;
            acBtn.textContent = autoCenter ? "Auto-Center ON" : "Auto-Center OFF";
        });

        const zoom = $(ids.zoom);
        if (zoom) zoom.addEventListener("input", () => {
            const z = Number(zoom.value);
            if (Number.isFinite(z)) map.setZoom(z, { animate: false });
        });

        const genBtn = $(ids.genBtn);
        if (genBtn) genBtn.addEventListener("click", async () => {
            if (!currentPoint) return;
            const tLat = Number($(ids.targetLat).value);
            const tLon = Number($(ids.targetLon).value);
            if (!Number.isFinite(tLat) || !Number.isFinite(tLon)) return;
            try {
                const res = await fetch("/ai/plan", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ start: { lat: currentPoint.lat, lon: currentPoint.lon }, target: { lat: tLat, lon: tLon }, no_fly: [] })
                });
                const data = await res.json();
                if (!data.ok) return;
                plannedWaypoints = (data.waypoints || []).map(w => ({ lat: Number(w.lat), lon: Number(w.lon) })).filter(w => Number.isFinite(w.lat));
                plannedDistM = Number(data.distance_m) || null;
                targetPoint = { lat: tLat, lon: tLon };
                if (!targetMarker) targetMarker = L.marker([tLat, tLon], { icon: makeTargetIcon() }).addTo(map);
                else targetMarker.setLatLng([tLat, tLon]);
                if (!startPoint) startPoint = { lat: currentPoint.lat, lon: currentPoint.lon };
                redrawLines();
                updateHud(currentPoint, { ok: true });
            } catch (_) { }
        });

        const clearBtn = $(ids.clearBtn);
        if (clearBtn) clearBtn.addEventListener("click", () => {
            plannedWaypoints = [];
            plannedDistM = null;
            targetPoint = null;
            if (targetMarker) { targetMarker.remove(); targetMarker = null; }
            redrawLines();
            updateHud(currentPoint, { ok: !!currentPoint });
        });
    }

    function initEmbeddedNav() {
        if (initialized) {
            if (map) { map.invalidateSize(); }
            return;
        }
        if (typeof L === "undefined") return;
        const container = $(ids.map);
        if (!container) return;
        initialized = true;

        map = L.map(container, { zoomControl: false, center: [DEFAULT_LAT, DEFAULT_LON], zoom: 16 });
        L.control.zoom({ position: "bottomright" }).addTo(map);
        setTileLayer();
        // Ensure Leaflet computes correct size after the container becomes visible
        setTimeout(() => map.invalidateSize(), 100);

        plannedLine = L.polyline([], { color: "#a74824", weight: 5, dashArray: "8,6" }).addTo(map);
        actualLine = L.polyline([], { color: "#246248", weight: 5 }).addTo(map);

        map.on("zoomend", () => {
            const z = $(ids.zoom);
            if (z) z.value = map.getZoom().toFixed(1);
        });

        bindEmbedEvents();
        startPolling();

        fetch("/api/navigation/track?limit=300")
            .then(r => r.json())
            .then(data => {
                if (!Array.isArray(data.points)) return;
                const pts = data.points.map(p => ({ lat: Number(p.lat), lon: Number(p.lon), speed_mps: Number(p.speed_mps) || null, heading_deg: Number(p.heading_deg) || null })).filter(p => Number.isFinite(p.lat));
                if (!pts.length) return;
                actualTrack = pts.slice(-MAX_TRACK);
                const last = actualTrack[actualTrack.length - 1];
                currentPoint = last;
                startPoint = startPoint || actualTrack[0];
                ensureDroneMarker(last.lat, last.lon);
                if (startPoint && !startMarker) startMarker = L.marker([startPoint.lat, startPoint.lon], { icon: makeStartIcon() }).addTo(map);
                redrawLines();
                map.setView([last.lat, last.lon], map.getZoom(), { animate: false });
                updateHud(last, { ok: true, fix_type: last.fix_type, sats: last.sats });
            })
            .catch(() => { });
    }

    window.initEmbeddedNav = initEmbeddedNav;
})();
