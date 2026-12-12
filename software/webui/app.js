(function () {
  "use strict";

  let appState = null;
  let channels = [];
  let plottedKeys = new Set(["vbat_v", "rpm", "speed_kmh", "throttle_pct"]);
  let customColors = {};
  let liveBuffer = [];
  let lastSeq = 0;

  // Monitoring, Zoom & Playback state
  let liveRunning = true;
  let sourceMode = "live"; // "live" | recordingId
  let replayRec = null;
  let replayIdx = 0;
  let replayPlaying = false;
  let replayLoop = true;
  let replaySpeed = 1.0;
  let layoutMode = "stacked";
  let scaleMode = "auto"; // "auto" | "full"
  let windowSec = 30;
  let customZoomRange = null; // { tMin, tMax } set by dragging on chart or panning bottom overview
  let hoverIdx = null;
  let dragStartIdx = null;
  let dragEndIdx = null;
  let overviewDrag = null; // { mode: "left"|"right"|"move", startX, origMin, origMax }
  let focusedChKey = null;
  let scrollToFocusedLane = false;
  let lastPlotGeom = { padL: 74, plotW: 400 };
  let hudSig = "";

  // Selection & Filters
  let selectedGroup = "ALL";
  let sensorFilter = "";
  let selectedEcu = null;
  let selectedWfCategory = "ALL";
  let selectedWfCommunity = "ALL";
  let wfSearchQuery = "";
  let selectedWfId = null;
  let packSearchQuery = "";
  let lastExecReceipt = null;
  let pendingUploadDoc = null;
  let selectedFwFile = null;
  let toastTimer = null;

  async function api(url, body) {
    const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    const res = await fetch(url, opts);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  const MUX_LABELS = {
    DEFAULT_TRIPLE_CAN_FD: "CAN-FD (Standard)",
    GM_SW_CAN: "Single-Wire CAN",
    DOIP_OPTION_1: "DoIP Ethernet (Opt. 1)",
    DOIP_OPTION_2: "DoIP Ethernet (Opt. 2)"
  };
  const BUS_LABELS = {
    HS_CAN_FD: "High-Speed CAN",
    MS_CAN: "Medium-Speed CAN",
    DOIP_OPT1: "DoIP Ethernet",
    DOIP_OPT2: "DoIP Ethernet",
    GM_SW_CAN: "Single-Wire CAN",
    K_LINE: "K-Line"
  };
  const GATE_LABELS = {
    OPEN: "Open Access",
    UDS_SEED_KEY: "Standard Access",
    SGW_SFD1: "Gateway Auth",
    OEM_SFD2_SERMI: "OEM Pass-Through"
  };
  const DENY_LABELS = {
    BATTERY_VOLTAGE_OUT_OF_RANGE: "Low Battery (< 12.4 V)",
    BATTERY_SAG_TOO_FAST: "Unstable Voltage",
    RIPPLE_TOO_HIGH: "High Charger Ripple",
    VEHICLE_MOVING: "Vehicle Moving",
    IGNITION_OFF: "Ignition Off",
    HOOD_CLOSED: "Hood Closed",
    BOARD_OVERTEMP: "Adapter Too Hot",
    OEM_SERMI_REQUIRED: "Requires OEM Portal",
    ODOMETER_ROLLBACK_BLOCKED: "Rollback Blocked",
    EMISSIONS_DEFEAT_BLOCKED: "Not Permitted"
  };
  const CONF_LABELS = {
    VERIFIED_STANDARD: "Verified spec",
    COMMUNITY_VERIFIED: "Community verified",
    OEM_DOC_REF: "OEM service manual",
    OEM_BENCH_VERIFIED: "Bench verified",
    REQUIRES_BENCH_VERIFY: "Needs bench verification"
  };
  const STEP_KIND_LABELS = {
    PRECONDITION_CHECK: "Safety Check",
    SNAPSHOT_BACKUP: "Automatic Backup",
    UDS_ROUTINE_START: "ECU Command",
    USER_ACTION: "Driver / Tech Step",
    LIVE_POLL: "Live ECU Monitoring",
    UDS_ROUTINE_STOP: "Stop Routine",
    VERIFY_DTCS: "Final Verification"
  };
  const LIC_LABELS = {
    PUBLIC_STANDARD: "Public standard",
    CC_BY_SA_4_0: "CC BY-SA 4.0",
    CLEAN_ROOM: "Clean-room spec",
    MIT: "MIT"
  };
  function fmtMux(v) { return MUX_LABELS[v] || v; }
  function fmtBus(v) { return BUS_LABELS[v] || v; }
  function fmtGate(v) { return GATE_LABELS[v] || v; }
  function fmtDeny(v) { return DENY_LABELS[v] || v; }
  function fmtConf(v) { return CONF_LABELS[v] || v; }
  function fmtLic(v) { return LIC_LABELS[v] || v; }
  function renderProvenanceFooter(pv) {
    if (!pv) return "";
    const unv = pv.confidence === "REQUIRES_BENCH_VERIFY";
    const meta = fmtConf(pv.confidence) + (pv.license ? (" · " + fmtLic(pv.license)) : "");
    return '<div class="prov-footer' + (unv ? " unverified" : "") + '">' +
      '<span class="prov-left"><span class="led ' + (unv ? "warn" : "ok") + '"></span>' + esc(meta) + "</span>" +
      (pv.source_url ? ('<a href="' + esc(pv.source_url) + '" target="_blank" rel="noopener">Reference &nearr;</a>') : "") +
      "</div>";
  }
  function isSimulatorTransport() {
    const tr = String((appState && appState.transport) || "").toUpperCase();
    return tr.indexOf("EMULATOR") !== -1 || tr.indexOf("SIM") !== -1;
  }
  function maskVinPrefix(vin) {
    const clean = String(vin || "").toUpperCase().replace(/[^A-HJ-NPR-Z0-9]/g, "");
    return clean.length >= 10 ? clean.slice(0, 10) : "";
  }
  function communityBadgeMeta(comm) {
    const c = comm || { status: "UNTESTED", verified_count: 0, partial_count: 0, failed_count: 0, oem_locked_count: 0, total_reports: 0 };
    if (c.status === "VERIFIED") {
      return { cls: "ok", text: "✓ Verified (" + c.verified_count + ")", shortText: "✓ Verified (" + c.verified_count + ")" };
    }
    if (c.status === "CAVEATS") {
      return { cls: "warn", text: "⚠ Caveats (" + c.verified_count + "✓ / " + (c.partial_count + c.failed_count) + "⚠)", shortText: "⚠ Caveats (" + c.total_reports + ")" };
    }
    if (c.status === "ISSUE") {
      return { cls: "bad", text: "✗ Issue Reported (" + c.failed_count + ")", shortText: "✗ Issue (" + c.failed_count + ")" };
    }
    if (c.status === "OEM_GATE") {
      return { cls: "cobalt", text: "OEM Gate Confirmed (" + c.oem_locked_count + ")", shortText: "OEM Gate (" + c.oem_locked_count + ")" };
    }
    return { cls: "off", text: "○ Untested", shortText: "○ Untested" };
  }
  function buildCommunityReportUrl(wf, includeLiveVin, resultLabel) {
    const repoUrl = ((appState && appState.community_summary && appState.community_summary.repo_url) || "https://github.com/vbartusevicius/safe-bridge-vci").replace(/\/$/, "");
    const p = new URLSearchParams();
    p.set("template", "procedure-report.yml");
    p.set("procedure", wf.id);
    if (includeLiveVin && appState && appState.scan) {
      const vp = maskVinPrefix(appState.scan.vin);
      if (vp) p.set("vin", vp);
      const ecu = (appState.scan.ecus || []).find(function (e) { return e.descriptor && e.descriptor.address === wf.ecu_address; });
      if (ecu && ecu.descriptor) {
        p.set("notes", "[sb-meta: hw=" + ecu.descriptor.hw_part + "; sw=" + ecu.descriptor.sw_version + "]");
      }
    }
    if (resultLabel) p.set("result", resultLabel);
    return repoUrl + "/issues/new?" + p.toString();
  }
  function renderCommunityPanel(w, comm) {
    const c = comm || { status: "UNTESTED", verified_count: 0, partial_count: 0, failed_count: 0, oem_locked_count: 0, total_reports: 0, reports: [] };
    const meta = communityBadgeMeta(c);
    const repoUrl = ((appState && appState.community_summary && appState.community_summary.repo_url) || "https://github.com/vbartusevicius/safe-bridge-vci").replace(/\/$/, "");
    const sim = isSimulatorTransport();
    const reportUrl = buildCommunityReportUrl(w, !sim, "");
    const reports = (c.reports || []).filter(function (r) { return !r.superseded; });

    let h = '<div class="comm-panel ' + (c.status === "ISSUE" ? "is-issue" : (c.status === "CAVEATS" ? "is-warn" : "")) + '">';
    h += '<div class="comm-head"><div><strong>Community Field Verification</strong>';
    h += '<span class="muted" style="margin-left:8px;font-size:11.5px;">' + (c.total_reports ? (c.total_reports + " real-vehicle report(s)") : "Awaiting first real-vehicle confirmation") + "</span></div>";
    h += '<span class="comm-pill ' + meta.cls + ' mono">' + esc(meta.text) + "</span></div>";

    if (c.status === "ISSUE") {
      h += '<div class="comm-alert bad">Community users reported failures on this procedure. Review notes below and keep your Snapshot Vault backup ready before running.</div>';
    } else if (c.status === "CAVEATS") {
      h += '<div class="comm-alert warn">Mixed or partial real-car results reported — check model-year &amp; precondition notes below before proceeding.</div>';
    }

    if (reports.length) {
      h += '<ul class="comm-report-list">';
      reports.slice(0, 5).forEach(function (r) {
        const vCls = r.verdict === "VERIFIED" ? "ok" : (r.verdict === "FAILED" ? "bad" : (r.verdict === "OEM_LOCKED" ? "cobalt" : "warn"));
        const carTxt = [r.vehicle, r.vin_prefix ? ("VIN " + r.vin_prefix + "…") : ""].filter(Boolean).join(" · ") || "Vehicle report";
        const issueLnk = r.source_issue ? (' · <a href="' + esc(repoUrl + "/issues/" + r.source_issue) + '" target="_blank" rel="noopener">#' + r.source_issue + "</a>") : "";
        h += '<li class="comm-report-item"><div class="comm-rep-top"><span class="comm-pill ' + vCls + ' mono">' + esc(r.verdict) + '</span><strong>' + esc(carTxt) + '</strong><span class="muted mono" style="margin-left:auto;">' + esc(r.date) + " · " + esc(r.contributor) + issueLnk + "</span></div>";
        if (r.notes) h += '<div class="comm-rep-note">' + esc(r.notes) + "</div>";
        h += "</li>";
      });
      h += "</ul>";
    }

    h += '<div class="comm-actions">';
    if (sim) {
      h += '<a class="btn" href="' + esc(reportUrl) + '" target="_blank" rel="noopener">Confirm on Your Real Car (GitHub &nearr;)</a>';
      h += '<span class="muted" style="font-size:11px;">HIL Simulator active &mdash; simulator runs are not auto-submitted; use the link to report a real-car test with your 10-char VIN.</span>';
    } else {
      h += '<a class="btn btn-primary" href="' + esc(reportUrl) + '" target="_blank" rel="noopener">Confirm / Report Result (GitHub &nearr;)</a>';
      h += '<button type="button" class="btn" id="btnCopyOfflineReport">Copy Offline Report</button>';
    }
    h += "</div></div>";
    return h;
  }
  function chColor(ch) { return customColors[ch.key] || ch.color; }

  function fmtTime(sec) {
    const s = Math.max(0, sec);
    const m = Math.floor(s / 60);
    return String(m).padStart(2, "0") + ":" + (s - m * 60).toFixed(1).padStart(4, "0");
  }

  function showToast(msg, ok) {
    const el = document.getElementById("globalToast");
    el.innerHTML = "<span>" + esc(msg) + '</span><button class="btn" style="height:26px;padding:0 10px;" id="toastClose">Dismiss</button>';
    el.className = "global-toast " + (ok ? "ok" : "bad");
    document.getElementById("toastClose").addEventListener("click", function () { el.classList.add("hidden"); });
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.add("hidden"); }, 7000);
  }

  function allSourceSamples() {
    return sourceMode === "live" ? liveBuffer : (replayRec ? replayRec.samples : []);
  }

  function activeSamples() {
    const all = allSourceSamples();
    if (!all.length) return [];
    if (customZoomRange) {
      return all.filter(function (s) { return s.t_s >= customZoomRange.tMin && s.t_s <= customZoomRange.tMax; });
    }
    if (windowSec === 0) return all;
    if (sourceMode === "live") {
      const latestT = all[all.length - 1].t_s;
      return all.filter(function (s) { return s.t_s >= latestT - windowSec; });
    }
    const centerT = all[Math.min(replayIdx, all.length - 1)].t_s;
    const minT = Math.max(all[0].t_s, centerT - windowSec * 0.7);
    return all.filter(function (s) { return s.t_s >= minT && s.t_s <= minT + windowSec; });
  }

  function activeBookmarks() {
    if (sourceMode !== "live" && replayRec) return replayRec.bookmarks || [];
    if (appState && appState.recording) return appState.recording.bookmarks || [];
    return [];
  }

  function cursorSample(samples) {
    if (!samples.length) return null;
    if (hoverIdx !== null && hoverIdx >= 0 && hoverIdx < samples.length) return samples[hoverIdx];
    if (sourceMode !== "live" && replayRec && replayRec.samples.length) {
      return replayRec.samples[Math.min(replayIdx, replayRec.samples.length - 1)];
    }
    return samples[samples.length - 1];
  }

  const ICO = {
    pause: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>',
    play: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    rec: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="6" fill="currentColor" stroke="none"/></svg>',
    stop: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor" stroke="none"/></svg>',
    check: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>',
    alert: '<svg class="ico ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    sun: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
    moon: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>'
  };

  function renderHeader() {
    if (!appState) return;
    const s = appState.scan, t = appState.telemetry;
    const vbatV = t.vbat_mv / 1000;
    document.getElementById("hdrVin").textContent = s.vin;
    document.getElementById("hdrModel").textContent = s.manufacturer_name + " — " + s.model_name;
    document.getElementById("hdrVbat").textContent = vbatV.toFixed(2) + " V";
    document.getElementById("hdrSpeed").textContent = t.speed_kmh + " km/h";
    document.getElementById("hdrVbatChip").className = "vbat-pill mono" + (t.vbat_mv < 12400 ? " low" : "");
    const vFill = document.getElementById("hdrVbatFill");
    if (vFill) vFill.style.width = Math.max(8, Math.min(100, ((vbatV - 10.5) / 4.2) * 100)).toFixed(0) + "%";

    const safe = t.vbat_mv >= 12400 && t.vbat_mv <= 15200 && t.speed_kmh === 0 && t.ignition_on;
    const activeRoadCal = Boolean(appState.procedure && appState.procedure.can_abort && appState.procedure.allow_while_moving);
    const gp = document.getElementById("hdrGuard");
    if (activeRoadCal) {
      gp.className = "guard-badge mono cobalt";
      gp.innerHTML = '<span class="led cobalt"></span>ROAD CAL · 0x31 0x03';
    } else {
      gp.className = "guard-badge mono " + (safe ? "ok" : "bad");
      gp.innerHTML = '<span class="led ' + (safe ? "ok" : "bad") + '"></span>' + (safe ? "WRITE ARMED" : "WRITE LOCKED");
    }

    const pt = appState.passthrough || { enabled: false };
    document.getElementById("hdrPassthrough").classList.toggle("hidden", !pt.enabled);

    const dtcTotal = s.ecus.reduce(function (a, e) { return a + e.dtcs.length; }, 0);
    const dtcEl = document.getElementById("dtcPill");
    dtcEl.textContent = String(dtcTotal);
    dtcEl.classList.toggle("has-faults", dtcTotal > 0);
    document.getElementById("wfPill").textContent = String(appState.workflows.length);
    document.getElementById("vaultPill").textContent = String(appState.snapshots.length);

    const isPlaying = sourceMode === "live" ? liveRunning : replayPlaying;
    const btnLive = document.getElementById("btnLiveToggle");
    btnLive.className = "btn btn-live " + (isPlaying ? "running" : "paused");
    btnLive.innerHTML = (isPlaying ? ICO.pause + " Pause" : ICO.play + " Play");
    document.getElementById("btnTransportPlay").innerHTML = (isPlaying ? ICO.pause + " Pause" : ICO.play + " Play");
    document.getElementById("rpModeLbl").textContent = sourceMode === "live" ? "LIVE OVERVIEW" : "RECORDING OVERVIEW";
    document.getElementById("btnStepBack").disabled = sourceMode === "live";
    document.getElementById("btnStepFwd").disabled = sourceMode === "live";
    document.getElementById("playSpeed").disabled = sourceMode === "live";
    document.getElementById("btnLoop").disabled = sourceMode === "live";
    document.getElementById("btnResetZoom").classList.toggle("hidden", !customZoomRange);

    const rec = appState.recording;
    const btnRec = document.getElementById("btnRecToggle");
    const btnBm = document.getElementById("btnBookmark");
    const inpFlag = document.getElementById("flagLabelInput");
    const stChip = document.getElementById("recStatusText");
    if (rec) {
      btnRec.className = "btn btn-rec recording"; btnRec.innerHTML = ICO.stop + " Stop";
      btnBm.disabled = false; inpFlag.disabled = false;
      stChip.className = "mono status-chip rec";
      stChip.innerHTML = '<span class="led bad"></span>REC ' + fmtTime(rec.duration_s) + " · " + rec.sample_count + " pts";
    } else {
      btnRec.className = "btn btn-rec"; btnRec.innerHTML = ICO.rec + " Record";
      btnBm.disabled = true; inpFlag.disabled = true;
      if (sourceMode !== "live") {
        stChip.className = "mono status-chip replay";
        stChip.textContent = (replayPlaying ? "PLAYING" : "PAUSED") + " · " + (replayRec ? replayRec.samples.length + " pts" : "");
      } else {
        stChip.className = "mono status-chip " + (liveRunning ? "live" : "paused");
        stChip.innerHTML = (liveRunning ? '<span class="led ok"></span>LIVE · 10 Hz' : '<span class="led warn"></span>PAUSED');
      }
    }

    const vhVin = document.getElementById("vhVin");
    if (vhVin) {
      document.getElementById("vhMake").textContent = s.manufacturer_name;
      document.getElementById("vhModel").textContent = s.model_name;
      vhVin.textContent = s.vin;
      document.getElementById("vhBus").textContent = fmtMux(t.relay_mux);
      document.getElementById("vhCounts").textContent = s.ecus.length + " ECUs · " + dtcTotal + " Fault" + (dtcTotal === 1 ? "" : "s");
      document.getElementById("vhState").textContent =
        vbatV.toFixed(2) + " V · KL15 " + (t.ignition_on ? "ON" : "OFF") + " · " + t.speed_kmh + " km/h";
    }
  }

  function renderSessionDropdown() {
    const sel = document.getElementById("sessionSelect");
    const recs = appState ? (appState.recordings || []) : [];
    let html = '<option value="live">Live Stream (10 Hz)</option>';
    recs.forEach(function (r) {
      html += '<option value="' + esc(r.id) + '">' + esc(r.name) + " (" + r.duration_s + "s · " + r.sample_count + " pts)</option>";
    });
    if (sel.innerHTML !== html) sel.innerHTML = html;
    sel.value = sourceMode;

    const isLive = sourceMode === "live";
    document.getElementById("btnClearLive").classList.toggle("hidden", !isLive);
    document.getElementById("btnExportCsv").classList.toggle("hidden", isLive);
    document.getElementById("btnDeleteRec").classList.toggle("hidden", isLive);
    if (!isLive) document.getElementById("btnExportCsv").href = "/api/v1/recordings/" + encodeURIComponent(sourceMode) + ".csv";
  }

  function sparklinePoints(samples, ch) {
    if (!samples || samples.length < 2) return "";
    const step = Math.max(1, Math.floor(samples.length / 44));
    const span = (ch.max_scale - ch.min_scale) || 1;
    const pts = [];
    const total = Math.max(1, Math.floor(samples.length / step) - 1);
    let idx = 0;
    for (let i = 0; i < samples.length; i += step) {
      const v = samples[i].values[ch.key];
      if (v === undefined) continue;
      pts.push(((idx / total) * 100).toFixed(1) + "," + (14 - Math.max(0, Math.min(1, (v - ch.min_scale) / span)) * 12).toFixed(1));
      idx++;
    }
    return pts.join(" ");
  }

  function sparklineSvg(samples, ch) {
    return '<svg class="ch-spark" viewBox="0 0 100 15" preserveAspectRatio="none"><polyline fill="none" stroke="' + chColor(ch) + '" stroke-width="1.5" points="' + sparklinePoints(samples, ch) + '"/></svg>';
  }

  let channelListSig = "";
  function renderChannelSidebar() {
    const grpCounts = {};
    channels.forEach(function (c) { grpCounts[c.group] = (grpCounts[c.group] || 0) + 1; });
    const grpSel = document.getElementById("sensorGroupSelect");
    const optsHtml = '<option value="ALL">All Groups (' + channels.length + ")</option>" +
      Object.keys(grpCounts).map(function (g) { return '<option value="' + esc(g) + '">' + esc(g) + " (" + grpCounts[g] + ")</option>"; }).join("");
    if (grpSel.innerHTML !== optsHtml) grpSel.innerHTML = optsHtml;
    grpSel.value = selectedGroup;

    const samples = activeSamples(), cur = cursorSample(samples);
    const q = sensorFilter.trim().toLowerCase();
    const groups = {};
    const visibleList = [];
    channels.forEach(function (ch) {
      if (selectedGroup !== "ALL" && ch.group !== selectedGroup) return;
      if (q && ch.name.toLowerCase().indexOf(q) === -1 && ch.group.toLowerCase().indexOf(q) === -1) return;
      if (!groups[ch.group]) groups[ch.group] = [];
      groups[ch.group].push(ch);
      visibleList.push(ch);
    });

    document.getElementById("sensorMatchCount").textContent = visibleList.length + " / " + channels.length;
    document.getElementById("btnSensorReset").classList.toggle("hidden", selectedGroup === "ALL" && !q);

    const fmtVal = function (n) { return Math.abs(n) >= 100 ? n.toFixed(0) : (Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)); };
    const host = document.getElementById("channelList");
    const sig = Object.keys(groups).map(function (g) {
      return g + ":" + groups[g].map(function (c) { return c.key; }).join(",");
    }).join("|");

    function chLimitDesc(ch) {
      if (ch.warn_low !== null && ch.warn_high !== null) return "Normal: " + ch.warn_low + "–" + ch.warn_high + " " + ch.unit;
      if (ch.warn_low !== null) return "Min limit: >= " + ch.warn_low + " " + ch.unit;
      if (ch.warn_high !== null) return "Max limit: <= " + ch.warn_high + " " + ch.unit;
      return "";
    }
    function chAlarmTag(ch, cv) {
      if (cv === null) return "";
      if (ch.warn_low !== null && cv < ch.warn_low) return "⚠ < " + ch.warn_low + " " + ch.unit;
      if (ch.warn_high !== null && cv > ch.warn_high) return "⚠ > " + ch.warn_high + " " + ch.unit;
      return "";
    }

    // In-place live update when channel list structure is unchanged so native <input type="color"> never closes!
    if (sig === channelListSig && host.children.length > 0) {
      visibleList.forEach(function (ch) {
        const row = host.querySelector('.ch-row[data-ch="' + ch.key + '"]');
        if (!row) return;
        const on = plottedKeys.has(ch.key), col = chColor(ch);
        const cv = cur && cur.values[ch.key] !== undefined ? cur.values[ch.key] : null;
        const alarmTxt = chAlarmTag(ch, cv);
        const alarm = Boolean(alarmTxt);
        row.classList.toggle("active", on);
        row.classList.toggle("alarm", alarm);
        const chk = row.querySelector(".ch-chk");
        if (chk) chk.checked = on;
        const valEl = row.querySelector(".ch-val-num");
        if (valEl) valEl.textContent = cv === null ? "—" : fmtVal(cv);
        let mn = Infinity, mx = -Infinity;
        for (let si = 0; si < samples.length; si++) {
          const sv = samples[si].values[ch.key];
          if (sv !== undefined) { if (sv < mn) mn = sv; if (sv > mx) mx = sv; }
        }
        const statEl = row.querySelector(".ch-stats");
        if (statEl) {
          const baseStat = mn <= mx ? ("min " + fmtVal(mn) + " · max " + fmtVal(mx)) : "";
          statEl.textContent = alarmTxt ? (alarmTxt + (baseStat ? (" · " + baseStat) : "")) : baseStat;
        }
        const poly = row.querySelector(".ch-spark polyline");
        if (poly) {
          poly.setAttribute("points", sparklinePoints(samples, ch));
          poly.setAttribute("stroke", col);
        }
        const dot = row.querySelector(".ch-color-dot");
        if (dot) dot.style.background = col;
        const inp = row.querySelector(".ch-color-in");
        if (inp && document.activeElement !== inp && inp.value.toLowerCase() !== col.toLowerCase()) {
          inp.value = col;
        }
      });
      return;
    }

    channelListSig = sig;
    let html = "";
    Object.keys(groups).forEach(function (g) {
      html += '<div class="ch-group">' + esc(g) + "</div>";
      groups[g].forEach(function (ch) {
        const on = plottedKeys.has(ch.key), col = chColor(ch);
        const cv = cur && cur.values[ch.key] !== undefined ? cur.values[ch.key] : null;
        const alarmTxt = chAlarmTag(ch, cv);
        const alarm = Boolean(alarmTxt);
        const valStr = cv === null ? "—" : fmtVal(cv);
        let mn = Infinity, mx = -Infinity;
        for (let si = 0; si < samples.length; si++) {
          const sv = samples[si].values[ch.key];
          if (sv !== undefined) { if (sv < mn) mn = sv; if (sv > mx) mx = sv; }
        }
        const baseStat = mn <= mx ? ("min " + fmtVal(mn) + " · max " + fmtVal(mx)) : "";
        const statTxt = alarmTxt ? (alarmTxt + (baseStat ? (" · " + baseStat) : "")) : baseStat;
        const limTip = chLimitDesc(ch);
        const fullTip = ch.name + (limTip ? (" (" + limTip + ")") : "");
        html += '<div class="ch-row' + (on ? " active" : "") + (alarm ? " alarm" : "") + '" data-ch="' + esc(ch.key) + '">';
        html += '<input type="checkbox" class="ch-chk" data-ch="' + esc(ch.key) + '"' + (on ? " checked" : "") + " />";
        html += '<div class="ch-info" data-ch="' + esc(ch.key) + '"><div class="ch-name" title="' + esc(fullTip) + '">' + esc(ch.name) + '</div><div class="ch-stats mono" title="' + esc(limTip) + '">' + esc(statTxt) + "</div>" + sparklineSvg(samples, ch) + "</div>";
        html += '<div class="ch-val mono"><span class="ch-val-num">' + valStr + '</span><div class="ch-unit">' + esc(ch.unit) + "</div></div>";
        html += '<div class="ch-color-wrap" title="Change trace color"><span class="ch-color-dot" style="background:' + col + '"></span><input type="color" class="ch-color-in" data-ch="' + esc(ch.key) + '" value="' + col + '" /></div></div>';
      });
    });

    host.innerHTML = html;
    function toggleKey(k) {
      if (plottedKeys.has(k)) { if (plottedKeys.size > 1) plottedKeys.delete(k); }
      else plottedKeys.add(k);
      renderChannelSidebar(); drawCharts();
    }
    host.querySelectorAll(".ch-chk").forEach(function (cb) {
      cb.addEventListener("change", function () { toggleKey(cb.getAttribute("data-ch")); });
    });
    host.querySelectorAll(".ch-info").forEach(function (el) {
      el.addEventListener("click", function () { toggleKey(el.getAttribute("data-ch")); });
    });
    host.querySelectorAll(".ch-color-in").forEach(function (inp) {
      const onPick = function () {
        const k = inp.getAttribute("data-ch");
        customColors[k] = inp.value;
        const dot = inp.previousElementSibling;
        if (dot) dot.style.background = inp.value;
        const row = inp.closest(".ch-row");
        const poly = row && row.querySelector(".ch-spark polyline");
        if (poly) poly.setAttribute("stroke", inp.value);
        drawCharts();
      };
      inp.addEventListener("input", onPick);
      inp.addEventListener("change", onPick);
    });
  }

  function hexToRgba(hex, alpha) {
    const h = hex.replace("#", "");
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4, 6), 16) + "," + alpha + ")";
  }

  function shortChName(name) {
    return String(name)
      .replace(/^\[[^\]]+\]\s*/, "")
      .replace(/\s*\([^)]*\)\s*/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function fmtAxisTick(val, span) {
    if (Math.abs(val) >= 1000 || span >= 500) return String(Math.round(val));
    if (span >= 40) return Math.abs(val - Math.round(val)) < 0.05 ? String(Math.round(val)) : val.toFixed(0);
    if (span >= 8) return Math.abs(val - Math.round(val)) < 0.05 ? String(Math.round(val)) : val.toFixed(1);
    if (span >= 1.5) return val.toFixed(1);
    return val.toFixed(2);
  }

  function niceStep(rawStep) {
    const s = Math.max(1e-6, rawStep);
    const exp = Math.pow(10, Math.floor(Math.log10(s)));
    const f = s / exp;
    if (f <= 1.0) return 1 * exp;
    if (f <= 2.0) return 2 * exp;
    if (f <= 2.5) return 2.5 * exp;
    if (f <= 5.0) return 5 * exp;
    return 10 * exp;
  }

  function computeSmartScale(ch, samples) {
    if (scaleMode === "full") return { min: ch.min_scale, max: ch.max_scale };
    let dMin = Infinity, dMax = -Infinity;
    for (let i = 0; i < samples.length; i++) {
      const v = samples[i].values[ch.key];
      if (v !== undefined) {
        if (v < dMin) dMin = v;
        if (v > dMax) dMax = v;
      }
    }
    if (!isFinite(dMin) || !isFinite(dMax)) return { min: ch.min_scale, max: ch.max_scale };

    const nomSpan = Math.max(1e-6, ch.max_scale - ch.min_scale);
    const minSpan = Math.max(1e-3, nomSpan * 0.16);
    const dataSpan = dMax - dMin;

    // Zero-anchored non-negative signals (AC Ripple 44-52 mV -> 0-100 mV, HV Delta 12 mV -> 0-60 mV showing MAX 50 mV)
    if (ch.min_scale === 0 && dMin >= 0 && dMin <= Math.max(dMax * 0.88, minSpan)) {
      let targetTop = Math.max(dMax * 1.38, minSpan);
      if (ch.warn_high !== null && (ch.warn_high <= nomSpan * 0.4 || dMax >= ch.warn_high * 0.6)) {
        targetTop = Math.max(targetTop, ch.warn_high * 1.18);
      }
      const step = niceStep(targetTop / 4);
      let top = step * 4;
      if (top > ch.max_scale && dMax <= ch.max_scale) top = ch.max_scale;
      return { min: 0, max: top };
    }

    // Offset or bipolar signals (VBAT, temperatures, fuel trims, HV current)
    let lo = dMin, hi = dMax;
    if (ch.warn_low !== null && Math.abs(dMin - ch.warn_low) <= nomSpan * 0.4) lo = Math.min(lo, ch.warn_low);
    if (ch.warn_high !== null && Math.abs(ch.warn_high - dMax) <= nomSpan * 0.4) hi = Math.max(hi, ch.warn_high);

    const effSpan = Math.max(hi - lo, Math.max(nomSpan * 0.28, dataSpan * 1.6));
    const mid = (lo + hi) * 0.5;
    const step = niceStep(effSpan / 4);
    let minOut = Math.floor((mid - step * 2) / step) * step;
    let maxOut = minOut + step * 4;
    while (maxOut < hi + step * 0.15) maxOut += step;
    while (minOut > lo - step * 0.15) minOut -= step;
    if (ch.min_scale >= 0 && minOut < 0) { minOut = 0; maxOut = Math.max(maxOut, step * 4); }
    return { min: minOut, max: maxOut };
  }

  function renderScopeHud(activeChs, cSample, samples, scalesByKey, hiddenAxesCount) {
    const hudEl = document.getElementById("scopeHud");
    if (!hudEl) return;
    if (!cSample || !activeChs.length) {
      hudSig = "";
      hudEl.innerHTML = '<span>Select sensors on the left to plot waveforms</span>';
      return;
    }

    const fmtVal = function (n) { return Math.abs(n) >= 100 ? n.toFixed(0) : (Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)); };
    let deltaTxt = "";
    if (dragStartIdx !== null && dragEndIdx !== null && dragStartIdx !== dragEndIdx) {
      const da = Math.min(dragStartIdx, dragEndIdx), db = Math.max(dragStartIdx, dragEndIdx);
      if (samples[da] && samples[db]) {
        deltaTxt = "&Delta;t = " + (samples[db].t_s - samples[da].t_s).toFixed(2) + " s";
      }
    }

    const sig = activeChs.map(function (c) { return c.key; }).join(",") + "|" + (focusedChKey || "") + "|" + layoutMode + "|" + scaleMode + "|" + (deltaTxt ? "1" : "0") + "|" + (hiddenAxesCount || 0);
    if (sig === hudSig) {
      const tLbl = hudEl.querySelector(".hud-time-lbl");
      if (tLbl) tLbl.textContent = hoverIdx !== null ? "CURSOR" : "t";
      const tEl = hudEl.querySelector(".hud-time-val");
      if (tEl) tEl.textContent = fmtTime(cSample.t_s);
      const dEl = hudEl.querySelector(".hud-delta");
      if (dEl && deltaTxt) dEl.innerHTML = deltaTxt;
      activeChs.forEach(function (c) {
        const chip = hudEl.querySelector('.hud-chip[data-ch="' + c.key + '"]');
        if (!chip) return;
        const col = chColor(c);
        const v = cSample.values[c.key];
        const vEl = chip.querySelector(".hud-val");
        if (vEl) vEl.textContent = (v !== undefined ? fmtVal(v) : "—") + (c.unit ? " " + c.unit : "");
        chip.style.color = col;
        const dot = chip.querySelector(".hud-dot");
        if (dot) dot.style.background = col;
      });
      return;
    }

    hudSig = sig;
    let html = '<span class="hud-time" title="Cursor timestamp"><span class="hud-time-lbl">' + (hoverIdx !== null ? "CURSOR" : "t") + '</span> <span class="hud-time-val">' + fmtTime(cSample.t_s) + "</span></span>";
    if (deltaTxt) html += '<span class="hud-delta">' + deltaTxt + "</span>";
    html += activeChs.map(function (c) {
      const col = chColor(c);
      const v = cSample.values[c.key];
      const sc = (scalesByKey && scalesByKey[c.key]) || { min: c.min_scale, max: c.max_scale };
      const isFoc = focusedChKey === c.key;
      const isDim = focusedChKey !== null && !isFoc;
      const tip = c.name + " [" + fmtAxisTick(sc.min, sc.max - sc.min) + "–" + fmtAxisTick(sc.max, sc.max - sc.min) + " " + c.unit + "] — " +
        (layoutMode === "stacked" ? "Click to expand lane" : "Click to solo-highlight & pin Y-axis");
      return '<button type="button" class="hud-chip' + (isFoc ? " focused" : "") + (isDim ? " dimmed" : "") + '" data-ch="' + esc(c.key) + '" style="color:' + col + ';" title="' + esc(tip) + '">' +
        '<i class="hud-dot" style="background:' + col + '"></i>' +
        '<span class="hud-name">' + esc(shortChName(c.name)) + '</span>' +
        '<strong class="hud-val">' + (v !== undefined ? fmtVal(v) : "—") + (c.unit ? " " + esc(c.unit) : "") + "</strong></button>";
    }).join("");
    let hintTxt = "";
    if (layoutMode === "overlaid") {
      hintTxt = focusedChKey
        ? "Focused · click chip or Esc to show all"
        : (hiddenAxesCount > 0 ? ("+" + hiddenAxesCount + " axes — click chip to pin") : "Click chip to solo &amp; pin Y-axis");
    } else {
      hintTxt = focusedChKey
        ? "Lane expanded · click chip or Esc to restore"
        : "Click chip to expand lane";
    }
    html += '<span class="hud-hint">' + hintTxt + "</span>";
    hudEl.innerHTML = html;
    hudEl.querySelectorAll(".hud-chip").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const k = btn.getAttribute("data-ch");
        focusedChKey = focusedChKey === k ? null : k;
        scrollToFocusedLane = Boolean(focusedChKey && layoutMode === "stacked");
        drawCharts();
      });
    });
  }

  function buildOverlaidAxes(activeChs, scalesByKey, canvasW) {
    const groups = [];
    activeChs.forEach(function (ch) {
      const sc = scalesByKey[ch.key];
      // Share an axis across channels with the exact same unit & compatible scale range
      let g = groups.find(function (x) {
        if (x.unit !== ch.unit || !ch.unit) return false;
        const uMin = Math.min(x.min, sc.min), uMax = Math.max(x.max, sc.max);
        const uSpan = Math.max(1e-6, uMax - uMin);
        const s1 = Math.max(1e-6, x.max - x.min), s2 = Math.max(1e-6, sc.max - sc.min);
        return (uSpan / Math.min(s1, s2)) <= 2.6;
      });
      if (!g) {
        g = { unit: ch.unit, min: sc.min, max: sc.max, color: chColor(ch), chs: [ch] };
        groups.push(g);
      } else {
        g.min = Math.min(g.min, sc.min);
        g.max = Math.max(g.max, sc.max);
        g.chs.push(ch);
      }
    });
    // Sync every channel in a shared axis group to the exact unified [min, max]
    groups.forEach(function (g) {
      g.chs.forEach(function (ch) { scalesByKey[ch.key] = { min: g.min, max: g.max }; });
    });

    if (focusedChKey) {
      const fi = groups.findIndex(function (g) { return g.chs.some(function (c) { return c.key === focusedChKey; }); });
      if (fi >= 0) {
        const focusedG = groups.splice(fi, 1)[0];
        const fc = focusedG.chs.find(function (c) { return c.key === focusedChKey; });
        if (fc) focusedG.color = chColor(fc);
        groups.unshift(focusedG);
      }
    }

    // Adaptive axis capacity: render as many physical Y-axes as fit while keeping >= 55% width for waveforms
    const axisColW = 46;
    const maxAxes = Math.max(4, Math.floor((canvasW * 0.45) / axisColW));
    const visible = groups.slice(0, maxAxes);
    const hiddenCount = Math.max(0, groups.length - visible.length);
    const leftAxes = [];
    const rightAxes = [];
    visible.forEach(function (g, i) {
      if (i % 2 === 0) leftAxes.push(g);
      else rightAxes.push(g);
    });
    return { leftAxes: leftAxes, rightAxes: rightAxes, axisColW: axisColW, hiddenCount: hiddenCount };
  }

  function drawInlineHoverPills(ctx, items, cx, padL, plotW, padT, plotH, bgCol, borderCol, inkCol, isOverlaid) {
    if (!items.length) return;
    const pillH = 18;
    const minGap = 20;
    const placed = items.map(function (it) { return { ch: it.ch, col: it.col, rawY: it.y, y: it.y, txt: it.txt, isFocused: it.isFocused }; });

    if (isOverlaid && placed.length > 1) {
      placed.sort(function (a, b) { return a.rawY - b.rawY; });
      // Forward pass: push overlapping pills downward
      for (let i = 1; i < placed.length; i++) {
        if (placed[i].y - placed[i - 1].y < minGap) placed[i].y = placed[i - 1].y + minGap;
      }
      // Clamp bottom & backward pass: pull back up if overflowed bottom
      const maxY = padT + plotH - pillH * 0.5 - 4;
      const minY = padT + pillH * 0.5 + 4;
      if (placed[placed.length - 1].y > maxY) {
        placed[placed.length - 1].y = maxY;
        for (let i = placed.length - 2; i >= 0; i--) {
          if (placed[i + 1].y - placed[i].y < minGap) placed[i].y = placed[i + 1].y - minGap;
        }
      }
      if (placed[0].y < minY) placed[0].y = minY;
    }

    ctx.save();
    ctx.font = "600 10.5px JetBrains Mono, ui-monospace, Menlo, monospace";
    let maxW = 0;
    placed.forEach(function (p) { p.w = Math.ceil(ctx.measureText(p.txt).width) + 18; if (p.w > maxW) maxW = p.w; });
    const flipLeft = (cx + 12 + maxW) > (padL + plotW - 4);

    placed.forEach(function (p) {
      const py = Math.max(padT + pillH * 0.5 + 2, Math.min(padT + plotH - pillH * 0.5 - 2, p.y));
      const boxX = flipLeft ? (cx - 10 - p.w) : (cx + 10);
      const boxY = py - pillH * 0.5;

      // Subtle leader line if anti-collision nudged pill vertically
      if (Math.abs(py - p.rawY) > 2) {
        ctx.strokeStyle = hexToRgba(p.col, 0.55);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(cx + (flipLeft ? -4 : 4), p.rawY);
        ctx.lineTo(flipLeft ? (boxX + p.w) : boxX, py);
        ctx.stroke();
      }

      // Pill body
      ctx.fillStyle = bgCol;
      ctx.strokeStyle = p.isFocused ? p.col : borderCol;
      ctx.lineWidth = p.isFocused ? 1.4 : 1;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(boxX, boxY, p.w, pillH, 3);
      else ctx.rect(boxX, boxY, p.w, pillH);
      ctx.fill();
      ctx.stroke();

      // 3px trace color rail
      ctx.fillStyle = p.col;
      ctx.fillRect(boxX + 1, boxY + 2, 3, pillH - 4);

      // Value text
      ctx.fillStyle = inkCol;
      ctx.textAlign = "left";
      ctx.fillText(p.txt, boxX + 9, py + 3.5);
    });
    ctx.restore();
  }

  function computeStackedLanes(activeChs, viewH, padT, padB) {
    const n = activeChs.length;
    const availH = Math.max(120, viewH - padT - padB);
    const rects = {};
    let y = padT;
    if (focusedChKey && n > 1) {
      const expH = Math.max(220, Math.round(availH * 0.56));
      const otherH = Math.max(54, Math.min(108, Math.floor((availH - expH) / (n - 1))));
      activeChs.forEach(function (ch) {
        const h = ch.key === focusedChKey ? expH : otherH;
        rects[ch.key] = { top: y, h: h, expanded: ch.key === focusedChKey };
        y += h;
      });
    } else {
      const laneH = Math.max(94, availH / Math.max(1, n));
      activeChs.forEach(function (ch) {
        rects[ch.key] = { top: y, h: laneH, expanded: false };
        y += laneH;
      });
    }
    const totalH = Math.max(viewH, Math.ceil(y + padB));
    return { rects: rects, totalH: totalH };
  }

  function drawCharts() {
    const wrap = document.getElementById("canvasWrap"), canvas = document.getElementById("telemetryCanvas");
    if (!wrap || !canvas || wrap.clientWidth < 10) return;

    const samples = activeSamples();
    const activeChs = channels.filter(function (c) { return plottedKeys.has(c.key); });
    if (focusedChKey && !activeChs.some(function (c) { return c.key === focusedChKey; })) focusedChKey = null;
    const cSample = cursorSample(samples);

    const dpr = window.devicePixelRatio || 1;
    const W = wrap.clientWidth, viewH = wrap.clientHeight;
    let padT = layoutMode === "overlaid" ? 26 : 14;
    const padB = 28;
    let stackedLayout = null;
    let H = viewH;

    if (layoutMode === "stacked" && activeChs.length) {
      stackedLayout = computeStackedLanes(activeChs, viewH, padT, padB);
      if (stackedLayout.totalH > viewH + 4) {
        padT = 22;
        stackedLayout = computeStackedLanes(activeChs, viewH, padT, padB);
      }
      H = stackedLayout.totalH;
      canvas.style.height = H > viewH + 2 ? (H + "px") : "100%";
      if (scrollToFocusedLane && focusedChKey && stackedLayout.rects[focusedChKey]) {
        scrollToFocusedLane = false;
        const fr = stackedLayout.rects[focusedChKey];
        wrap.scrollTo({ top: Math.max(0, fr.top - 26), behavior: "smooth" });
      }
    } else {
      canvas.style.height = "100%";
    }

    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cs = getComputedStyle(document.documentElement);
    const bgCol = cs.getPropertyValue("--surface").trim();
    const pillBgCol = cs.getPropertyValue("--surface-3").trim() || bgCol;
    const borderCtrlCol = cs.getPropertyValue("--border-ctrl").trim() || "#475569";
    const gridCol = cs.getPropertyValue("--grid").trim();
    const hairCol = cs.getPropertyValue("--hairline").trim();
    const inkCol = cs.getPropertyValue("--ink").trim();
    const mutedCol = cs.getPropertyValue("--subtle").trim() || cs.getPropertyValue("--muted").trim();
    const dataCol = cs.getPropertyValue("--data").trim() || "#4F8BFF";
    const badCol = cs.getPropertyValue("--bad").trim();
    const warnCol = cs.getPropertyValue("--warn").trim();

    ctx.fillStyle = bgCol; ctx.fillRect(0, 0, W, H);
    if (samples.length < 2 || !activeChs.length) {
      renderScopeHud(activeChs, cSample, samples, {}, 0);
      drawScrubber();
      return;
    }

    // Compute smart engineering auto-scales per channel
    const scalesByKey = {};
    activeChs.forEach(function (ch) { scalesByKey[ch.key] = computeSmartScale(ch, samples); });

    let padL = 74, padR = 20;
    let overlaidAxes = null;
    if (layoutMode === "overlaid") {
      overlaidAxes = buildOverlaidAxes(activeChs, scalesByKey, W);
      padL = Math.max(54, overlaidAxes.leftAxes.length * overlaidAxes.axisColW + 6);
      padR = Math.max(18, overlaidAxes.rightAxes.length * overlaidAxes.axisColW + 6);
    }
    renderScopeHud(activeChs, cSample, samples, scalesByKey, overlaidAxes ? overlaidAxes.hiddenCount : 0);

    const plotW = Math.max(40, W - padL - padR), plotH = Math.max(40, H - padT - padB);
    lastPlotGeom = { padL: padL, plotW: plotW };

    const t0 = samples[0].t_s, t1 = Math.max(t0 + 0.1, samples[samples.length - 1].t_s);
    const xOfT = function (t) { return padL + ((t - t0) / (t1 - t0)) * plotW; };

    ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
    ctx.font = "10.5px JetBrains Mono, ui-monospace, Menlo, monospace"; ctx.fillStyle = mutedCol;
    const isScrolledTall = H > viewH + 4;
    const xDivs = Math.min(8, Math.max(4, Math.floor(plotW / 105)));
    for (let d = 0; d <= xDivs; d++) {
      const gx = padL + (d / xDivs) * plotW;
      const tLbl = fmtTime(t0 + (d / xDivs) * (t1 - t0));
      ctx.beginPath(); ctx.moveTo(gx, padT); ctx.lineTo(gx, padT + plotH); ctx.stroke();
      ctx.textAlign = d === 0 ? "left" : (d === xDivs ? "right" : "center");
      ctx.fillText(tLbl, gx, H - 8);
      if (isScrolledTall) ctx.fillText(tLbl, gx, 14);
    }
    ctx.textAlign = "left";

    // Drag-to-Zoom selection box
    if (dragStartIdx !== null && dragEndIdx !== null && dragStartIdx !== dragEndIdx) {
      const a = Math.min(dragStartIdx, dragEndIdx), b = Math.max(dragStartIdx, dragEndIdx);
      if (a >= 0 && b < samples.length) {
        const xA = xOfT(samples[a].t_s), xB = xOfT(samples[b].t_s);
        ctx.fillStyle = hexToRgba(dataCol, 0.16);
        ctx.fillRect(xA, padT, xB - xA, plotH);
        ctx.strokeStyle = dataCol; ctx.strokeRect(xA, padT, xB - xA, plotH);
      }
    }

    // Overlaid Mode: Real Adaptive Color-Coded Physical Multi-Y-Axes
    if (layoutMode === "overlaid" && overlaidAxes) {
      const steps = 4;
      for (let g = 0; g <= steps; g++) {
        const gy = padT + (g / steps) * plotH;
        ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(padL + plotW, gy); ctx.stroke();
      }

      const drawAxisCol = function (ax, spineX, side) {
        const isDim = focusedChKey !== null && !ax.chs.some(function (c) { return c.key === focusedChKey; });
        const span = Math.max(1e-6, ax.max - ax.min);
        const col = ax.chs.length > 1 && (!focusedChKey || !ax.chs.some(function (c) { return c.key === focusedChKey; })) ? mutedCol : ax.color;
        ctx.save();
        ctx.globalAlpha = isDim ? 0.30 : 1.0;
        ctx.strokeStyle = ax.chs.length > 1 ? hairCol : hexToRgba(ax.color, 0.55);
        ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(spineX, padT); ctx.lineTo(spineX, padT + plotH); ctx.stroke();

        // Colored Unit Header above spine
        ctx.fillStyle = col;
        ctx.font = "600 9.5px JetBrains Mono, ui-monospace, Menlo, monospace";
        ctx.textAlign = side === "left" ? "right" : "left";
        const labelX = side === "left" ? spineX - 5 : spineX + 5;
        ctx.fillText(ax.unit || "val", labelX, padT - 9);

        ctx.font = "500 9.5px JetBrains Mono, ui-monospace, Menlo, monospace";
        for (let g = 0; g <= steps; g++) {
          const frac = 1 - g / steps;
          const val = ax.min + frac * span;
          const gy = padT + (g / steps) * plotH;
          ctx.strokeStyle = ax.chs.length > 1 ? hairCol : hexToRgba(ax.color, 0.55);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(spineX, gy);
          ctx.lineTo(side === "left" ? spineX - 3.5 : spineX + 3.5, gy);
          ctx.stroke();
          ctx.fillStyle = (g === 0 || g === steps) ? col : mutedCol;
          ctx.fillText(fmtAxisTick(val, span), labelX, gy + 3.2);
        }
        ctx.restore();
      };

      overlaidAxes.leftAxes.forEach(function (ax, i) {
        drawAxisCol(ax, padL - i * overlaidAxes.axisColW, "left");
      });
      overlaidAxes.rightAxes.forEach(function (ax, i) {
        drawAxisCol(ax, padL + plotW + i * overlaidAxes.axisColW, "right");
      });
      ctx.textAlign = "left";
    }

    const fmtVal = function (n) { return Math.abs(n) >= 100 ? n.toFixed(0) : (Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)); };
    const hoverItems = [];

    const drawOrder = activeChs.slice().sort(function (a, b) {
      return (a.key === focusedChKey ? 1 : 0) - (b.key === focusedChKey ? 1 : 0);
    });

    drawOrder.forEach(function (ch) {
      const col = chColor(ch);
      const sc = scalesByKey[ch.key] || { min: ch.min_scale, max: ch.max_scale };
      const isFocused = focusedChKey === ch.key;
      const isDimmed = focusedChKey !== null && !isFocused;
      const stRect = (layoutMode === "stacked" && stackedLayout) ? stackedLayout.rects[ch.key] : null;
      const laneTop = stRect ? (stRect.top + 6) : padT;
      const laneInnerH = stRect ? Math.max(24, stRect.h - 14) : plotH;
      const span = Math.max(1e-6, sc.max - sc.min);
      const yOfV = function (v) { return laneTop + laneInnerH - Math.max(0, Math.min(1, (v - sc.min) / span)) * laneInnerH; };

      if (stRect) {
        // Subtle highlighted backdrop + left color rail when this lane is expanded
        if (stRect.expanded) {
          ctx.fillStyle = hexToRgba(col, 0.045);
          ctx.fillRect(0, stRect.top, W, stRect.h);
          ctx.fillStyle = col;
          ctx.fillRect(0, stRect.top + 2, 3, stRect.h - 4);
        }

        // Expanded lanes get 5 full Y-axis ticks (4 divisions); regular/compact lanes get 2–3 crisp ticks
        const yDivs = stRect.expanded ? 4 : (stRect.h >= 82 ? 2 : 1);
        ctx.save();
        ctx.globalAlpha = isDimmed ? 0.50 : 1.0;
        for (let d = 0; d <= yDivs; d++) {
          const gy = laneTop + (d / yDivs) * laneInnerH;
          if (d > 0 && d < yDivs) {
            ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(padL + plotW, gy); ctx.stroke();
          }
          const val = sc.max - (d / yDivs) * span;
          ctx.fillStyle = d === 0 ? col : mutedCol;
          ctx.font = (d === 0 ? "600 10px" : "500 9.5px") + " JetBrains Mono, ui-monospace, Menlo, monospace";
          const lbl = fmtAxisTick(val, span) + (d === 0 && ch.unit ? " " + ch.unit : "");
          ctx.fillText(lbl, 6, d === 0 ? (laneTop + 10) : (d === yDivs ? (laneTop + laneInnerH) : (gy + 3)));
        }

        ctx.strokeStyle = hairCol; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(padL, stRect.top + stRect.h); ctx.lineTo(padL + plotW, stRect.top + stRect.h); ctx.stroke();

        const latestV = samples[samples.length - 1].values[ch.key];
        ctx.fillStyle = col; ctx.font = (stRect.expanded ? "600 12px" : "600 11px") + " Inter, -apple-system, sans-serif";
        ctx.fillText(shortChName(ch.name) + (latestV !== undefined ? "  ·  " + fmtVal(latestV) + (ch.unit ? " " + ch.unit : "") : ""), padL + 8, laneTop + 12);
        ctx.restore();
      }

      const showWarnLines = (layoutMode === "stacked" || isFocused || activeChs.length === 1);
      if (showWarnLines && ch.warn_low !== null && ch.warn_low >= sc.min && ch.warn_low <= sc.max) {
        const yW = yOfV(ch.warn_low);
        ctx.save(); ctx.strokeStyle = badCol; ctx.globalAlpha = isDimmed ? 0.35 : 0.82; ctx.setLineDash([5, 3]);
        ctx.beginPath(); ctx.moveTo(padL, yW); ctx.lineTo(padL + plotW, yW); ctx.stroke();
        ctx.fillStyle = badCol; ctx.font = "600 10px JetBrains Mono, ui-monospace, Menlo, monospace";
        ctx.textAlign = "right";
        ctx.fillText("MIN " + ch.warn_low + (ch.unit ? " " + ch.unit : ""), padL + plotW - 6, Math.max(laneTop + 12, yW - 4));
        ctx.restore();
      }
      if (showWarnLines && ch.warn_high !== null && ch.warn_high >= sc.min && ch.warn_high <= sc.max) {
        const yH = yOfV(ch.warn_high);
        ctx.save(); ctx.strokeStyle = badCol; ctx.globalAlpha = isDimmed ? 0.35 : 0.82; ctx.setLineDash([5, 3]);
        ctx.beginPath(); ctx.moveTo(padL, yH); ctx.lineTo(padL + plotW, yH); ctx.stroke();
        ctx.fillStyle = badCol; ctx.font = "600 10px JetBrains Mono, ui-monospace, Menlo, monospace";
        ctx.textAlign = "right";
        const lblY = yH < laneTop + 16 ? (yH + 12) : (yH - 4);
        ctx.fillText("MAX " + ch.warn_high + (ch.unit ? " " + ch.unit : ""), padL + plotW - 6, lblY);
        ctx.restore();
      }

      ctx.save();
      ctx.globalAlpha = isDimmed ? (layoutMode === "stacked" ? 0.45 : 0.24) : 1.0;
      ctx.beginPath();
      let firstX = null, lastX = null, lastY = null;
      for (let i = 0; i < samples.length; i++) {
        const v = samples[i].values[ch.key];
        if (v === undefined) continue;
        const x = xOfT(samples[i].t_s), y = yOfV(v);
        if (firstX === null) { ctx.moveTo(x, y); firstX = x; } else ctx.lineTo(x, y);
        lastX = x; lastY = y;
      }
      ctx.strokeStyle = col; ctx.lineWidth = isFocused ? 2.4 : 1.85; ctx.stroke();
      if ((layoutMode === "stacked" || isFocused) && firstX !== null && lastX !== null) {
        ctx.lineTo(lastX, laneTop + laneInnerH); ctx.lineTo(firstX, laneTop + laneInnerH); ctx.closePath();
        const grad = ctx.createLinearGradient(0, laneTop, 0, laneTop + laneInnerH);
        grad.addColorStop(0, hexToRgba(col, isFocused ? 0.16 : 0.13));
        grad.addColorStop(1, hexToRgba(col, 0.0));
        ctx.fillStyle = grad; ctx.fill();
      }
      if (lastX !== null && lastY !== null) {
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(lastX, lastY, isFocused ? 3.8 : 3.0, 0, Math.PI * 2); ctx.fill();
      }

      if (cSample && (hoverIdx !== null || sourceMode !== "live") && cSample.values[ch.key] !== undefined) {
        const vCur = cSample.values[ch.key];
        const cx = xOfT(cSample.t_s), cy = yOfV(vCur);
        ctx.fillStyle = col;
        ctx.strokeStyle = bgCol; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(cx, cy, isFocused ? 5 : 4, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        if (hoverIdx !== null && (!isDimmed || layoutMode === "stacked")) {
          hoverItems.push({ ch: ch, col: col, y: cy, txt: fmtVal(vCur) + (ch.unit ? " " + ch.unit : ""), isFocused: isFocused });
        }
      }
      ctx.restore();
    });

    activeBookmarks().forEach(function (bm) {
      if (bm.t_s < t0 || bm.t_s > t1) return;
      const bx = xOfT(bm.t_s);
      ctx.save(); ctx.strokeStyle = bm.severity === "FAULT" ? badCol : warnCol; ctx.setLineDash([4, 2]);
      ctx.beginPath(); ctx.moveTo(bx, padT); ctx.lineTo(bx, padT + plotH); ctx.stroke();
      ctx.fillStyle = bm.severity === "FAULT" ? badCol : warnCol; ctx.font = "600 10.5px Inter, -apple-system, sans-serif";
      ctx.fillText(bm.label, bx + 6, padT + 14);
      ctx.restore();
    });

    if (cSample && (hoverIdx !== null || sourceMode !== "live")) {
      const cx = xOfT(cSample.t_s);
      ctx.save();
      ctx.strokeStyle = inkCol; ctx.globalAlpha = 0.38; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(cx, padT); ctx.lineTo(cx, padT + plotH); ctx.stroke();
      ctx.restore();

      if (hoverIdx !== null) {
        drawInlineHoverPills(ctx, hoverItems, cx, padL, plotW, padT, plotH, pillBgCol, borderCtrlCol, inkCol, layoutMode === "overlaid");

        // Compact X-axis timestamp pill pinned to visible viewport bottom even when vertically scrolled
        const tLabel = fmtTime(cSample.t_s);
        ctx.save();
        ctx.font = "600 10px JetBrains Mono, ui-monospace, Menlo, monospace";
        const tw = Math.ceil(ctx.measureText(tLabel).width) + 12;
        const tx = Math.max(padL, Math.min(padL + plotW - tw, cx - tw * 0.5));
        const ty = Math.min(H - 22, wrap.scrollTop + viewH - 22);
        ctx.fillStyle = dataCol;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(tx, ty, tw, 17, 3);
        else ctx.rect(tx, ty, tw, 17);
        ctx.fill();
        ctx.fillStyle = "#FFFFFF";
        ctx.textAlign = "center";
        ctx.fillText(tLabel, tx + tw * 0.5, ty + 12);
        ctx.restore();
      }
    }

    drawScrubber();
  }

  function drawScrubber() {
    const wrap = document.getElementById("scrubberWrap"), canvas = document.getElementById("scrubberCanvas");
    if (!wrap || !canvas || wrap.clientWidth < 10) return;
    const dpr = window.devicePixelRatio || 1;
    const W = wrap.clientWidth, H = wrap.clientHeight;
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const all = allSourceSamples();
    if (all.length < 2) { document.getElementById("pbTime").textContent = "00:00.0 / 00:00.0"; return; }
    const t0 = all[0].t_s, t1 = Math.max(t0 + 0.1, all[all.length - 1].t_s);
    const xOf = function (t) { return Math.max(0, Math.min(W, ((t - t0) / (t1 - t0)) * W)); };

    const cs = getComputedStyle(document.documentElement);
    const dataCol = cs.getPropertyValue("--data").trim() || "#4F8BFF";
    const badCol = cs.getPropertyValue("--bad").trim() || "#F43F5E";
    const warnCol = cs.getPropertyValue("--warn").trim() || "#F5C542";
    const accCol = cs.getPropertyValue("--accent").trim() || "#F05A1A";

    // Full-span RPM silhouette
    ctx.fillStyle = hexToRgba(dataCol, 0.22);
    ctx.beginPath(); ctx.moveTo(0, H);
    for (let i = 0; i < all.length; i++) {
      ctx.lineTo(xOf(all[i].t_s), H - Math.min(1, (all[i].values.rpm || 0) / 7000) * (H - 5));
    }
    ctx.lineTo(W, H); ctx.closePath(); ctx.fill();

    // Low-VBAT fault strips
    ctx.fillStyle = hexToRgba(badCol, 0.78);
    for (let i = 0; i < all.length; i++) {
      if ((all[i].values.vbat_v || 13) < 12.4) ctx.fillRect(xOf(all[i].t_s), 0, Math.max(2, W / all.length), 5);
    }

    // Active visible Viewport Window Bracket with Left, Center & Right Drag Handles
    const vis = activeSamples();
    if (vis.length >= 2) {
      const vx0 = xOf(vis[0].t_s), vx1 = xOf(vis[vis.length - 1].t_s);
      const vw = Math.max(18, vx1 - vx0);
      ctx.fillStyle = hexToRgba(dataCol, 0.14);
      ctx.fillRect(vx0, 0, vw, H);
      ctx.strokeStyle = dataCol; ctx.lineWidth = 1.8;
      ctx.strokeRect(vx0 + 1, 1, vw - 2, H - 2);

      const hw = 7;
      ctx.fillStyle = dataCol;
      ctx.fillRect(vx0, 0, hw, H);
      ctx.fillRect(vx0 + vw - hw, 0, hw, H);
      ctx.strokeStyle = "#FFFFFF"; ctx.lineWidth = 1.1;
      [vx0 + 2.5, vx0 + 4.5, vx0 + vw - 4.5, vx0 + vw - 2.5].forEach(function (gx) {
        ctx.beginPath(); ctx.moveTo(gx, 8); ctx.lineTo(gx, H - 8); ctx.stroke();
      });
      const midX = vx0 + vw * 0.5;
      if (vw >= 44) {
        ctx.fillStyle = hexToRgba(dataCol, 0.9);
        ctx.fillRect(midX - 10, H * 0.5 - 4.5, 20, 9);
        ctx.strokeStyle = "#FFFFFF";
        [-4, 0, 4].forEach(function (dx) {
          ctx.beginPath(); ctx.moveTo(midX + dx, H * 0.5 - 2.5); ctx.lineTo(midX + dx, H * 0.5 + 2.5); ctx.stroke();
        });
      }
    }

    // Bookmark ticks
    activeBookmarks().forEach(function (bm) {
      ctx.fillStyle = bm.severity === "FAULT" ? badCol : warnCol;
      ctx.fillRect(xOf(bm.t_s) - 1, 0, 2, H);
    });

    // Playhead cursor
    const idx = sourceMode === "live" ? all.length - 1 : Math.min(replayIdx, all.length - 1);
    ctx.fillStyle = accCol; ctx.fillRect(xOf(all[idx].t_s) - 1.5, 0, 3, H);
    document.getElementById("pbTime").textContent = fmtTime(all[idx].t_s - t0) + " / " + fmtTime(t1 - t0);
  }

  function renderTopology() {
    if (!appState) return;
    const ecus = appState.scan.ecus;
    if (!selectedEcu || !ecus.some(function (e) { return e.descriptor.address === selectedEcu; })) {
      selectedEcu = ecus.length ? ecus[0].descriptor.address : null;
    }
    const byBus = {};
    ecus.forEach(function (e) { if (!byBus[e.descriptor.bus]) byBus[e.descriptor.bus] = []; byBus[e.descriptor.bus].push(e); });
    const buses = Object.keys(byBus);
    let totalRows = 0;
    const busLayout = buses.map(function (b) {
      const rows = Math.ceil(byBus[b].length / 3), startRow = totalRows;
      totalRows += rows;
      return { bus: b, startRow: startRow, rows: rows };
    });

    function wrapTwoLines(text, maxChars) {
      const clean = String(text).replace(/\s*\([^)]*\)\s*/g, " ").replace(/\s+/g, " ").trim();
      if (clean.length <= maxChars) return [clean, ""];
      const words = clean.split(" ");
      let l1 = "", l2 = "";
      words.forEach(function (w) {
        if (!l2 && (l1 ? l1.length + 1 : 0) + w.length <= maxChars) l1 = l1 ? l1 + " " + w : w;
        else if ((l2 ? l2.length + 1 : 0) + w.length <= maxChars) l2 = l2 ? l2 + " " + w : w;
        else if (!l2) l2 = w.slice(0, maxChars - 1) + "…";
      });
      return [l1, l2];
    }

    const svgH = Math.max(280, 100 + totalRows * 114);
    let svg = '<svg viewBox="0 0 744 ' + svgH + '" xmlns="http://www.w3.org/2000/svg">';
    svg += '<rect x="16" y="14" width="188" height="44" rx="5" fill="var(--well)" stroke="var(--border-ctrl)" stroke-width="1.2" />';
    svg += '<circle cx="32" cy="36" r="4" fill="var(--accent)" />';
    svg += '<text x="45" y="33" fill="var(--ink)" font-size="11.5" font-weight="600">OBD-II DLC · Gateway</text>';
    svg += '<text x="45" y="48" fill="var(--subtle)" font-size="9.5" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(fmtMux(appState.telemetry.relay_mux)) + "</text>";
    svg += '<line x1="68" y1="58" x2="68" y2="' + (svgH - 44) + '" stroke="var(--border-strong)" stroke-width="1.6" />';

    busLayout.forEach(function (bl) {
      const y = 94 + bl.startRow * 114;
      svg += '<line x1="68" y1="' + y + '" x2="726" y2="' + y + '" stroke="var(--border-ctrl)" stroke-width="1.4" />';
      svg += '<rect x="82" y="' + (y - 12) + '" width="128" height="24" rx="4" fill="var(--surface-2)" stroke="var(--hairline)" />';
      svg += '<text x="146" y="' + (y + 3.5) + '" text-anchor="middle" fill="var(--muted)" font-size="9.5" font-weight="600" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(fmtBus(bl.bus)) + "</text>";

      byBus[bl.bus].forEach(function (ecu, ei) {
        const col = ei % 3, row = Math.floor(ei / 3);
        const x = 228 + col * 168, ny = y + 16 + row * 102;
        const c = !ecu.responsive ? { s: "var(--subtle)", l: "OFFLINE" }
          : (ecu.dtcs.length ? { s: "var(--bad)", l: ecu.dtcs.length + " FAULT" }
            : (ecu.descriptor.security_gate === "OEM_SFD2_SERMI" ? { s: "var(--warn)", l: "OEM LOCK" } : { s: "var(--ok)", l: "0 DTC · " + ecu.descriptor.ping_ms + "ms" }));
        const sel = ecu.descriptor.address === selectedEcu;
        const lines = wrapTwoLines(ecu.descriptor.name, 22);
        svg += '<g class="ecu-node" data-addr="' + esc(ecu.descriptor.address) + '"><title>' + esc(ecu.descriptor.name) + "</title>";
        if (row === 0) svg += '<line x1="' + (x + 78) + '" y1="' + y + '" x2="' + (x + 78) + '" y2="' + ny + '" stroke="var(--border-ctrl)" stroke-width="1.4" />';
        svg += '<rect class="ecu-box" x="' + x + '" y="' + ny + '" width="156" height="84" rx="5" fill="' + (sel ? "var(--data-bg)" : "var(--surface-2)") + '" stroke="' + (sel ? "var(--data)" : "var(--border-ctrl)") + '" stroke-width="' + (sel ? "2" : "1") + '" />';
        svg += '<rect x="' + (x + 1) + '" y="' + (ny + 7) + '" width="3" height="70" rx="1.5" fill="' + c.s + '" />';
        svg += '<text x="' + (x + 12) + '" y="' + (ny + 19) + '" fill="var(--ink)" font-size="11" font-weight="600" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(ecu.descriptor.address) + " " + esc(ecu.descriptor.short_code) + "</text>";
        svg += '<text x="' + (x + 12) + '" y="' + (ny + 35) + '" fill="var(--muted)" font-size="10">' + esc(lines[0]) + "</text>";
        if (lines[1]) svg += '<text x="' + (x + 12) + '" y="' + (ny + 48) + '" fill="var(--muted)" font-size="10">' + esc(lines[1]) + "</text>";
        svg += '<text x="' + (x + 12) + '" y="' + (ny + 63) + '" fill="var(--subtle)" font-size="9" font-family="JetBrains Mono, ui-monospace, monospace">HW ' + esc(ecu.descriptor.hw_part) + "</text>";
        svg += '<text x="' + (x + 12) + '" y="' + (ny + 77) + '" fill="' + c.s + '" font-size="9.5" font-weight="600" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(c.l) + "</text></g>";
      });
    });
    svg += "</svg>";
    const host = document.getElementById("topologyHost");
    host.innerHTML = svg;
    host.querySelectorAll(".ecu-node").forEach(function (g) {
      g.addEventListener("click", function () { selectedEcu = g.getAttribute("data-addr"); renderTopology(); });
    });

    const box = document.getElementById("inspectorHost");
    const ecu = ecus.find(function (e) { return e.descriptor.address === selectedEcu; });
    if (!ecu) { box.innerHTML = '<div class="muted">Select an ECU node.</div>'; return; }
    const d = ecu.descriptor;
    let html = '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;"><div><h2>' + esc(d.address) + " · " + esc(d.short_code) + " — " + esc(d.name) + '</h2><p class="muted">Req ' + esc(d.address) + " / Resp " + esc(d.response_address) + " · " + esc(d.bus_speed) + " · Ping " + d.ping_ms + " ms</p></div>";
    html += '<span class="tag ' + (d.security_gate === "OEM_SFD2_SERMI" ? "warn" : "off") + '">' + esc(fmtGate(d.security_gate)) + "</span></div>";

    html += '<div class="meta-grid mono">';
    html += '<div class="meta-cell"><label>Hardware Part #</label><strong>' + esc(d.hw_part) + "</strong></div>";
    html += '<div class="meta-cell"><label>Software Version</label><strong>' + esc(d.sw_version) + "</strong></div>";
    html += '<div class="meta-cell"><label>Calibration ID (CALID)</label><strong>' + esc(d.cal_id) + "</strong></div>";
    html += '<div class="meta-cell"><label>Active Coding Block</label><strong>' + esc(ecu.active_coding_hex) + "</strong></div></div>";

    html += "<h3>Diagnostic Trouble Codes (" + ecu.dtcs.length + ")</h3>";
    if (!ecu.responsive) html += '<span class="tag off">ECU UNRESPONSIVE ON BUS</span>';
    else if (!ecu.dtcs.length) html += '<span class="tag ok">0 Faults Stored — Module Healthy</span>';
    else {
      ecu.dtcs.forEach(function (f) {
        const ff = f.freeze_frame || {};
        html += '<div class="dtc-card ' + (f.severity === "PENDING" ? "pending" : "") + '">';
        html += '<div style="display:flex;justify-content:space-between;align-items:center;"><strong class="mono">' + esc(f.code) + "-" + esc(f.failure_type) + " · " + esc(f.description) + '</strong><span class="tag ' + (f.mil_on ? "bad" : "warn") + '">' + esc(f.severity) + (f.mil_on ? " · MIL ON" : "") + "</span></div>";
        html += '<div class="ff-grid mono"><div class="ff-cell">RPM: <strong>' + ff.rpm + '</strong></div><div class="ff-cell">Speed: <strong>' + ff.speed_kmh + ' km/h</strong></div><div class="ff-cell">VBAT: <strong>' + ff.vbat_v + ' V</strong></div>';
        html += '<div class="ff-cell">Coolant: <strong>' + ff.coolant_c + ' °C</strong></div><div class="ff-cell">Odo: <strong>' + ff.odometer_km + ' km</strong></div><div class="ff-cell">Count: <strong>' + ff.occurrences + "x</strong></div></div>";
        if (f.possible_causes && f.possible_causes.length) {
          html += '<ul class="causes-list">' + f.possible_causes.map(function (c) { return "<li>" + esc(c) + "</li>"; }).join("") + "</ul>";
        }
        html += "</div>";
      });
      html += '<button class="btn btn-danger" id="btnClrOne">Clear ' + esc(d.short_code) + " Fault Codes</button>";
    }

    if (d.sample_pids.length) {
      const latest = liveBuffer.length ? liveBuffer[liveBuffer.length - 1] : null;
      const fmtVal = function (n) { return Math.abs(n) >= 100 ? n.toFixed(0) : (Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)); };
      const allKeys = d.sample_pids.map(function (p) { return "oem_" + d.short_code.toLowerCase() + "_" + p.pid.toLowerCase(); });
      html += '<div style="display:flex;justify-content:space-between;align-items:center;margin-top:16px;margin-bottom:8px;">' +
        '<h3 style="margin:0;display:inline-flex;align-items:center;gap:6px;"><span class="led ok"></span>Live Module Measurements</h3>' +
        (d.sample_pids.length > 1 ? '<button class="btn" id="btnPlotAllEcuPids" style="height:26px;padding:0 9px;font-size:11px;">Plot All &rarr;</button>' : "") +
        '</div><table class="data-tbl"><tbody>' + d.sample_pids.map(function (p, idx) {
          const chKey = allKeys[idx];
          const liveV = latest && latest.values[chKey] !== undefined ? latest.values[chKey] : p.value;
          const tipParts = [];
          if (p.formula) tipParts.push("Formula: " + p.formula);
          if (p.provenance && p.provenance.confidence) tipParts.push(fmtConf(p.provenance.confidence));
          const tipAttr = tipParts.length ? (' title="' + esc(tipParts.join(" · ")) + '"') : "";
          const plotted = plottedKeys.has(chKey);
          return "<tr" + tipAttr + '><td class="mono muted" style="font-size:11px;">' + esc(p.pid) + "</td><td>" + esc(p.name) +
            '</td><td class="mono" style="text-align:right;white-space:nowrap;"><strong data-pid-ch="' + esc(chKey) + '" data-pid-unit="' + esc(p.unit) + '">' + esc(fmtVal(liveV)) + (p.unit ? " " + esc(p.unit) : "") + '</strong></td>' +
            '<td style="text-align:right;width:1%;white-space:nowrap;"><button class="btn pid-plot-btn' + (plotted ? " active" : "") + '" data-plot-ch="' + esc(chKey) + '" style="height:25px;padding:0 8px;font-size:10.5px;">' + (plotted ? "View &rarr;" : "Plot &rarr;") + "</button></td></tr>";
        }).join("") + "</tbody></table>";
    }
    html += renderProvenanceFooter(d.provenance);
    box.innerHTML = html;
    const bClr = document.getElementById("btnClrOne");
    if (bClr) bClr.addEventListener("click", async function () {
      const r = await api("/api/v1/dtcs/clear", { ecu_address: d.address });
      appState = r.state; renderAllStatic(); showToast("Cleared DTCs on " + d.short_code, true);
    });
    const bPlotAll = document.getElementById("btnPlotAllEcuPids");
    if (bPlotAll) bPlotAll.addEventListener("click", function () {
      const keys = d.sample_pids.map(function (p) { return "oem_" + d.short_code.toLowerCase() + "_" + p.pid.toLowerCase(); });
      openTelemetryForChannels(keys, keys[0]);
      showToast("Added " + keys.length + " " + d.short_code + " measurements to Live Telemetry.", true);
    });
    box.querySelectorAll(".pid-plot-btn").forEach(function (b) {
      b.addEventListener("click", function () {
        const k = b.getAttribute("data-plot-ch");
        openTelemetryForChannels([k], k);
      });
    });
  }

  function updateInspectorLivePids() {
    const latest = liveBuffer.length ? liveBuffer[liveBuffer.length - 1] : null;
    if (!latest) return;
    const host = document.getElementById("inspectorHost");
    if (!host) return;
    const fmtVal = function (n) { return Math.abs(n) >= 100 ? n.toFixed(0) : (Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)); };
    host.querySelectorAll("[data-pid-ch]").forEach(function (el) {
      const k = el.getAttribute("data-pid-ch");
      const v = latest.values[k];
      if (v !== undefined) {
        const unit = el.getAttribute("data-pid-unit") || "";
        el.textContent = fmtVal(v) + (unit ? " " + unit : "");
      }
    });
  }

  function openTelemetryForChannels(keys, focusKey) {
    keys.forEach(function (k) {
      if (channels.some(function (c) { return c.key === k; })) plottedKeys.add(k);
    });
    if (focusKey && plottedKeys.has(focusKey)) {
      focusedChKey = focusKey;
      scrollToFocusedLane = layoutMode === "stacked";
    }
    const telTab = document.querySelector('.nav-tab[data-view="telemetry"]');
    if (telTab) telTab.click();
    renderChannelSidebar();
    drawCharts();
  }

  function wfListBadge(it) {
    const p = appState && appState.procedure;
    if (p && p.workflow_id === it.definition.id && p.can_abort) {
      if (p.allow_while_moving) return { cls: "cobalt", text: "ROAD CAL" };
      if (p.phase === "WAITING_USER" || p.phase === "PAUSED_CRITERIA") return { cls: "warn", text: "ACTION" };
      return { cls: "cobalt", text: "RUNNING" };
    }
    return {
      cls: it.evaluation.allowed ? "ok" : "warn",
      text: it.evaluation.allowed ? "READY" : fmtDeny(it.evaluation.deny_code)
    };
  }

  function renderWorkflowPreconditionsOnly() {
    if (!appState || !selectedWfId) return;
    const item = appState.workflows.find(function (it) { return it.definition.id === selectedWfId; });
    const ul = document.getElementById("wfPrecondList");
    const btn = document.getElementById("btnExecSelectedWf");
    const preWrap = document.getElementById("wfPreStartWrap");
    if (!item) return;
    const w = item.definition;
    const isGuided = Boolean(w.procedure_steps && w.procedure_steps.length);
    const ev = item.evaluation;
    const p = appState.procedure;
    const hasProcHere = Boolean(p && p.workflow_id === w.id);
    if (preWrap) preWrap.classList.toggle("hidden", hasProcHere);
    if (ul) {
      ul.innerHTML = ev.checks.map(function (c) {
        const mTxt = GATE_LABELS[c.measured] ? fmtGate(c.measured) : c.measured;
        return '<li class="' + (c.passed ? "" : "fail") + '"><div class="chk-left">' + (c.passed ? ICO.check : ICO.alert) + "<div><strong>" + esc(c.label) + "</strong>" + (c.remediation ? '<span class="fix-sub">' + esc(c.remediation) + "</span>" : "") + '</div></div><span class="mono">' + esc(mTxt) + "</span></li>";
      }).join("");
    }
    const stepRail = document.getElementById("wfStepRail");
    if (stepRail) {
      stepRail.innerHTML =
        '<div class="step-chip ' + (ev.allowed ? "done" : "cur") + '"><span class="step-num">1</span>Preconditions</div>' +
        '<div class="step-chip ' + (ev.allowed ? "cur" : "") + '"><span class="step-num">2</span>Auto-Backup (CRC-32)</div>' +
        '<div class="step-chip"><span class="step-num">3</span>' + (isGuided ? ("Guided Routine (" + w.procedure_steps.length + " steps)") : "Write &amp; Verify") + "</div>";
    }
    if (btn) {
      const procActiveHere = Boolean(hasProcHere && p.can_abort);
      btn.className = "btn " + (ev.allowed ? "btn-primary" : "btn-danger");
      btn.disabled = procActiveHere;
      btn.innerHTML = procActiveHere
        ? "Guided Procedure Running…"
        : (ev.allowed ? (isGuided ? "Backup &amp; Start Guided Procedure" : "Backup &amp; Execute") : ("Blocked — " + esc(fmtDeny(ev.deny_code))));
    }
    // Also refresh badges on left workflow list items without rebuilding focus
    appState.workflows.forEach(function (it) {
      const badge = document.querySelector('.wf-item[data-wf="' + it.definition.id + '"] .wf-ready-tag');
      if (badge) {
        const b = wfListBadge(it);
        badge.className = "tag wf-ready-tag " + b.cls;
        badge.textContent = b.text;
      }
    });
  }

  let lastProcRenderSig = "";
  function renderActiveProcedureLive(force) {
    const host = document.getElementById("wfProcedureHost");
    const preWrap = document.getElementById("wfPreStartWrap");
    if (!host || !appState) return;
    const p = appState.procedure;
    const hasProcHere = Boolean(p && p.workflow_id === selectedWfId);
    if (preWrap) preWrap.classList.toggle("hidden", hasProcHere);
    if (!hasProcHere) {
      if (host.innerHTML) { host.innerHTML = ""; lastProcRenderSig = ""; }
      return;
    }
    const sig = JSON.stringify([
      p.session_id, p.phase, p.step_index, p.step_progress_pct, p.overall_progress_pct,
      p.guidance, p.poll_count, p.tester_present_count, p.uds_last_frame, p.criteria_status
    ]);
    if (!force && sig === lastProcRenderSig) return;
    lastProcRenderSig = sig;

    const phaseMap = {
      WAITING_USER: { cls: "warn", tag: "warn", lbl: "ACTION REQUIRED" },
      POLLING_ECU: { cls: "", tag: "cobalt", lbl: p.allow_while_moving ? "ROAD CALIBRATION ACTIVE" : "ECU ROUTINE RUNNING" },
      PAUSED_CRITERIA: { cls: "warn", tag: "warn", lbl: p.allow_while_moving ? "WAITING FOR ROAD SPEED" : "WAITING FOR CONDITIONS" },
      COMPLETED: { cls: "done", tag: "ok", lbl: "COMPLETED & VERIFIED" },
      ABORTED: { cls: "err", tag: "bad", lbl: "ABORTED (0x31 0x02)" },
      FAILED: { cls: "err", tag: "bad", lbl: "STOPPED / FAILED" }
    };
    const pm = phaseMap[p.phase] || { cls: "", tag: "cobalt", lbl: p.phase };
    const stepKindLbl = STEP_KIND_LABELS[p.current_step_kind] || p.current_step_kind;

    let h = '<div class="proc-panel ' + pm.cls + '">';
    h += '<div class="proc-head"><div><strong style="font-size:13px;">Guided Procedure · Step ' + (p.step_index + 1) + " / " + p.total_steps + '</strong>';
    if (p.real_world_duration) h += ' <span class="muted mono" style="font-size:11px;">(' + esc(p.real_world_duration) + ")</span>";
    h += '</div><div style="display:flex;align-items:center;gap:8px;"><span class="mono" style="font-size:11.5px;font-weight:600;">' + p.overall_progress_pct.toFixed(0) + '%</span><span class="tag ' + pm.tag + '">' + esc(pm.lbl) + "</span></div></div>";
    h += '<div class="proc-bar-track"><div class="proc-bar-fill" style="width:' + Math.max(2, p.overall_progress_pct).toFixed(1) + '%;"></div></div>';

    h += '<div class="proc-timeline">' + (p.steps_summary || []).map(function (st, i) {
      const glyph = st.status === "done" ? "✓" : (st.status === "active" ? "●" : (st.status === "aborted" || st.status === "failed" ? "✕" : String(i + 1)));
      return '<span class="proc-step-pill ' + esc(st.status) + '"><span class="mono">' + glyph + "</span>" + esc(st.title) + "</span>";
    }).join("") + "</div>";

    h += '<div class="proc-active-box">';
    h += '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;"><strong>' + esc(p.current_step_title) + '</strong><span class="mono muted" style="font-size:11px;">' + esc(stepKindLbl) + "</span></div>";
    h += '<p style="margin:0;font-size:12.5px;line-height:1.55;">' + esc(p.instruction) + "</p>";
    if (p.safety_warning) h += '<div class="proc-warn"><strong>Safety Notice:</strong> ' + esc(p.safety_warning) + "</div>";
    if (p.guidance && p.guidance !== p.instruction) {
      h += '<div class="proc-guidance">' + esc(p.guidance) + "</div>";
    }

    if (p.criteria_status && p.criteria_status.length) {
      h += '<div class="proc-criteria-grid">' + p.criteria_status.map(function (c) {
        const curTxt = c.current === null ? "—" : (c.current + (c.unit ? " " + c.unit : ""));
        return '<div class="proc-crit-card ' + (c.met ? "ok" : "fail") + '"><div><strong>' + esc(c.label) + '</strong><div class="muted mono" style="font-size:10px;">Target: ' + esc(c.target) + '</div></div><span class="mono"><strong>' + esc(curTxt) + "</strong> " + (c.met ? "✓" : "…") + "</span></div>";
      }).join("") + "</div>";
    }

    h += '<div class="btn-row" style="margin-top:4px;">';
    if (p.can_confirm) {
      const criteriaBlocked = (p.criteria_status || []).some(function (c) { return !c.met; });
      h += '<button id="btnProcConfirm" class="btn btn-primary" style="height:38px;padding:0 18px;"' + (criteriaBlocked ? " disabled" : "") + ">" + esc(p.action_label || "Continue") + "</button>";
    }
    if (p.can_abort) {
      h += '<button id="btnProcAbort" class="btn btn-danger" style="height:38px;padding:0 16px;">Abort Routine (0x31 0x02)</button>';
    }
    if (!p.can_abort) {
      if (p.vault_slot !== null && p.vault_slot !== undefined) {
        h += '<button id="btnProcRollback" class="btn" data-slot="' + p.vault_slot + '">Restore Backup #' + p.vault_slot + "</button>";
      }
      h += '<button id="btnProcClear" class="btn">Close Summary</button>';
    }
    h += "</div>";
    if (p.result_message && !p.can_abort) {
      h += '<div class="mono" style="font-size:11.5px;color:var(--muted);">' + esc(p.result_message) + "</div>";
    }
    h += '<div class="proc-wire mono"><span>' + esc(p.uds_last_frame || "Session ready") + '</span><span>0x31 0x03 Polls: ' + p.poll_count + " · 0x3E Keep-Alive: " + p.tester_present_count + " · " + p.elapsed_s.toFixed(1) + "s</span></div>";
    h += "</div></div>";

    host.innerHTML = h;

    const bConf = document.getElementById("btnProcConfirm");
    if (bConf) bConf.addEventListener("click", async function () {
      try {
        const r = await api("/api/v1/procedure/confirm", {});
        appState = r.state; renderWorkflowPreconditionsOnly(); renderActiveProcedureLive(true);
        if (r.procedure && r.procedure.phase === "COMPLETED") { renderAllStatic(); showToast(r.procedure.result_message, true); }
      } catch (err) { showToast(err.message || String(err), false); }
    });
    const bAbort = document.getElementById("btnProcAbort");
    if (bAbort) bAbort.addEventListener("click", async function () {
      try {
        const r = await api("/api/v1/procedure/abort", { reason: "Aborted by technician from workbench" });
        appState = r.state; renderAllStatic(); showToast("Procedure stopped via UDS 0x31 0x02.", false);
      } catch (err) { showToast(err.message || String(err), false); }
    });
    const bClr = document.getElementById("btnProcClear");
    if (bClr) bClr.addEventListener("click", async function () {
      try {
        const r = await api("/api/v1/procedure/clear", {});
        appState = r.state; lastProcRenderSig = ""; renderAllStatic();
      } catch (err) { showToast(err.message || String(err), false); }
    });
    const bRb = document.getElementById("btnProcRollback");
    if (bRb) bRb.addEventListener("click", async function () {
      try {
        const r = await api("/api/v1/vault/rollback", { slot: Number(bRb.getAttribute("data-slot")) });
        appState = r.state; renderAllStatic(); showToast(r.result.message, r.result.ok);
      } catch (err) { showToast(err.message || String(err), false); }
    });
  }

  function renderWorkflows() {
    if (!appState) return;
    const allWfs = appState.workflows;
    const catCounts = {};
    allWfs.forEach(function (it) { catCounts[it.definition.category] = (catCounts[it.definition.category] || 0) + 1; });
    const catSel = document.getElementById("wfCategorySelect");
    const optsHtml = '<option value="ALL">All Categories (' + allWfs.length + ")</option>" +
      Object.keys(catCounts).map(function (c) { return '<option value="' + esc(c) + '">' + esc(c) + " (" + catCounts[c] + ")</option>"; }).join("");
    if (catSel.innerHTML !== optsHtml) catSel.innerHTML = optsHtml;
    catSel.value = selectedWfCategory;

    const commSel = document.getElementById("wfCommunitySelect");
    if (commSel) commSel.value = selectedWfCommunity;

    const q = wfSearchQuery.trim().toLowerCase();
    const filtered = allWfs.filter(function (it) {
      const w = it.definition;
      const st = (it.community && it.community.status) || "UNTESTED";
      if (selectedWfCategory !== "ALL" && w.category !== selectedWfCategory) return false;
      if (selectedWfCommunity !== "ALL" && st !== selectedWfCommunity) return false;
      if (q && (w.title + " " + w.summary + " " + w.category + " " + w.ecu_address + " " + w.id).toLowerCase().indexOf(q) === -1) return false;
      return true;
    });

    document.getElementById("wfMatchCount").textContent = filtered.length + " / " + allWfs.length;
    document.getElementById("btnWfReset").classList.toggle("hidden", selectedWfCategory === "ALL" && selectedWfCommunity === "ALL" && !q);

    if (!selectedWfId || !filtered.some(function (it) { return it.definition.id === selectedWfId; })) {
      selectedWfId = filtered.length ? filtered[0].definition.id : null;
    }

    const listHost = document.getElementById("wfList");
    if (!filtered.length) {
      listHost.innerHTML = '<div class="muted" style="padding:14px 6px;text-align:center;">No matching procedures.</div>';
    } else {
      listHost.innerHTML = filtered.map(function (it) {
        const w = it.definition;
        const b = wfListBadge(it);
        const cm = communityBadgeMeta(it.community);
        const guidedTxt = (w.procedure_steps && w.procedure_steps.length) ? (" · Guided (" + w.procedure_steps.length + " steps)") : "";
        return '<button class="wf-item ' + (w.id === selectedWfId ? "active" : "") + '" data-wf="' + esc(w.id) + '">' +
          '<div class="wf-item-top"><span>' + esc(w.title) + '</span><span class="tag wf-ready-tag ' + b.cls + '">' + esc(b.text) + "</span></div>" +
          '<div class="wf-item-sub"><span class="comm-pill ' + cm.cls + ' mono">' + esc(cm.shortText) + "</span> · " + esc(w.category) + " · ECU " + esc(w.ecu_address) + guidedTxt + "</div></button>";
      }).join("");
    }
    listHost.querySelectorAll("[data-wf]").forEach(function (b) {
      b.addEventListener("click", function () { selectedWfId = b.getAttribute("data-wf"); lastExecReceipt = null; renderWorkflows(); });
    });

    const detailHost = document.getElementById("wfDetailHost");
    const item = filtered.find(function (it) { return it.definition.id === selectedWfId; });
    if (!item) { detailHost.innerHTML = '<div class="muted">Select a procedure.</div>'; return; }
    const w = item.definition, ev = item.evaluation, comm = item.community;
    const cmDetail = communityBadgeMeta(comm);

    let h = "";
    if (appState.procedure && appState.procedure.can_abort && appState.procedure.workflow_id !== w.id) {
      h += '<div class="proc-banner"><span><strong>Active Guided Procedure:</strong> ' + esc(appState.procedure.workflow_title) + ' (' + esc(appState.procedure.phase) + ')</span><button id="btnJumpActiveProc" class="btn btn-primary" style="height:28px;padding:0 12px;">Return to Active Procedure</button></div>';
    }
    h += '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;"><div><h2>' + esc(w.title) + '</h2><p class="muted">' + esc(w.summary) + "</p></div>";
    h += '<div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;">';
    h += '<span class="comm-pill ' + cmDetail.cls + ' mono">' + esc(cmDetail.text) + "</span>";
    if (w.procedure_steps && w.procedure_steps.length) h += '<span class="tag ok">Guided · ' + w.procedure_steps.length + " steps</span>";
    h += '<span class="tag ' + (w.security_gate === "OEM_SFD2_SERMI" ? "warn" : "off") + '">' + esc(fmtGate(w.security_gate)) + "</span></div></div>";
    h += '<div class="meta-grid mono"><div class="meta-cell"><label>Target Module</label><strong>' + esc(w.ecu_address) + '</strong></div><div class="meta-cell"><label>UDS Service &amp; Block</label><strong>0x' + w.uds_service.toString(16).toUpperCase() + " · " + esc(w.coding_block_id) + "</strong></div></div>";

    // Active guided procedure panel sits at the very top (above the fold) and hides stale pre-start preconditions!
    h += '<div id="wfProcedureHost"></div>';

    h += '<div id="wfPreStartWrap">';
    h += '<div id="wfStepRail" class="step-rail"></div>';
    if (w.params && w.params.length) {
      h += "<h3>Parameters</h3><div class='param-grid'>";
      w.params.forEach(function (p) {
        h += '<label class="param-field">' + esc(p.label) + '<input class="ctrl-input mono wf-param-in" data-pkey="' + esc(p.key) + '" type="' + esc(p.input_type) + '" value="' + esc(p.default_value) + '" placeholder="' + esc(p.placeholder) + '" /></label>';
      });
      h += "</div>";
    }
    h += '<h3>Live Preconditions</h3><ul id="wfPrecondList" class="chk-list"></ul>';

    const pt = appState.passthrough || { enabled: false, active_challenges: {}, unlocked_ecus: {} };
    if (w.security_gate === "OEM_SFD2_SERMI" && !pt.unlocked_ecus[w.ecu_address]) {
      const ch = pt.active_challenges[w.ecu_address] || "";
      h += '<div class="pt-box"><strong>Authorized OEM / EU SERMI Access Required</strong><div class="pt-split">';
      h += '<div class="pt-col"><h3>Option 1 · Official OEM Software (Pass-Through)</h3><p class="muted">Bridge SafeBridge VCI to ' + esc(pt.portal_name) + ' via J2534 / DoIP with 12.4 V battery guard active.</p>';
      h += '<div class="btn-row"><button id="btnWfPtToggle" class="btn ' + (pt.enabled ? "btn-danger" : "btn-primary") + '">' + (pt.enabled ? "Exit Pass-Through Mode" : "Enable Pass-Through Mode") + "</button>";
      h += '<a class="btn" href="' + esc(pt.portal_url) + '" target="_blank" rel="noopener">' + esc(pt.portal_name) + " &nearr;</a></div></div>";
      h += '<div class="pt-col"><h3>Option 2 · Signed Challenge / Unlock Token</h3><div class="btn-row"><button id="btnReadChallenge" class="btn">1. Read ECU Challenge</button></div>';
      if (ch) h += '<div class="code-box mono" style="font-size:11px;word-break:break-all;">Challenge: ' + esc(ch) + "</div>";
      h += '<div style="display:flex;gap:8px;"><input id="inpUnlockToken" class="ctrl-input mono" placeholder="Paste signed OEM unlock token..." /><button id="btnSubmitToken" class="btn btn-primary">Unlock</button></div></div></div></div>';
    }

    h += '<div class="btn-row"><button id="btnExecSelectedWf" class="btn ' + (ev.allowed ? "btn-primary" : "btn-danger") + '" style="height:42px;padding:0 22px;"></button></div>';
    if (w.steps && w.steps.length) {
      h += '<details class="steps-disclosure"><summary>Preview procedure steps (' + w.steps.length + ')</summary><ol>' + w.steps.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ol></details>";
    }
    h += "</div>";

    if (lastExecReceipt && lastExecReceipt.wfId === w.id) {
      const r = lastExecReceipt.result;
      h += '<div class="exec-receipt ' + (r.ok ? "" : "err") + '"><strong>' + (r.ok ? "✓ Completed — Backup Saved" : "✗ Blocked") + "</strong>";
      h += '<div class="mono" style="margin-top:6px;">' + esc(r.message) + "</div>";
      if (r.ok && r.vault_slot !== null) {
        h += '<div class="mono" style="margin-top:4px;font-size:11px;">Backup #' + r.vault_slot + ": " + esc(r.previous_coding_hex) + " → Written: " + esc(r.new_coding_hex) + "</div>";
        h += '<button class="btn" id="btnQuickRollback" data-slot="' + r.vault_slot + '" style="margin-top:10px;">Restore Backup #' + r.vault_slot + "</button>";
      }
      h += "</div>";
    }

    h += renderCommunityPanel(w, comm);
    h += renderProvenanceFooter(w.provenance);
    detailHost.innerHTML = h;
    renderWorkflowPreconditionsOnly();
    renderActiveProcedureLive(true);

    const btnOfflineRep = document.getElementById("btnCopyOfflineReport");
    if (btnOfflineRep) {
      btnOfflineRep.addEventListener("click", function () {
        const vp = maskVinPrefix(appState && appState.scan && appState.scan.vin);
        const txt = "VIN (first 10): " + (vp || "<your 10-char VIN>") + "\nProcedure: " + w.id + "\nResult: Works on Vehicle\nSubmit URL: " + buildCommunityReportUrl(w, true, "Works on Vehicle");
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(txt).then(function () { showToast("Offline report copied to clipboard.", true); }).catch(function () { showToast(txt, true); });
        } else {
          showToast("Offline report ready for " + w.id, true);
        }
      });
    }

    const bJump = document.getElementById("btnJumpActiveProc");
    if (bJump) bJump.addEventListener("click", function () {
      selectedWfCategory = "ALL"; wfSearchQuery = ""; document.getElementById("wfSearchInput").value = "";
      selectedWfId = appState.procedure.workflow_id; renderWorkflows();
    });

    document.getElementById("btnExecSelectedWf").addEventListener("click", async function () {
      try {
        const params = {};
        detailHost.querySelectorAll(".wf-param-in").forEach(function (inp) { params[inp.getAttribute("data-pkey")] = inp.value; });
        const payload = { workflow_id: w.id, params: params };
        if (params.target_odometer_km) {
          payload.target_odometer_km = Number(params.target_odometer_km);
        }
        if (w.procedure_steps && w.procedure_steps.length) {
          const r = await api("/api/v1/procedure/start", payload);
          appState = r.state; lastExecReceipt = null;
          renderAllStatic();
          const ph = document.getElementById("wfProcedureHost");
          if (ph) ph.scrollIntoView({ behavior: "smooth", block: "nearest" });
          const okStart = r.procedure && r.procedure.phase !== "FAILED";
          showToast(okStart ? ("Started guided procedure: " + w.title) : r.procedure.result_message, okStart);
        } else {
          const r = await api("/api/v1/workflow/execute", payload);
          appState = r.state; lastExecReceipt = { wfId: w.id, result: r.result };
          renderAllStatic(); showToast(r.result.message, r.result.ok);
        }
      } catch (err) {
        showToast(err.message || String(err), false);
      }
    });
    const qrb = document.getElementById("btnQuickRollback");
    if (qrb) qrb.addEventListener("click", async function () {
      const r = await api("/api/v1/vault/rollback", { slot: Number(qrb.getAttribute("data-slot")) });
      appState = r.state; lastExecReceipt = { wfId: w.id, result: r.result };
      renderAllStatic(); showToast(r.result.message, r.result.ok);
    });
    const bPt = document.getElementById("btnWfPtToggle");
    if (bPt) bPt.addEventListener("click", async function () {
      const next = !(appState.passthrough && appState.passthrough.enabled);
      const r = await api("/api/v1/passthrough/mode", { enabled: next, protocol: "J2534_DOIP" });
      appState = r.state; renderAllStatic(); showToast(next ? "Pass-Through Mode ENABLED." : "Pass-Through Mode disabled.", true);
    });
    const bCh = document.getElementById("btnReadChallenge");
    if (bCh) bCh.addEventListener("click", async function () {
      const r = await api("/api/v1/passthrough/challenge", { ecu_address: w.ecu_address });
      appState = r.state; renderAllStatic(); showToast("Read challenge from ECU " + w.ecu_address + ".", true);
    });
    const bTok = document.getElementById("btnSubmitToken");
    if (bTok) bTok.addEventListener("click", async function () {
      const tok = document.getElementById("inpUnlockToken").value.trim();
      if (!tok) return;
      const r = await api("/api/v1/passthrough/token", { ecu_address: w.ecu_address, token: tok });
      appState = r.state; renderAllStatic(); showToast(r.message, r.ok);
    });
  }

  function renderUploadReview(info) {
    const box = document.getElementById("uploadReviewCard");
    if (!info) { box.classList.add("hidden"); box.innerHTML = ""; return; }
    box.classList.remove("hidden");
    let h = '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;"><strong>Uploaded Backup Verification</strong><button id="btnCancelUpload" class="btn" style="height:28px;padding:0 10px;">Close</button></div>';
    if (!info.valid) {
      h += '<div class="exec-receipt err" style="margin-top:10px;"><strong>✗ REJECTED — ' + esc(info.error) + "</strong></div>";
      box.innerHTML = h;
      document.getElementById("btnCancelUpload").addEventListener("click", function () { pendingUploadDoc = null; renderUploadReview(null); });
      return;
    }
    h += '<div class="btn-row" style="margin-top:10px;"><span class="tag ok">✓ CRC-32 &amp; SHA-256 Verified</span>';
    h += '<span class="tag ' + (info.vin_match ? "ok" : "warn") + '">' + (info.vin_match ? "✓ VIN Matches" : "⚠ VIN Mismatch (" + esc(info.file_vin) + ")") + "</span>";
    h += '<span class="tag ' + (info.hw_match ? "ok" : "warn") + '">' + (info.hw_match ? "✓ HW Part Matches" : "⚠ Different HW Part") + "</span>";
    h += '<span class="tag ' + (info.ecu_online ? "ok" : "bad") + '">' + (info.ecu_online ? "✓ ECU " + esc(info.ecu_address) + " Online" : "✗ ECU Offline") + "</span></div>";
    h += '<div class="diff-box mono"><div class="diff-pane"><label>Current ECU ' + esc(info.ecu_address) + " Coding</label><strong>" + esc(info.current_coding_hex) + '</strong></div><div class="diff-pane"><label>Backup File Coding (' + esc(info.block_id) + ")</label><strong>" + esc(info.backup_coding_hex) + "</strong></div></div>";
    if (!info.vin_match) h += '<label class="switch-lbl" style="margin-bottom:10px;color:var(--warn);"><input type="checkbox" id="chkAllowVinMismatch" /><span class="sw-track"></span><span>Confirm cross-VIN restore</span></label>';
    h += '<div class="btn-row"><button id="btnImportOnly" class="btn">Save to Backups List</button><button id="btnUploadRestore" class="btn btn-primary"' + (info.ecu_online ? "" : " disabled") + ">Backup Current &amp; Restore to ECU</button></div>";
    box.innerHTML = h;
    document.getElementById("btnCancelUpload").addEventListener("click", function () { pendingUploadDoc = null; renderUploadReview(null); });
    document.getElementById("btnImportOnly").addEventListener("click", async function () {
      const r = await api("/api/v1/vault/upload_restore", { backup: pendingUploadDoc, restore_to_ecu: false });
      appState = r.state; pendingUploadDoc = null; renderUploadReview(null); renderAllStatic(); showToast(r.result.message, r.result.ok);
    });
    document.getElementById("btnUploadRestore").addEventListener("click", async function () {
      const ov = document.getElementById("chkAllowVinMismatch");
      const r = await api("/api/v1/vault/upload_restore", { backup: pendingUploadDoc, restore_to_ecu: true, allow_vin_mismatch: ov ? ov.checked : false });
      appState = r.state; if (r.result.ok) { pendingUploadDoc = null; renderUploadReview(null); }
      renderAllStatic(); showToast(r.result.message, r.result.ok);
    });
  }

  async function handleBackupFile(file) {
    if (!file) return;
    try {
      const doc = JSON.parse(await file.text());
      pendingUploadDoc = doc;
      const r = await api("/api/v1/vault/inspect_upload", { backup: doc });
      renderUploadReview(r.inspection);
    } catch (e) {
      renderUploadReview({ valid: false, error: "Invalid JSON backup file: " + e.message });
    }
  }

  function renderVault() {
    if (!appState) return;
    const tb = document.getElementById("vaultBody");
    if (!appState.snapshots.length) {
      tb.innerHTML = '<tr><td colspan="9" class="muted">No backups yet. Backups are saved automatically before writes, or upload a <code>.sbbak.json</code> file above.</td></tr>';
      return;
    }
    tb.innerHTML = appState.snapshots.map(function (s) {
      return '<tr><td class="mono">#' + s.slot + '</td><td class="mono">' + esc(s.vin) + '</td><td class="mono">' + esc(s.ecu_address) + '</td><td class="mono">' + esc(s.hw_part || "—") + '</td><td class="mono">' + esc(s.block_id) + '</td><td class="mono"><strong>' + esc(s.payload_hex) + '</strong></td><td class="mono">' + esc(s.crc32_hex) + "</td><td>" + esc(s.reason) + '</td><td><div class="btn-row">' +
        '<button class="btn rb-btn" style="height:30px;padding:0 11px;" data-slot="' + s.slot + '">Restore</button>' +
        '<a class="btn" style="height:30px;padding:0 11px;" href="/api/v1/vault/' + s.slot + '.sbbak.json" download>Download</a>' +
        '<button class="btn btn-danger del-btn" style="height:30px;padding:0 11px;" data-slot="' + s.slot + '">Delete</button></div></td></tr>';
    }).join("");
    tb.querySelectorAll(".rb-btn").forEach(function (b) {
      b.addEventListener("click", async function () {
        const r = await api("/api/v1/vault/rollback", { slot: Number(b.getAttribute("data-slot")) });
        appState = r.state; renderAllStatic(); showToast(r.result.message, r.result.ok);
      });
    });
    tb.querySelectorAll(".del-btn").forEach(function (b) {
      b.addEventListener("click", async function () {
        const slot = Number(b.getAttribute("data-slot"));
        const r = await api("/api/v1/vault/delete", { slot: slot });
        appState = r.state; renderAllStatic(); showToast("Deleted backup #" + slot + ".", r.ok);
      });
    });
  }

  function syncWifiModeFields() {
    const isAp = document.getElementById("cfgWifiMode").value === "AP";
    document.getElementById("wifiApFields").classList.toggle("hidden", !isAp);
    document.getElementById("wifiClientFields").classList.toggle("hidden", isAp);
  }

  function syncBusAutoFields() {
    const isAuto = document.getElementById("cfgBusAuto").checked;
    document.getElementById("muxAutoNote").classList.toggle("hidden", !isAuto);
    document.getElementById("muxManualWrap").classList.toggle("hidden", isAuto);
  }

  function renderSettingsAndPacks() {
    if (!appState) return;
    const cfg = appState.settings || {};
    document.getElementById("cfgWifiOn").checked = Boolean(cfg.wifi_enabled);
    document.getElementById("cfgWifiMode").value = cfg.wifi_mode || "AP";
    document.getElementById("cfgWifiSsid").value = cfg.wifi_ssid || "SafeBridge-VCI";
    document.getElementById("cfgWifiPass").value = cfg.wifi_password || "";
    document.getElementById("cfgWifiClientSsid").value = cfg.wifi_client_ssid || "";
    document.getElementById("cfgWifiClientPass").value = cfg.wifi_client_password || "";
    document.getElementById("cfgWifiDhcp").checked = cfg.wifi_client_dhcp !== false;
    document.getElementById("cfgWifiClientIp").value = cfg.wifi_client_ip || "192.168.1.142";
    document.getElementById("cfgWifiCh").value = String(cfg.wifi_channel || 6);
    document.getElementById("cfgWifiSec").value = cfg.wifi_security || "WPA3-SAE";
    document.getElementById("cfgWifiIp").textContent = cfg.wifi_ip || "192.168.4.1";
    document.getElementById("cfgBleOn").checked = Boolean(cfg.ble_enabled);
    document.getElementById("cfgBleName").value = cfg.ble_name || "SafeBridge VCI";
    document.getElementById("cfgBlePair").value = cfg.ble_pairing || "Numeric Comparison";
    document.getElementById("cfgUsbMode").value = cfg.usbc_mode || "DIAGNOSTICS";
    document.getElementById("cfgBusAuto").checked = cfg.bus_auto_detect !== false;
    document.getElementById("cfgMinV").value = String(cfg.write_guard_min_v || 12.4);
    document.getElementById("cfgSleepMin").value = String(cfg.ev_sleep_minutes || 5);
    document.getElementById("cfgLed").value = cfg.led_brightness || "Medium";
    document.getElementById("cfgBuzzer").checked = Boolean(cfg.buzzer_enabled);
    document.getElementById("cfgStmVer").textContent = cfg.stm32_fw_version || "1.0.0-evt";
    document.getElementById("cfgEspVer").textContent = cfg.esp32_fw_version || "1.0.0-evt";
    document.getElementById("cfgFwVer").textContent = "v" + (cfg.esp32_fw_version || "1.0.0-evt");
    syncWifiModeFields();
    syncBusAutoFields();

    const pt = appState.passthrough || { enabled: false, portal_name: "OEM Portal", portal_url: "#" };
    const ptBtn = document.getElementById("btnPtToggle");
    ptBtn.textContent = pt.enabled ? "Exit Pass-Through Mode" : "Enable Pass-Through Mode";
    ptBtn.className = "btn " + (pt.enabled ? "btn-danger" : "btn-primary");
    const ptLnk = document.getElementById("lnkOemPortal");
    ptLnk.href = pt.portal_url; ptLnk.textContent = pt.portal_name + " ↗";
    document.getElementById("ptStatusBox").textContent = pt.enabled
      ? "PASS-THROUGH ACTIVE (J2534 & DoIP) · Ready for " + pt.portal_name
      : "Standalone Diagnostics Mode";

    document.getElementById("muxAutoNote").textContent =
      "Auto-Detect Active · Currently using: " + fmtMux(appState.telemetry.relay_mux);

    const modes = [
      { id: "DEFAULT_TRIPLE_CAN_FD", lbl: "CAN-FD (Standard)", pins: "Pins 6/14 CAN1-FD · 3/11 CAN2 MS-CAN · 12/13 CAN3 · 7/15 K/L-Line" },
      { id: "GM_SW_CAN", lbl: "Single-Wire CAN", pins: "Pins 6/14 CAN1-FD · Pin 1 GMLAN SW-CAN" },
      { id: "DOIP_OPTION_1", lbl: "DoIP Opt 1 (VAG/BMW)", pins: "Pins 6/14 CAN1-FD · 3/11 DoIP RX · 12/13 DoIP TX · Pin 8 5V Act" },
      { id: "DOIP_OPTION_2", lbl: "DoIP Opt 2 (Ultium)", pins: "Pins 6/14 CAN1-FD · 3/11 CAN2 · 1/9 DoIP RX · 12/13 DoIP TX" }
    ];
    const active = appState.telemetry.relay_mux;
    const mg = document.getElementById("muxGrid");
    mg.innerHTML = modes.map(function (m) {
      return '<button class="btn ' + (m.id === active ? "btn-primary" : "") + ' mux-btn" data-mux="' + m.id + '">' + esc(m.lbl) + "</button>";
    }).join("");
    const cur = modes.find(function (m) { return m.id === active; }) || modes[0];
    document.getElementById("muxPins").textContent = cur.pins;
    mg.querySelectorAll(".mux-btn").forEach(function (b) {
      b.addEventListener("click", async function () {
        const r = await api("/api/v1/mux", { mode: b.getAttribute("data-mux") });
        appState = r.state; renderAllStatic();
      });
    });

    // Vehicle Packs: VIN Auto-Detect status + Manual Override table
    const isManualOverride = Boolean(appState.manual_pack_override);
    const detBadge = document.getElementById("packDetectBadge");
    const detBtn = document.getElementById("btnPackAutodetect");
    if (detBadge) {
      detBadge.className = "tag mono " + (isManualOverride ? "warn" : "ok");
      detBadge.textContent = isManualOverride ? "MANUAL OVERRIDE" : "AUTO-DETECTED BY VIN";
    }
    if (detBtn) {
      detBtn.className = "btn " + (isManualOverride ? "btn-primary" : "");
      detBtn.textContent = isManualOverride ? "Return to Auto-Detect" : "Re-Detect VIN";
    }
    const pq = packSearchQuery.trim().toLowerCase();
    const tbody = document.getElementById("oemTableBody");
    const covEl = document.getElementById("coverageBanner");
    const rows = appState.manufacturers.filter(function (m) {
      if (!pq) return true;
      const md = m.metadata;
      const makesStr = (md.supported_makes || []).join(" ");
      return (md.name + " " + (md.brand_name || "") + " " + makesStr + " " + (md.platform_code || "") + " " + md.wmi_prefixes.join(" ") + " " + md.region).toLowerCase().indexOf(pq) !== -1;
    });
    if (covEl) {
      if (!pq) {
        const allMakes = [];
        appState.manufacturers.forEach(function (m) {
          (m.metadata.supported_makes || []).forEach(function (mk) { if (allMakes.indexOf(mk) === -1) allMakes.push(mk); });
        });
        const cs = appState.community_summary && appState.community_summary.totals;
        const repoUrl = ((appState.community_summary && appState.community_summary.repo_url) || "https://github.com/vbartusevicius/safe-bridge-vci").replace(/\/$/, "");
        const commTxt = cs
          ? (' &middot; <span class="comm-pill ' + (cs.verified > 0 ? "ok" : "off") + ' mono">' + cs.verified + " / " + cs.procedures + ' verified</span> <a href="' + esc(repoUrl + "/blob/main/COMPATIBILITY.md") + '" target="_blank" rel="noopener">COMPATIBILITY.md &nearr;</a>')
          : "";
        covEl.innerHTML = '<strong>' + appState.manufacturers.length + " platform packs · " + allMakes.length + ' makes</strong>' + commTxt + ' <span class="muted">&mdash; plus Universal 1996&ndash;2030+ OBD-II / OBDonUDS / ZEVonUDS.</span>';
      } else {
        covEl.innerHTML = '<span class="muted">Checking coverage via backend API…</span>';
        api("/api/v1/coverage?q=" + encodeURIComponent(packSearchQuery.trim())).then(function (cov) {
          if (packSearchQuery.trim().toLowerCase() !== pq) return;
          if (cov.matches && cov.matches.length && cov.coverage_tier === "PLATFORM_PACK") {
            const names = cov.matches.slice(0, 3).map(function (p) { return esc(p.name) + " (" + p.ecu_count + " ECUs · " + p.workflow_count + " procedures)"; }).join("; ");
            covEl.innerHTML = '<span class="tag ok">COVERED</span> <strong>' + esc(cov.query) + "</strong> matched " + cov.matches.length + " pack(s): " + names;
          } else {
            covEl.innerHTML = '<span class="tag cobalt">UNIVERSAL OBD-II</span> <strong>' + esc(cov.query) + "</strong> connects automatically via Universal OBD-II / OBDonUDS / ZEVonUDS.";
          }
        }).catch(function () { /* keep table filter */ });
      }
    }
    const activePackId = appState.scan.manufacturer_id;
    const displayRows = (rows.length ? rows : appState.manufacturers.filter(function (m) { return m.metadata.id === "generic_obd2"; })).slice().sort(function (a, b) {
      if (a.metadata.id === activePackId) return -1;
      if (b.metadata.id === activePackId) return 1;
      return 0;
    });
    tbody.innerHTML = displayRows.map(function (m) {
      const md = m.metadata, isAct = md.id === activePackId;
      const yrs = md.model_years ? (md.model_years[0] + "–" + md.model_years[1]) : "1996–2030";
      const makesHtml = (md.supported_makes && md.supported_makes.length)
        ? md.supported_makes.map(function (mk) { return '<span class="tag cobalt" style="margin:1px 2px 1px 0;">' + esc(mk) + "</span>"; }).join(" ")
        : '<span class="tag">All 1996–2030+</span>';
      const srcs = (md.sources || []).map(function (s) {
        return '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' + esc(s.name) + "</a>";
      }).join(" &middot; ");
      const actLbl = isAct ? (isManualOverride ? "Override Active" : "Auto-Detected") : "Override";
      const cm = m.community || { verified: 0, caveats: 0, issue: 0, total: m.workflow_count };
      const cmCls = cm.issue > 0 ? "bad" : (cm.verified > 0 ? "ok" : (cm.caveats > 0 ? "warn" : "off"));
      const cmCell = '<span class="comm-pill ' + cmCls + ' mono">' + cm.verified + " / " + cm.total + "</span>" +
        (cm.issue > 0 ? (' <span class="comm-pill bad mono">' + cm.issue + " issue</span>") : "");
      return '<tr><td><strong>' + esc(md.name) + '</strong> ' + (isAct ? ('<span class="tag ' + (isManualOverride ? "warn" : "ok") + '">' + (isManualOverride ? "OVERRIDE" : "AUTO") + "</span>") : "") +
        '<div class="muted" style="font-size:11px;">' + esc(md.generation || md.platform_code || "") + "</div>" +
        "</td><td>" + makesHtml +
        '</td><td class="mono">' + esc(yrs) +
        '</td><td class="mono">' + esc(md.wmi_prefixes.join(", ") || "ALL") +
        '</td><td class="mono">' + m.ecu_count + '</td><td class="mono">' + m.workflow_count +
        "</td><td>" + cmCell +
        '</td><td>' + esc(fmtMux(md.default_mux_mode)) + '</td><td class="src-cell">' + srcs +
        '</td><td><button class="btn sel-pack-btn" style="height:28px;padding:0 10px;" title="Manual override for bench or VIN-less ECUs" data-pid="' + esc(md.id) + '"' + (isAct ? " disabled" : "") + ">" + actLbl + "</button></td></tr>";
    }).join("");
    tbody.querySelectorAll(".sel-pack-btn").forEach(function (b) {
      b.addEventListener("click", async function () {
        const pid = b.getAttribute("data-pid");
        const r = await api("/api/v1/vehicle/select", { plugin_id: pid, explicit_platform: true, manual_override: true });
        appState = r.state; channels = r.state.channels; liveBuffer = []; lastSeq = 0;
        selectedWfId = null; lastExecReceipt = null; lastRomBackupReceipt = null; renderAllStatic();
        showToast("Manual platform override active: " + pid + " (VIN preserved).", true);
      });
    });
  }

  let lastRomBackupReceipt = null;
  let hvChartMode = "voltage"; // "voltage" | "sag" | "resistance" | "modules"
  let hvModuleFilter = "ALL"; // "ALL" | String(moduleIndex)
  let hvSelectedCellIdx = null;
  let hvDetailsOpen = false;
  let hvWorkshopOpen = false;
  let lastHvRenderSig = "";

  function hvVerdictMeta(v) {
    if (v === "HEALTHY") return { cls: "ok", lbl: "Healthy" };
    if (v === "MONITOR_IMBALANCE") return { cls: "warn", lbl: "Monitor Imbalance" };
    if (v === "WEAK_CELL_DETECTED") return { cls: "bad", lbl: "Weak Cell Detected" };
    if (v === "SAFETY_LOCKOUT") return { cls: "bad", lbl: "HV Safety Lockout" };
    return { cls: "off", lbl: v || "N/A" };
  }

  function computeHvModules(cells) {
    const map = {};
    cells.forEach(function (c) {
      const m = c.module_index;
      if (!map[m]) {
        map[m] = { module: m, cells: [], minRest: Infinity, maxRest: -Infinity, minLoad: Infinity, maxSag: 0, sumRest: 0, sumIr: 0, minTemp: Infinity, maxTemp: -Infinity, sumTemp: 0 };
      }
      const g = map[m];
      g.cells.push(c);
      g.minRest = Math.min(g.minRest, c.rest_mv);
      g.maxRest = Math.max(g.maxRest, c.rest_mv);
      g.minLoad = Math.min(g.minLoad, c.load_mv);
      g.maxSag = Math.max(g.maxSag, c.sag_mv);
      g.sumRest += c.rest_mv;
      g.sumIr += c.internal_resistance_mohm;
      g.minTemp = Math.min(g.minTemp, c.temp_c);
      g.maxTemp = Math.max(g.maxTemp, c.temp_c);
      g.sumTemp += c.temp_c;
    });
    return Object.keys(map).map(Number).sort(function (a, b) { return a - b; }).map(function (k) {
      const g = map[k], n = g.cells.length || 1;
      const delta = g.maxRest - g.minRest;
      const cls = g.maxSag >= 80 || delta >= 100 ? "bad" : (g.maxSag >= 60 || delta >= 50 || g.maxTemp >= 38 ? "warn" : "ok");
      return {
        module: g.module,
        count: n,
        firstCell: g.cells[0].cell_index,
        lastCell: g.cells[n - 1].cell_index,
        minRest: g.minRest,
        maxRest: g.maxRest,
        avgRest: Math.round(g.sumRest / n),
        deltaRest: delta,
        minLoad: g.minLoad,
        maxSag: g.maxSag,
        avgIr: +(g.sumIr / n).toFixed(2),
        avgTemp: +(g.sumTemp / n).toFixed(1),
        maxTemp: g.maxTemp,
        cls: cls
      };
    });
  }

  function formatHvCellHud(cell, avgRest, rep, isPinned) {
    if (!cell) return { cls: "", html: "<span>Hover any bar to inspect · Click a bar to pin its values &amp; jump to its module.</span>" };
    const diffAvg = cell.rest_mv - avgRest;
    const diffTxt = (diffAvg >= 0 ? "+" : "") + diffAvg + " mV vs avg";
    const isBad = cell.sag_mv >= 80 || (rep.max_cell_mv - cell.rest_mv) >= 100;
    const isWarn = !isBad && (cell.sag_mv >= 60 || (rep.max_cell_mv - cell.rest_mv) >= 50);
    const cls = isBad ? "bad" : (isWarn ? "warn" : "");
    const statusLbl = isBad ? "WEAK CELL" : (isWarn ? "MONITOR" : "BALANCED");
    const pinBadge = isPinned
      ? ' <span class="tag cobalt" style="cursor:pointer;" id="btnHvUnpin" title="Click to unpin cell">PINNED &times;</span>'
      : ' <span class="muted" style="font-size:10.5px;">(click bar to pin)</span>';
    const zoomBtn = hvModuleFilter === "ALL"
      ? ' <button class="btn" id="btnHvZoomMod" data-zmod="' + cell.module_index + '" style="height:22px;padding:0 7px;font-size:10.5px;">Zoom M' + cell.module_index + " &rarr;</button>"
      : "";
    return {
      cls: cls,
      html: "<span><strong>Cell #" + cell.cell_index + "</strong> (Mod " + cell.module_index + ") · Rest <strong>" + cell.rest_mv + " mV</strong> (" + diffTxt + ") · Load <strong>" + cell.load_mv + " mV</strong> · Sag <strong>" + cell.sag_mv + " mV</strong> · IR <strong>" + cell.internal_resistance_mohm.toFixed(2) + " m&Omega;</strong> · Temp <strong>" + cell.temp_c.toFixed(1) + " &deg;C</strong>" + pinBadge + "</span>" +
        '<span style="display:flex;align-items:center;gap:6px;">' + zoomBtn + '<span class="tag ' + (isBad ? "bad" : (isWarn ? "warn" : "ok")) + '">' + statusLbl + "</span></span>"
    };
  }

  function classifyHvFinding(text) {
    const t = String(text || "").toLowerCase();
    if (t.indexOf("critical") !== -1 || t.indexOf("hidden weak cell") !== -1 || t.indexOf("pyrofuse") !== -1 || t.indexOf("crash lockout") !== -1 || t.indexOf("hvil") !== -1) {
      return { cls: "bad", badge: "CRITICAL" };
    }
    if (t.indexOf("degraded") !== -1 || t.indexOf("spread elevated") !== -1 || t.indexOf("120 ohm") !== -1 || t.indexOf("monitor") !== -1) {
      return { cls: "warn", badge: "ACTION NEEDED" };
    }
    if (t.indexOf("balanced") !== -1 || t.indexOf("healthy") !== -1) {
      return { cls: "ok", badge: "PASS" };
    }
    return { cls: "", badge: "INFO" };
  }

  function renderHvChartLegend(rep, avgRest, avgIr) {
    if (hvChartMode === "voltage") {
      const warnMv = rep.max_cell_mv - 50;
      return '<div class="hv-legend mono">' +
        '<span class="hv-lg-item"><i class="hv-sw rest"></i>Faded top = Rest (0 A)</span>' +
        '<span class="hv-lg-item"><i class="hv-sw load"></i>Bright = Under-Load (step = sag)</span>' +
        '<span class="hv-lg-item"><i class="hv-sw bad"></i>Weak Cell</span>' +
        '<span class="hv-lg-item" style="color:var(--ok);"><i class="hv-sw-line"></i>Pack Avg: <strong>' + avgRest + " mV</strong></span>" +
        '<span class="hv-lg-item" style="color:var(--warn);"><i class="hv-sw-line warn"></i>&minus;50 mV Limit: <strong>' + warnMv + " mV</strong></span></div>";
    }
    if (hvChartMode === "sag") {
      return '<div class="hv-legend mono">' +
        '<span class="hv-lg-item"><i class="hv-sw load"></i>Healthy (&lt; 60 mV)</span>' +
        '<span class="hv-lg-item" style="color:var(--warn);"><i class="hv-sw-line warn"></i>Warn: <strong>60 mV</strong></span>' +
        '<span class="hv-lg-item" style="color:var(--bad);"><i class="hv-sw-line bad"></i>Weak Cell: <strong>80 mV</strong></span></div>';
    }
    if (hvChartMode === "resistance") {
      return '<div class="hv-legend mono">' +
        '<span class="hv-lg-item"><i class="hv-sw ok"></i>Normal IR</span>' +
        '<span class="hv-lg-item"><i class="hv-sw bad"></i>High-IR Outlier (&gt; 1.6&times; avg)</span>' +
        '<span class="hv-lg-item" style="color:var(--ok);"><i class="hv-sw-line"></i>Pack Avg IR: <strong>' + avgIr.toFixed(2) + " m&Omega;</strong></span></div>";
    }
    return '<div class="hv-legend mono">' +
      '<span class="hv-lg-item"><i class="hv-sw load"></i>Solid = Module Rest Min&ndash;Max</span>' +
      '<span class="hv-lg-item"><i class="hv-sw rest"></i>Faded extension = Under-Load Min</span>' +
      '<span class="hv-lg-item"><i class="hv-sw bad"></i>Weak Module</span></div>';
  }

  function renderHvPackChartSvg(rep, modules) {
    const allCells = rep.cells || [];
    if (!allCells.length) return "";
    const avgRest = Math.round(allCells.reduce(function (s, c) { return s + c.rest_mv; }, 0) / allCells.length);
    const cells = hvModuleFilter === "ALL" ? allCells : allCells.filter(function (c) { return String(c.module_index) === hvModuleFilter; });
    const w = 920, h = 205, padL = 48, padR = 8, padT = 14, padB = 32;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const rightEdge = padL + plotW;

    if (hvChartMode === "modules") {
      const loV = Math.max(2500, Math.min(rep.load_min_cell_mv, rep.min_cell_mv) - 20);
      const hiV = Math.min(4350, rep.max_cell_mv + 18);
      const spanV = Math.max(80, hiV - loV);
      const step = plotW / Math.max(1, modules.length);
      const bw = Math.min(48, Math.max(18, step - 12));
      let grid = "", bars = "";
      for (let t = 0; t <= 4; t++) {
        const val = Math.round(loV + (spanV * t) / 4);
        const y = padT + plotH * (1 - t / 4);
        grid += '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + rightEdge + '" y2="' + y.toFixed(1) + '" stroke="var(--grid)" stroke-width="1"/>' +
          '<text x="' + (padL - 6) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end" font-size="9.5" font-family="monospace" fill="var(--subtle)">' + val + "</text>";
      }
      modules.forEach(function (m, i) {
        const cx = padL + i * step + step / 2;
        const x = cx - bw / 2;
        const yMax = padT + plotH * (1 - (m.maxRest - loV) / spanV);
        const yMin = padT + plotH * (1 - (m.minRest - loV) / spanV);
        const yLoad = padT + plotH * (1 - (m.minLoad - loV) / spanV);
        const fill = m.cls === "bad" ? "var(--bad)" : (m.cls === "warn" ? "var(--warn)" : "var(--data)");
        const activeRing = hvModuleFilter === String(m.module) ? ' stroke="var(--data)" stroke-width="2"' : "";
        bars += '<g class="hv-bar-hit" data-hv-mod="' + m.module + '">' +
          '<rect x="' + (cx - step / 2 + 2).toFixed(1) + '" y="' + padT + '" width="' + Math.max(4, step - 4).toFixed(1) + '" height="' + plotH + '" fill="transparent"/>' +
          '<rect x="' + x.toFixed(1) + '" y="' + yMax.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(6, yLoad - yMax).toFixed(1) + '" rx="2" fill="' + fill + '" opacity="0.28"' + activeRing + "/>" +
          '<rect x="' + x.toFixed(1) + '" y="' + yMax.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(4, yMin - yMax).toFixed(1) + '" rx="2" fill="' + fill + '"/>' +
          '<line x1="' + x.toFixed(1) + '" y1="' + yLoad.toFixed(1) + '" x2="' + (x + bw).toFixed(1) + '" y2="' + yLoad.toFixed(1) + '" stroke="' + fill + '" stroke-width="2"/>' +
          '<text x="' + cx.toFixed(1) + '" y="' + Math.max(11, yMax - 4).toFixed(1) + '" text-anchor="middle" font-size="9.5" font-family="monospace" fill="var(--ink)">' + m.avgTemp.toFixed(1) + "°C</text>" +
          '<text x="' + cx.toFixed(1) + '" y="' + (h - 15) + '" text-anchor="middle" font-size="10" font-family="monospace" font-weight="600" fill="var(--ink)">M' + m.module + "</text>" +
          '<text x="' + cx.toFixed(1) + '" y="' + (h - 4) + '" text-anchor="middle" font-size="8.5" font-family="monospace" fill="var(--subtle)">Δ' + m.maxSag + "mV</text></g>";
      });
      return '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" style="display:block;">' + grid + bars +
        '<text x="4" y="' + (padT - 3) + '" font-size="9" font-family="monospace" fill="var(--subtle)">mV</text></svg>';
    }

    // Per-cell views: full-width bars + tight vertical headroom (all reference values live in inline legend above!)
    let lo = 0, hi = 100, unitLbl = "mV", refLines = "";
    if (hvChartMode === "voltage") {
      const warnMv = rep.max_cell_mv - 50;
      lo = Math.max(2500, Math.min(rep.load_min_cell_mv, rep.min_cell_mv, warnMv) - 18);
      hi = Math.min(4350, rep.max_cell_mv + 12);
      unitLbl = "mV";
    } else if (hvChartMode === "sag") {
      lo = 0;
      hi = Math.max(90, Math.ceil((rep.worst_cell_sag_mv + 14) / 10) * 10);
      unitLbl = "ΔmV";
    } else {
      const maxIr = Math.max.apply(null, allCells.map(function (c) { return c.internal_resistance_mohm; }));
      lo = 0;
      hi = Math.max(3.5, Math.ceil((maxIr + 0.5) * 2) / 2);
      unitLbl = "mΩ";
    }
    const span = Math.max(1, hi - lo);

    // Explicit inter-module visual gap (6 px between module groups) so modules are unmistakable!
    const modGap = hvModuleFilter === "ALL" && modules.length > 1 ? 6.0 : 0.0;
    const totalGaps = hvModuleFilter === "ALL" ? Math.max(0, modules.length - 1) * modGap : 0.0;
    const cellStep = (plotW - totalGaps) / Math.max(1, cells.length);
    const bw = Math.max(2.6, Math.min(30, cellStep - (cells.length > 40 ? 1.4 : 4)));

    const cellX = [];
    let cursorX = padL;
    let bands = "", xLabels = "";
    if (hvModuleFilter === "ALL") {
      let cPos = 0;
      modules.forEach(function (m, mi) {
        const modStartX = cursorX;
        const modW = m.count * cellStep;
        if (mi % 2 === 1) {
          bands += '<rect x="' + (modStartX - 1).toFixed(1) + '" y="' + padT + '" width="' + (modW + 2).toFixed(1) + '" height="' + plotH + '" fill="var(--grid)" opacity="0.72" rx="2"/>';
        }
        if (mi > 0) {
          const divX = modStartX - modGap / 2;
          bands += '<line x1="' + divX.toFixed(1) + '" y1="' + padT + '" x2="' + divX.toFixed(1) + '" y2="' + (padT + plotH + 6) + '" stroke="var(--border-ctrl)" stroke-width="1" stroke-dasharray="2 2"/>';
        }
        xLabels += '<text x="' + (modStartX + modW / 2).toFixed(1) + '" y="' + (h - 14) + '" text-anchor="middle" font-size="9.5" font-family="monospace" font-weight="600" fill="var(--ink)">M' + m.module + "</text>" +
          '<text x="' + (modStartX + modW / 2).toFixed(1) + '" y="' + (h - 3) + '" text-anchor="middle" font-size="8" font-family="monospace" fill="var(--subtle)">' + m.avgTemp.toFixed(0) + "°C</text>";
        for (let k = 0; k < m.count; k++) {
          cellX[cPos++] = modStartX + k * cellStep;
        }
        cursorX += modW + modGap;
      });
    } else {
      cells.forEach(function (c, i) {
        const cx = padL + i * cellStep;
        cellX[i] = cx;
        xLabels += '<text x="' + (cx + cellStep / 2).toFixed(1) + '" y="' + (h - 7) + '" text-anchor="middle" font-size="9.5" font-family="monospace" fill="var(--subtle)">C' + c.cell_index + "</text>";
      });
    }

    let grid = "", bars = "";
    for (let t = 0; t <= 4; t++) {
      const val = lo + (span * t) / 4;
      const y = padT + plotH * (1 - t / 4);
      const lbl = hvChartMode === "resistance" ? val.toFixed(1) : Math.round(val);
      grid += '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + rightEdge + '" y2="' + y.toFixed(1) + '" stroke="var(--grid)" stroke-width="1"/>' +
        '<text x="' + (padL - 6) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end" font-size="9.5" font-family="monospace" fill="var(--subtle)">' + lbl + "</text>";
    }

    // Crisp dashed reference lines (exact numeric values sit cleanly in the legend strip above — zero wasted gutter & zero bar occlusion!)
    if (hvChartMode === "voltage") {
      const yMean = padT + plotH * (1 - (avgRest - lo) / span);
      const warnMv = rep.max_cell_mv - 50;
      const yWarn = padT + plotH * (1 - (warnMv - lo) / span);
      refLines += '<line x1="' + padL + '" y1="' + yMean.toFixed(1) + '" x2="' + rightEdge + '" y2="' + yMean.toFixed(1) + '" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.3"/>';
      if (yWarn > padT && yWarn < padT + plotH) {
        refLines += '<line x1="' + padL + '" y1="' + yWarn.toFixed(1) + '" x2="' + rightEdge + '" y2="' + yWarn.toFixed(1) + '" stroke="var(--warn)" stroke-dasharray="3 3" stroke-width="1.2"/>';
      }
    } else if (hvChartMode === "sag") {
      const y60 = padT + plotH * (1 - 60 / span);
      const y80 = padT + plotH * (1 - 80 / span);
      if (y60 > padT) refLines += '<line x1="' + padL + '" y1="' + y60.toFixed(1) + '" x2="' + rightEdge + '" y2="' + y60.toFixed(1) + '" stroke="var(--warn)" stroke-dasharray="4 3" stroke-width="1.2"/>';
      if (y80 > padT) refLines += '<line x1="' + padL + '" y1="' + y80.toFixed(1) + '" x2="' + rightEdge + '" y2="' + y80.toFixed(1) + '" stroke="var(--bad)" stroke-dasharray="4 3" stroke-width="1.2"/>';
    } else {
      const avgIr = allCells.reduce(function (s, c) { return s + c.internal_resistance_mohm; }, 0) / allCells.length;
      const yAvg = padT + plotH * (1 - (avgIr - lo) / span);
      refLines += '<line x1="' + padL + '" y1="' + yAvg.toFixed(1) + '" x2="' + rightEdge + '" y2="' + yAvg.toFixed(1) + '" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.3"/>';
    }

    const avgIrAll = allCells.reduce(function (s, c) { return s + c.internal_resistance_mohm; }, 0) / allCells.length;
    cells.forEach(function (c, i) {
      const slotX = cellX[i];
      const x = slotX + (cellStep - bw) / 2;
      const isSel = hvSelectedCellIdx === c.cell_index;
      const isBad = c.sag_mv >= 80 || (rep.max_cell_mv - c.rest_mv) >= 100 || c.internal_resistance_mohm > avgIrAll * 1.6;
      const isWarn = !isBad && (c.sag_mv >= 60 || (rep.max_cell_mv - c.rest_mv) >= 50);
      const fill = isBad ? "var(--bad)" : (isWarn ? "var(--warn)" : (hvChartMode === "resistance" ? "var(--ok)" : "var(--data)"));
      const selHi = isSel
        ? '<rect x="' + (slotX - 0.5).toFixed(1) + '" y="' + padT + '" width="' + (cellStep + 1).toFixed(1) + '" height="' + plotH + '" fill="var(--data-bg)" stroke="var(--data)" stroke-width="1.4" rx="2"/>'
        : "";

      if (hvChartMode === "voltage") {
        const yRest = padT + plotH * (1 - (c.rest_mv - lo) / span);
        const yLoad = padT + plotH * (1 - (c.load_mv - lo) / span);
        bars += '<g class="hv-bar-hit" data-hv-cell="' + c.cell_index + '">' + selHi +
          '<rect x="' + slotX.toFixed(1) + '" y="' + padT + '" width="' + cellStep.toFixed(1) + '" height="' + plotH + '" fill="transparent"/>' +
          '<rect x="' + x.toFixed(1) + '" y="' + yRest.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, (padT + plotH) - yRest).toFixed(1) + '" fill="' + fill + '" opacity="0.28"/>' +
          '<rect x="' + x.toFixed(1) + '" y="' + yLoad.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, (padT + plotH) - yLoad).toFixed(1) + '" fill="' + fill + '"/>' +
          "</g>";
      } else if (hvChartMode === "sag") {
        const ySag = padT + plotH * (1 - (c.sag_mv - lo) / span);
        bars += '<g class="hv-bar-hit" data-hv-cell="' + c.cell_index + '">' + selHi +
          '<rect x="' + slotX.toFixed(1) + '" y="' + padT + '" width="' + cellStep.toFixed(1) + '" height="' + plotH + '" fill="transparent"/>' +
          '<rect x="' + x.toFixed(1) + '" y="' + ySag.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, (padT + plotH) - ySag).toFixed(1) + '" fill="' + fill + '"/>' +
          "</g>";
      } else {
        const yIr = padT + plotH * (1 - (c.internal_resistance_mohm - lo) / span);
        bars += '<g class="hv-bar-hit" data-hv-cell="' + c.cell_index + '">' + selHi +
          '<rect x="' + slotX.toFixed(1) + '" y="' + padT + '" width="' + cellStep.toFixed(1) + '" height="' + plotH + '" fill="transparent"/>' +
          '<rect x="' + x.toFixed(1) + '" y="' + yIr.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, (padT + plotH) - yIr).toFixed(1) + '" fill="' + fill + '"/>' +
          "</g>";
      }
    });

    return '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" style="display:block;">' +
      bands + grid + bars + refLines + xLabels +
      '<text x="6" y="' + (padT - 5) + '" font-size="9" font-family="monospace" fill="var(--subtle)">' + unitLbl + "</text></svg>";
  }

  function computeHvStateSig(st) {
    if (!st) return "";
    const hv = st.hv_battery || {};
    const r = hv.report;
    const pf = st.passthrough_preflight || {};
    const pt = st.passthrough || {};
    return JSON.stringify([
      st.scan && st.scan.vin,
      st.scan && st.scan.manufacturer_id,
      hv.supported,
      r && r.health_verdict,
      r && r.soh_pct,
      r && r.pack_current_a,
      r && r.rest_delta_mv,
      r && r.load_delta_mv,
      r && r.worst_cell_index,
      r && r.worst_cell_sag_mv,
      r && r.isolation_kohm,
      r && r.hvil_closed,
      r && r.bench_mode,
      r && r.crash_status && r.crash_status.crash_flag_set,
      r && r.crash_status && r.crash_status.pyrofuse_intact,
      r && r.crash_status && r.crash_status.airbag_dtcs_present,
      pf.ready,
      pf.deny_code,
      pt.enabled,
      lastRomBackupReceipt && lastRomBackupReceipt.slot,
      hvChartMode,
      hvModuleFilter,
      hvSelectedCellIdx
    ]);
  }

  function renderHvBattery(force) {
    if (!appState) return;
    const host = document.getElementById("hvContentHost");
    const hdrAct = document.getElementById("hvHeaderActions");
    const pill = document.getElementById("hvPill");
    if (!host) return;
    const sig = computeHvStateSig(appState);
    if (!force && sig === lastHvRenderSig && host.innerHTML) return;
    lastHvRenderSig = sig;

    const prevEcuSel = document.getElementById("hvRomEcuSel") ? document.getElementById("hvRomEcuSel").value : null;
    const prevProtoSel = document.getElementById("hvPtProtoSel") ? document.getElementById("hvPtProtoSel").value : null;

    const hv = appState.hv_battery || { supported: false, report: null };
    const pf = appState.passthrough_preflight || null;
    const ecus = (appState.scan && appState.scan.ecus) || [];

    if (pill) {
      if (!hv.supported || !hv.report) {
        pill.textContent = "N/A";
        pill.className = "badge-cnt mono";
      } else {
        const vm = hvVerdictMeta(hv.report.health_verdict);
        pill.textContent = hv.report.soh_pct.toFixed(0) + "%";
        pill.className = "badge-cnt mono" + (vm.cls === "bad" ? " has-faults" : "");
      }
    }

    let html = "";
    if (!hv.supported || !hv.report) {
      if (hdrAct) hdrAct.innerHTML = "";
      html += '<div class="card" style="margin-bottom:14px;"><h2>No HV Traction Battery Detected</h2>' +
        '<p class="muted">Active vehicle (<strong>' + esc(appState.scan.model_name) + '</strong>) is an ICE-only profile. Connect an EV or PHEV (Outlander PHEV, Nissan Leaf, GM Volt/Bolt, Kia EV6, VW MEB, BMW/MB EQ, Tesla, BYD) to inspect cell health and HV insulation.</p></div>';
    } else {
      const rep = hv.report;
      const vm = hvVerdictMeta(rep.health_verdict);
      const modules = computeHvModules(rep.cells || []);
      if (hvModuleFilter !== "ALL" && !modules.some(function (m) { return String(m.module) === hvModuleFilter; })) {
        hvModuleFilter = "ALL";
      }
      const avgRest = Math.round((rep.cells || []).reduce(function (s, c) { return s + c.rest_mv; }, 0) / Math.max(1, (rep.cells || []).length));
      const avgIr = ((rep.cells || []).reduce(function (s, c) { return s + c.internal_resistance_mohm; }, 0) / Math.max(1, (rep.cells || []).length));
      const defaultCell = (rep.cells || []).find(function (c) { return c.cell_index === (hvSelectedCellIdx || rep.worst_cell_index); }) || (rep.cells || [])[0];
      const hudInfo = formatHvCellHud(defaultCell, avgRest, rep, Boolean(hvSelectedCellIdx));
      const cs = rep.crash_status;
      const hasSafetyEvent = cs.crash_flag_set || !cs.pyrofuse_intact || !cs.hvil_closed;

      // Calm 2-action header (no certificate clutter)
      if (hdrAct) {
        hdrAct.innerHTML =
          '<button id="btnHvLoadTest" class="btn btn-primary">Run Load Test</button>' +
          '<button id="btnHvPlotRoad" class="btn">Live Road Plot &rarr;</button>';
      }

      // Plain-language 1-sentence summary tailored to the car owner
      let heroHeadline = "Battery Pack Healthy";
      let heroDesc = "All " + rep.cell_count + " cells are well balanced and high-voltage insulation checks pass.";
      if (rep.hidden_weak_cell_alert) {
        heroHeadline = "Weak Cell Detected (Cell #" + rep.worst_cell_index + ")";
        heroDesc = "Overall SOH looks high (" + rep.soh_pct.toFixed(1) + "%), but Cell #" + rep.worst_cell_index + " (Module " + rep.worst_cell_module + ") sags " + rep.worst_cell_sag_mv + " mV under load — headline SOH alone would miss this defect.";
      } else if (rep.health_verdict === "SAFETY_LOCKOUT") {
        heroHeadline = "HV Safety Lockout Active";
        heroDesc = rep.isolation_kohm < 100
          ? ("Critical HV insulation fault (" + rep.isolation_kohm.toFixed(0) + " kΩ < 100 kΩ) — active high-voltage leakage to chassis ground. HV contactors are locked open.")
          : cs.summary;
      } else if (rep.health_verdict === "MONITOR_IMBALANCE") {
        heroHeadline = rep.isolation_kohm < 500 ? "HV Insulation Warning" : "Cell Balance Needs Monitoring";
        heroDesc = rep.isolation_kohm < 500
          ? ("Insulation resistance is " + rep.isolation_kohm.toFixed(0) + " kΩ (healthy packs read >= 500 kΩ). Typically caused by moisture, a coolant leak, or chafed HV wiring — BMS service writes are blocked until repaired.")
          : ("Cell spread reached " + rep.rest_delta_mv + " mV rest / " + rep.load_delta_mv + " mV under load (worst: Cell #" + rep.worst_cell_index + " in Module " + rep.worst_cell_module + ").");
      }

      const balCls = rep.load_delta_mv >= 120 || rep.rest_delta_mv >= 100 ? "bad" : (rep.load_delta_mv >= 75 || rep.rest_delta_mv >= 50 ? "warn" : "");
      const isoCls = rep.isolation_kohm < 100 ? "bad" : (rep.isolation_kohm < 500 ? "warn" : "");
      const balSub = balCls
        ? ("Load Δ" + rep.load_delta_mv + " mV · Cell #" + rep.worst_cell_index)
        : ("Healthy (< 50 mV)");
      const isoSub = rep.isolation_kohm < 100
        ? "Critical leakage (< 100 kΩ)"
        : (rep.isolation_kohm < 500 ? "Low (< 500 kΩ limit)" : "Safe (>= 500 kΩ)");

      // ZONE 1: Single Unified Battery Status Hero (3-second clarity, zero duplicate banners)
      html += '<div class="hv-hero ' + vm.cls + '">' +
        '<div class="hv-hero-top"><div>' +
        '<div class="hv-hero-title"><h2>' + esc(heroHeadline) + '</h2><span class="tag ' + vm.cls + '">' + esc(vm.lbl) + "</span>" +
        (rep.bench_mode ? '<span class="tag cobalt mono">BENCH MODE</span>' : "") + "</div>" +
        '<p class="hv-hero-desc">' + esc(heroDesc) + "</p></div>" +
        '<span class="mono muted" style="font-size:11.5px;">' + rep.cell_count + "S · " + esc(rep.chemistry) + "</span></div>" +
        '<div class="hv-kpi-grid mono">' +
        '<div class="hv-kpi"><label>Battery Health (SOH)</label><strong>' + rep.soh_pct.toFixed(1) + '%</strong><div class="hv-sub">' + rep.usable_capacity_ah.toFixed(1) + " / " + rep.nominal_capacity_ah.toFixed(1) + " Ah usable</div></div>" +
        '<div class="hv-kpi ' + balCls + '"><label>Cell Balance</label><strong>' + rep.rest_delta_mv + ' mV</strong><div class="hv-sub">' + esc(balSub) + "</div></div>" +
        '<div class="hv-kpi ' + isoCls + '"><label>HV Insulation</label><strong>' + Math.round(rep.isolation_kohm).toLocaleString() + ' k&Omega;</strong><div class="hv-sub">' + esc(isoSub) + "</div></div>" +
        '<div class="hv-kpi"><label>Pack Charge &amp; Temp</label><strong>' + rep.soc_pct.toFixed(0) + "% · " + rep.pack_voltage_v.toFixed(0) + ' V</strong><div class="hv-sub">' + rep.min_temp_c.toFixed(0) + "–" + rep.max_temp_c.toFixed(0) + " °C · " + rep.pack_current_a.toFixed(0) + " A load</div></div>" +
        "</div></div>";

      // ZONE 2: Clean Focused Cell & Module Chart (no duplicate module grid or stats strip!)
      html += '<div class="card"><div class="hv-chart-bar">' +
        '<div class="seg-group" role="tablist" aria-label="HV chart metric">' +
        '<button class="seg-btn hv-mode-btn' + (hvChartMode === "voltage" ? " active" : "") + '" data-mode="voltage">Voltage</button>' +
        '<button class="seg-btn hv-mode-btn' + (hvChartMode === "sag" ? " active" : "") + '" data-mode="sag">Load Sag</button>' +
        '<button class="seg-btn hv-mode-btn' + (hvChartMode === "resistance" ? " active" : "") + '" data-mode="resistance">Resistance</button>' +
        '<button class="seg-btn hv-mode-btn' + (hvChartMode === "modules" ? " active" : "") + '" data-mode="modules">By Module</button>' +
        "</div>" +
        '<div style="display:flex;align-items:center;gap:8px;">' +
        '<select id="hvModFilterSel" class="ctrl-select mono" style="height:30px;font-size:11.5px;">' +
        '<option value="ALL">All ' + modules.length + " Modules (" + rep.cell_count + " cells)</option>" +
        modules.map(function (m) {
          return '<option value="' + m.module + '"' + (hvModuleFilter === String(m.module) ? " selected" : "") + ">Module " + m.module + " (C" + m.firstCell + "–C" + m.lastCell + " · " + m.avgTemp.toFixed(0) + "°C)</option>";
        }).join("") + "</select>" +
        (hvModuleFilter !== "ALL" ? '<button id="btnHvShowAllMods" class="btn" style="height:30px;padding:0 10px;font-size:11.5px;">All Cells</button>' : "") +
        "</div></div>" +
        '<div id="hvInspectHud" class="hv-inspect-hud mono ' + hudInfo.cls + '">' + hudInfo.html + "</div>" +
        renderHvChartLegend(rep, avgRest, avgIr) +
        '<div class="hv-cell-chart" id="hvChartHost">' + renderHvPackChartSvg(rep, modules) + "</div>";

      // Only show actionable warning/critical cards under the chart — stay silent when healthy!
      const actionFindings = (rep.findings || []).filter(function (f) { return classifyHvFinding(f).cls !== "ok"; });
      if (actionFindings.length) {
        html += '<div class="hv-findings-list">' + actionFindings.map(function (f) {
          const fc = classifyHvFinding(f);
          return '<div class="hv-finding-card ' + fc.cls + '"><span class="hf-tag mono">' + esc(fc.badge) + "</span>" + esc(f) + "</div>";
        }).join("") + "</div>";
      }
      html += "</div>";

      // ZONE 3A: Compact Guided HV Procedures Strip
      const hvWfs = (appState.workflows || []).filter(function (w) { return w.definition.category === "EV & High-Voltage"; });
      if (hvWfs.length) {
        html += '<div class="card" style="margin-top:12px;padding:12px 14px;">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
          '<strong style="font-size:12.5px;">Guided HV Battery &amp; Road Tests</strong>' +
          '<span class="muted" style="font-size:11.5px;">Step-by-step routines with live safety checks</span></div>' +
          '<div class="hv-wf-chips">' + hvWfs.map(function (it) {
            return '<button class="btn hv-jump-wf" data-wfid="' + esc(it.definition.id) + '" style="height:30px;font-size:11.5px;">' + esc(it.definition.title.split("—").pop().trim()) + " &rarr;</button>";
          }).join("") + "</div></div>";
      }

      // ZONE 3B: Progressive Disclosure Drawer 1 — Pack Details & Safety Status (auto-opens on crash/pyrofuse/HVIL fault!)
      const detailsOpenAttr = (hvDetailsOpen || hasSafetyEvent) ? " open" : "";
      const unlockLbl = cs.unlock_path === "NONE" ? "All Safety Checks Normal" : (cs.unlock_path === "CLEAN_ROOM_UDS" ? "Clean-Room UDS Unlock Eligible" : "OEM Pass-Through Required");
      html += '<details class="hv-drawer" id="hvDetailsDrawer"' + detailsOpenAttr + '>' +
        '<summary><span class="hv-drawer-sum-left"><span class="hv-drawer-chev">&#9654;</span>Pack Details, Charge Cycles &amp; Post-Crash Safety</span>' +
        '<span class="tag ' + (hasSafetyEvent ? "bad" : "ok") + '">' + esc(unlockLbl) + "</span></summary>" +
        '<div class="hv-drawer-body">' +
        '<div class="meta-grid mono">' +
        '<div class="meta-cell"><label>Cell Voltage (Min / Avg / Max)</label><strong>' + rep.min_cell_mv + " / " + avgRest + " / " + rep.max_cell_mv + " mV</strong></div>" +
        '<div class="meta-cell"><label>Under-Load Min / Peak Sag</label><strong>' + rep.load_min_cell_mv + " mV / " + rep.worst_cell_sag_mv + " mV</strong></div>" +
        '<div class="meta-cell"><label>Avg Cell IR / Temp Spread</label><strong>' + avgIr.toFixed(2) + " m&Omega; · " + (rep.max_temp_c - rep.min_temp_c).toFixed(1) + " °C</strong></div>" +
        '<div class="meta-cell"><label>Charge History</label><strong>AC ' + rep.ac_charge_count + " · DC Fast " + rep.dc_fast_charge_count + "</strong></div>" +
        '<div class="meta-cell"><label>Crash Flag / Pyrofuse</label><strong>' + (cs.crash_flag_set ? "LATCHED" : "Clear") + " · " + (cs.pyrofuse_intact ? "Intact" : "FIRED") + "</strong></div>" +
        '<div class="meta-cell"><label>HVIL Loop / SRS DTCs</label><strong>' + (cs.hvil_closed ? "Closed" : "OPEN") + " · " + (cs.airbag_dtcs_present ? "DTCs Present" : "Clear") + "</strong></div>" +
        '<div class="meta-cell"><label>BMS Controller</label><strong>' + esc(rep.bms_address + " · " + rep.bms_sw_version) + "</strong></div>" +
        "</div>" +
        (hasSafetyEvent ? ('<p class="muted" style="margin:10px 0 0;font-size:12px;">' + esc(cs.summary) + "</p>") : "") +
        "</div></details>";
    }

    // ZONE 3C: Progressive Disclosure Drawer 2 — Workshop & Flashing Tools (Bench Mode + J2534 ROM Backup)
    const romTargetDefault = (hv.supported && hv.report) ? hv.report.bms_address : (ecus[0] ? ecus[0].descriptor.address : "0x7E0");
    const chosenEcu = (prevEcuSel && ecus.some(function (e) { return e.descriptor.address === prevEcuSel; })) ? prevEcuSel : romTargetDefault;
    const wsOpenAttr = (hvWorkshopOpen || Boolean(lastRomBackupReceipt) || (appState.passthrough && appState.passthrough.enabled)) ? " open" : "";
    html += '<details class="hv-drawer" id="hvWorkshopDrawer"' + wsOpenAttr + '>' +
      '<summary><span class="hv-drawer-sum-left"><span class="hv-drawer-chev">&#9654;</span>Workshop &amp; Flashing Tools (Bench Pack Mode · J2534 / DoIP ROM Backup)</span>' +
      '<span class="tag ' + (pf && pf.ready ? "ok" : "bad") + '">' + (pf && pf.ready ? "FLASH BRIDGE READY" : esc(fmtDeny(pf ? pf.deny_code : "LOCKED"))) + "</span></summary>" +
      '<div class="hv-drawer-body">';
    if (hv.supported && hv.report) {
      html += '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--hairline);">' +
        '<div><strong style="font-size:12.5px;">Out-of-Vehicle Bench Pack Mode</strong><div class="muted" style="font-size:11.5px;">Poll a removed HV battery pack directly on a workbench (12 V supply + 120 &Omega; CAN termination).</div></div>' +
        '<label class="switch-lbl"><input type="checkbox" id="chkHvBenchMode"' + (hv.report.bench_mode ? " checked" : "") + ' /><span class="sw-track"></span><span>Bench Mode (120 &Omega;)</span></label></div>';
    }
    html += '<p class="muted" style="margin:0 0 8px;font-size:12px;">Archive a CRC-32/SHA-256 verified full ECU/BMU ROM backup to the 16 MB Snapshot Vault before using external OEM portals (' + esc((pf && pf.portal_name) || "J2534") + ') or third-party J2534 flashers.</p>';
    if (pf && pf.checks) {
      html += '<ul class="chk-list" style="margin:8px 0;">' + pf.checks.map(function (c) {
        return '<li class="chk ' + (c.passed ? "ok" : "fail") + '"><div><strong>' + esc(c.label) + "</strong>" + (c.remediation ? ('<div class="muted" style="font-size:11px;">' + esc(c.remediation) + "</div>") : "") + '</div><span class="mono">' + esc(c.measured) + "</span></li>";
      }).join("") + "</ul>";
    }
    html += '<div class="set-row2" style="margin-top:10px;"><label>Target ECU / BMU for ROM Archive<select id="hvRomEcuSel" class="ctrl-select mono">' +
      ecus.map(function (e) {
        const d = e.descriptor;
        return '<option value="' + esc(d.address) + '"' + (d.address === chosenEcu ? " selected" : "") + ">" + esc(d.short_code + " (" + d.address + ") · " + d.hw_part) + "</option>";
      }).join("") + "</select></label>" +
      '<label>Pass-Through Protocol<select id="hvPtProtoSel" class="ctrl-select mono">' +
      '<option value="J2534_CAN_500K">J2534 CAN 500k (MUT-III / SPS2 / FDRS)</option>' +
      '<option value="J2534_CANFD">J2534 CAN-FD (E-GMP / Ultium)</option>' +
      '<option value="DOIP_ISO13400">DoIP 100BASE-TX (ISTA / XENTRY / ODIS / VIDA)</option>' +
      '<option value="KWP2000_KLINE">KWP2000 K-Line (Legacy)</option></select></label></div>' +
      '<div class="btn-row" style="margin-top:10px;">' +
      '<button id="btnBackupRom" class="btn btn-primary"' + (pf && pf.ready ? "" : " disabled") + '>Backup Full ECU/BMU ROM to Vault</button>' +
      '<button id="btnHvPtEnable" class="btn">' + ((appState.passthrough && appState.passthrough.enabled) ? "Exit Pass-Through Mode" : "Enable J2534 / DoIP Bridge") + "</button></div>";
    if (lastRomBackupReceipt) {
      html += '<div class="code-box mono" style="margin-top:10px;font-size:11.5px;"><strong>Vault #' + lastRomBackupReceipt.slot + " · " + esc(lastRomBackupReceipt.ecu_short_code) + " (" + (lastRomBackupReceipt.size_bytes / 1024).toFixed(0) + " KB)</strong><br/>" +
        esc(lastRomBackupReceipt.mcu_hint) + " · CRC " + esc(lastRomBackupReceipt.crc32_hex) + "<br/>" +
        esc(lastRomBackupReceipt.checksum_scheme) + '<br/><a href="/api/v1/vault/' + lastRomBackupReceipt.slot + '.sbbak.json" download>Download Verified ROM Archive (.sbbak.json) &nearr;</a></div>';
    }
    html += "</div></details>";

    host.innerHTML = html;

    const detDrw = document.getElementById("hvDetailsDrawer");
    if (detDrw) detDrw.addEventListener("toggle", function () { hvDetailsOpen = detDrw.open; });
    const wsDrw = document.getElementById("hvWorkshopDrawer");
    if (wsDrw) wsDrw.addEventListener("toggle", function () { hvWorkshopOpen = wsDrw.open; });

    const protoSel = document.getElementById("hvPtProtoSel");
    if (protoSel) protoSel.value = prevProtoSel || (pf && pf.protocol) || "J2534_CAN_500K";

    // Bind interactive chart modes, module filter, hover HUD, and click inspection
    host.querySelectorAll(".hv-mode-btn").forEach(function (b) {
      b.addEventListener("click", function () {
        hvChartMode = b.getAttribute("data-mode");
        renderHvBattery(true);
      });
    });
    const modSel = document.getElementById("hvModFilterSel");
    if (modSel) modSel.addEventListener("change", function () {
      hvModuleFilter = modSel.value;
      if (hvModuleFilter !== "ALL" && hvChartMode === "modules") hvChartMode = "voltage";
      renderHvBattery(true);
    });
    const btnAllMods = document.getElementById("btnHvShowAllMods");
    if (btnAllMods) btnAllMods.addEventListener("click", function () {
      hvModuleFilter = "ALL";
      renderHvBattery(true);
    });
    host.querySelectorAll("[data-mod-chip]").forEach(function (b) {
      b.addEventListener("click", function () {
        const m = b.getAttribute("data-mod-chip");
        hvModuleFilter = hvModuleFilter === m ? "ALL" : m;
        if (hvModuleFilter !== "ALL" && hvChartMode === "modules") hvChartMode = "voltage";
        renderHvBattery(true);
      });
    });
    if (hv.supported && hv.report) {
      const rep = hv.report;
      const cellById = {};
      (rep.cells || []).forEach(function (c) { cellById[c.cell_index] = c; });
      const avgRest = Math.round((rep.cells || []).reduce(function (s, c) { return s + c.rest_mv; }, 0) / Math.max(1, (rep.cells || []).length));
      const hudEl = document.getElementById("hvInspectHud");
      function bindHudButtons() {
        const bUnpin = document.getElementById("btnHvUnpin");
        if (bUnpin) bUnpin.addEventListener("click", function () { hvSelectedCellIdx = null; renderHvBattery(true); });
        const bZoom = document.getElementById("btnHvZoomMod");
        if (bZoom) bZoom.addEventListener("click", function () {
          hvModuleFilter = bZoom.getAttribute("data-zmod");
          if (hvChartMode === "modules") hvChartMode = "voltage";
          renderHvBattery(true);
        });
      }
      bindHudButtons();
      host.querySelectorAll("[data-hv-cell]").forEach(function (g) {
        const cid = Number(g.getAttribute("data-hv-cell"));
        g.addEventListener("mouseenter", function () {
          if (hvSelectedCellIdx !== null) return;
          if (!hudEl || !cellById[cid]) return;
          const info = formatHvCellHud(cellById[cid], avgRest, rep, false);
          hudEl.className = "hv-inspect-hud mono " + info.cls;
          hudEl.innerHTML = info.html;
          bindHudButtons();
        });
        g.addEventListener("click", function () {
          hvSelectedCellIdx = hvSelectedCellIdx === cid ? null : cid;
          renderHvBattery(true);
        });
      });
      host.querySelectorAll("[data-hv-mod]").forEach(function (g) {
        const mid = g.getAttribute("data-hv-mod");
        g.addEventListener("click", function () {
          hvModuleFilter = mid;
          hvChartMode = "voltage";
          renderHvBattery(true);
        });
      });
    }

    const btnLoad = document.getElementById("btnHvLoadTest");
    if (btnLoad) btnLoad.addEventListener("click", async function () {
      try {
        const r = await api("/api/v1/hv/load_test", {});
        appState = r.state; renderAllStatic();
        showToast("Under-load cell sag captured & archived to Backup #" + r.vault_slot + ".", true);
      } catch (err) { showToast(err.message || String(err), false); }
    });

    const btnPlotRoad = document.getElementById("btnHvPlotRoad");
    if (btnPlotRoad) btnPlotRoad.addEventListener("click", function () {
      const roadKeys = ["hv_cell_delta_mv", "hv_pack_current_a", "hv_isolation_kohm", "speed_kmh", "vbat_v"];
      const avail = new Set((channels || []).map(function (c) { return c.key; }));
      const next = roadKeys.filter(function (k) { return avail.has(k); });
      if (next.length) plottedKeys = new Set(next);
      focusedChKey = null;
      document.querySelectorAll(".nav-tab").forEach(function (x) { x.classList.toggle("active", x.dataset.view === "telemetry"); });
      document.querySelectorAll(".view").forEach(function (x) { x.classList.toggle("active", x.id === "view-telemetry"); });
      renderChannelSidebar();
      drawCharts();
      showToast("Plotted EV HV road-test sensors — press Record before driving.", true);
    });

    const chkBench = document.getElementById("chkHvBenchMode");
    if (chkBench) chkBench.addEventListener("change", async function () {
      try {
        const r = await api("/api/v1/hv/bench_mode", { enabled: chkBench.checked, terminated_120r: true });
        appState = r.state; renderAllStatic();
        showToast(chkBench.checked ? "Bench Pack Mode enabled (direct HV-BMS polling, 120 Ω verified)." : "Bench Pack Mode disabled.", true);
      } catch (err) { showToast(err.message || String(err), false); }
    });

    host.querySelectorAll(".hv-jump-wf").forEach(function (b) {
      b.addEventListener("click", function () {
        selectedWfCategory = "EV & High-Voltage";
        selectedWfId = b.getAttribute("data-wfid");
        document.querySelectorAll(".nav-tab").forEach(function (x) { x.classList.toggle("active", x.dataset.view === "replace"); });
        document.querySelectorAll(".view").forEach(function (x) { x.classList.toggle("active", x.id === "view-replace"); });
        renderWorkflows();
      });
    });

    const btnRom = document.getElementById("btnBackupRom");
    if (btnRom) btnRom.addEventListener("click", async function () {
      try {
        const addr = document.getElementById("hvRomEcuSel").value;
        const r = await api("/api/v1/passthrough/backup_rom", { ecu_address: addr });
        lastRomBackupReceipt = r.backup;
        appState = r.state; renderAllStatic();
        showToast("Archived " + (r.backup.size_bytes / 1024).toFixed(0) + " KB ROM backup for " + r.backup.ecu_short_code + " into Vault #" + r.backup.slot + ".", true);
      } catch (err) { showToast(err.message || String(err), false); }
    });

    const btnPt = document.getElementById("btnHvPtEnable");
    if (btnPt) btnPt.addEventListener("click", async function () {
      try {
        const nextEn = !(appState.passthrough && appState.passthrough.enabled);
        const proto = (document.getElementById("hvPtProtoSel") || {}).value || "J2534_CAN_500K";
        const r = await api("/api/v1/passthrough/mode", { enabled: nextEn, protocol: proto });
        appState = r.state; renderAllStatic();
        showToast(nextEn ? ("Anti-Brick Pass-Through Bridge enabled (" + proto + ").") : "Pass-Through Bridge disabled.", true);
      } catch (err) { showToast(err.message || String(err), false); }
    });
  }

  function computeTopoSig(st) {
    if (!st || !st.scan) return "";
    return JSON.stringify([
      st.scan.vin,
      st.scan.manufacturer_id,
      st.telemetry && st.telemetry.relay_mux,
      (st.scan.ecus || []).map(function (e) {
        return [e.descriptor.address, e.responsive, e.active_coding_hex, (e.dtcs || []).map(function (d) { return d.code; })];
      })
    ]);
  }
  let lastTopoRenderSig = "";

  function renderAllStatic() {
    renderHeader();
    renderSessionDropdown();
    renderChannelSidebar();
    lastTopoRenderSig = computeTopoSig(appState);
    renderTopology();
    renderWorkflows();
    renderHvBattery(true);
    renderVault();
    renderSettingsAndPacks();
    drawCharts();
  }

  let pollTickCount = 0;
  async function pollLive() {
    if (!liveRunning) return;
    try {
      const data = await api("/api/v1/telemetry/live?since=" + lastSeq);
      channels = data.channels;
      if (data.samples.length) {
        data.samples.forEach(function (s) { liveBuffer.push(s); lastSeq = Math.max(lastSeq, s.seq); });
        if (liveBuffer.length > 600) liveBuffer = liveBuffer.slice(-600);
      }
      if (appState) {
        const prevProcPhase = appState.procedure ? appState.procedure.phase : null;
        appState.telemetry = data.telemetry;
        appState.recording = data.recording;
        appState.procedure = data.procedure;
        renderActiveProcedureLive(false);
        if (prevProcPhase && data.procedure && prevProcPhase !== data.procedure.phase &&
            (data.procedure.phase === "COMPLETED" || data.procedure.phase === "FAILED" || data.procedure.phase === "ABORTED")) {
          const freshDone = await api("/api/v1/state");
          appState = freshDone;
          renderAllStatic();
          showToast(data.procedure.result_message, data.procedure.phase === "COMPLETED");
        }
      }
      renderHeader();
      updateInspectorLivePids();
      if (sourceMode === "live") { renderChannelSidebar(); drawCharts(); }

      // Refresh Part Replacement preconditions, Topology DTCs, HV Battery & Vault live every ~600 ms without wiping inputs!
      pollTickCount++;
      if (pollTickCount % 3 === 0) {
        const fresh = await api("/api/v1/state");
        const prevSnapCount = (appState && appState.snapshots ? appState.snapshots.length : 0);
        const vehChanged = fresh.scan.vin !== appState.scan.vin || fresh.scan.manufacturer_id !== appState.scan.manufacturer_id;
        appState = fresh;
        if (vehChanged) {
          channels = fresh.channels; liveBuffer = []; lastSeq = 0; customZoomRange = null;
          selectedWfId = null; lastExecReceipt = null; lastRomBackupReceipt = null;
          hvModuleFilter = "ALL"; hvSelectedCellIdx = null; lastHvRenderSig = ""; lastProcRenderSig = "";
          renderAllStatic();
        } else {
          renderSessionDropdown();
          renderWorkflowPreconditionsOnly();
          const newTopoSig = computeTopoSig(fresh);
          if (newTopoSig !== lastTopoRenderSig) {
            lastTopoRenderSig = newTopoSig;
            renderTopology();
            renderHeader();
          }
          renderHvBattery(false);
          if ((fresh.snapshots ? fresh.snapshots.length : 0) !== prevSnapCount) {
            renderVault();
          }
        }
      }
    } catch (_) {}
  }

  let lastFrameMs = performance.now();
  function replayTick(nowMs) {
    if (sourceMode !== "live" && replayPlaying && replayRec && replayRec.samples.length) {
      const advance = ((nowMs - lastFrameMs) / 1000) * 10 * replaySpeed;
      if (advance >= 1) {
        replayIdx += Math.floor(advance); lastFrameMs = nowMs;
        if (replayIdx >= replayRec.samples.length) {
          if (replayLoop) replayIdx = 0;
          else { replayIdx = replayRec.samples.length - 1; replayPlaying = false; renderHeader(); }
        }
        renderChannelSidebar(); drawCharts();
      }
    } else lastFrameMs = nowMs;
    requestAnimationFrame(replayTick);
  }

  function togglePlayPause() {
    if (sourceMode === "live") liveRunning = !liveRunning;
    else if (replayRec) replayPlaying = !replayPlaying;
    renderHeader(); drawCharts();
  }

  async function runUnifiedFirmwareInstall() {
    if (!selectedFwFile) {
      showToast("Choose a .sbfw or .bin firmware bundle first.", false);
      return;
    }
    const wrap = document.getElementById("fwProgressWrap");
    const fill = document.getElementById("fwProgFill");
    const stage = document.getElementById("fwProgStage");
    const pct = document.getElementById("fwProgPct");
    const list = document.getElementById("fwProgSteps");
    const btn = document.getElementById("btnOtaRun");
    const fname = selectedFwFile.name;
    const fsize = selectedFwFile.size;

    btn.disabled = true;
    wrap.classList.remove("hidden");
    stage.textContent = "Uploading " + fname + " to adapter…";
    pct.textContent = "10%";
    fill.style.width = "10%";
    list.innerHTML = '<li class="active">Sending bundle to backend installer…</li>';

    try {
      const r = await api("/api/v1/ota/install", { filename: fname, size_bytes: fsize });
      if (!r.ok) {
        stage.textContent = "Install Failed";
        showToast(r.error || "Firmware install rejected.", false);
        return;
      }
      const steps = r.steps || [];
      appState = r.state;
      list.innerHTML = steps.map(function (s) { return '<li class="done">✓ ' + esc(s.label) + "</li>"; }).join("");
      stage.textContent = "Update Complete";
      pct.textContent = "100%";
      fill.style.width = "100%";
      renderSettingsAndPacks();
      showToast("Installed firmware bundle '" + fname + "' (Wi-Fi Host + Diagnostic Core updated).", true);
    } catch (err) {
      stage.textContent = "Install Error";
      showToast(err.message || String(err), false);
    } finally {
      btn.disabled = false;
    }
  }

  function bindEvents() {
    document.querySelectorAll(".nav-tab").forEach(function (t) {
      t.addEventListener("click", function () {
        document.querySelectorAll(".nav-tab").forEach(function (x) { x.classList.remove("active"); });
        document.querySelectorAll(".view").forEach(function (x) { x.classList.remove("active"); });
        t.classList.add("active");
        document.getElementById("view-" + t.dataset.view).classList.add("active");
        if (t.dataset.view === "telemetry") drawCharts();
        else api("/api/v1/state").then(function (st) { appState = st; renderAllStatic(); });
      });
    });

    // Settings sub-tabs (Adapter vs Vehicle Packs & Sources)
    document.querySelectorAll("[data-settab]").forEach(function (b) {
      b.addEventListener("click", function () {
        document.querySelectorAll("[data-settab]").forEach(function (x) { x.classList.remove("active"); });
        document.querySelectorAll(".settab").forEach(function (x) { x.classList.add("hidden"); x.classList.remove("active"); });
        b.classList.add("active");
        const target = document.getElementById("settab-" + b.dataset.settab);
        target.classList.remove("hidden"); target.classList.add("active");
      });
    });

    function applyTheme(theme) {
      const root = document.documentElement;
      root.setAttribute("data-theme", theme);
      try { localStorage.setItem("sb-theme", theme); } catch (_) {}
      const btn = document.getElementById("btnTheme");
      if (btn) {
        btn.innerHTML = (theme === "night" ? ICO.sun + '<span class="nav-lbl">Daylight Bench</span>' : ICO.moon + '<span class="nav-lbl">Night Bay</span>');
      }
      drawCharts();
    }
    try {
      const savedTheme = localStorage.getItem("sb-theme");
      if (savedTheme === "daylight" || savedTheme === "night") applyTheme(savedTheme);
    } catch (_) {}

    document.getElementById("btnTheme").addEventListener("click", function () {
      const cur = document.documentElement.getAttribute("data-theme") || "night";
      applyTheme(cur === "night" ? "daylight" : "night");
    });

    document.getElementById("btnLiveToggle").addEventListener("click", togglePlayPause);
    document.getElementById("btnTransportPlay").addEventListener("click", togglePlayPause);

    // Unified Sensor Filtering
    document.getElementById("sensorFilter").addEventListener("input", function (e) { sensorFilter = e.target.value; renderChannelSidebar(); });
    document.getElementById("sensorGroupSelect").addEventListener("change", function (e) { selectedGroup = e.target.value; renderChannelSidebar(); });
    document.getElementById("btnSensorReset").addEventListener("click", function () {
      sensorFilter = ""; selectedGroup = "ALL"; document.getElementById("sensorFilter").value = ""; renderChannelSidebar();
    });

    // Unified Part Replacement Filtering
    document.getElementById("wfSearchInput").addEventListener("input", function (e) { wfSearchQuery = e.target.value; renderWorkflows(); });
    document.getElementById("wfCategorySelect").addEventListener("change", function (e) { selectedWfCategory = e.target.value; renderWorkflows(); });
    const commFilterEl = document.getElementById("wfCommunitySelect");
    if (commFilterEl) commFilterEl.addEventListener("change", function (e) { selectedWfCommunity = e.target.value; renderWorkflows(); });
    document.getElementById("btnWfReset").addEventListener("click", function () {
      wfSearchQuery = ""; selectedWfCategory = "ALL"; selectedWfCommunity = "ALL";
      document.getElementById("wfSearchInput").value = "";
      if (commFilterEl) commFilterEl.value = "ALL";
      renderWorkflows();
    });

    // Pack Search
    document.getElementById("packSearchInput").addEventListener("input", function (e) { packSearchQuery = e.target.value; renderSettingsAndPacks(); });

    // Layout, Y-Scale & Zoom controls
    document.querySelectorAll("[data-layout]").forEach(function (b) {
      b.addEventListener("click", function () {
        document.querySelectorAll("[data-layout]").forEach(function (x) { x.classList.remove("active"); });
        b.classList.add("active"); layoutMode = b.dataset.layout; drawCharts();
      });
    });
    document.querySelectorAll("[data-scale]").forEach(function (b) {
      b.addEventListener("click", function () {
        document.querySelectorAll("[data-scale]").forEach(function (x) { x.classList.remove("active"); });
        b.classList.add("active"); scaleMode = b.dataset.scale; drawCharts();
      });
    });
    const zoomSteps = [10, 30, 60, 0];
    document.getElementById("zoomSelect").addEventListener("change", function (e) {
      windowSec = Number(e.target.value); customZoomRange = null; renderHeader(); drawCharts();
    });
    document.getElementById("btnZoomIn").addEventListener("click", function () {
      const idx = zoomSteps.indexOf(windowSec);
      windowSec = zoomSteps[Math.max(0, (idx === -1 ? 1 : idx) - 1)];
      customZoomRange = null; document.getElementById("zoomSelect").value = String(windowSec); renderHeader(); drawCharts();
    });
    document.getElementById("btnZoomOut").addEventListener("click", function () {
      const idx = zoomSteps.indexOf(windowSec);
      windowSec = zoomSteps[Math.min(zoomSteps.length - 1, (idx === -1 ? 1 : idx) + 1)];
      customZoomRange = null; document.getElementById("zoomSelect").value = String(windowSec); renderHeader(); drawCharts();
    });
    document.getElementById("btnResetZoom").addEventListener("click", function () {
      customZoomRange = null; renderHeader(); drawCharts();
    });

    // Recording, Clearing & Deleting
    document.getElementById("btnRecToggle").addEventListener("click", async function () {
      if (appState && appState.recording) {
        const r = await api("/api/v1/recorder/stop", {});
        appState = r.state; renderAllStatic();
        if (r.saved && r.saved.sample_count > 0) {
          sourceMode = r.saved.id; customZoomRange = null;
          replayRec = await api("/api/v1/recordings/" + encodeURIComponent(sourceMode));
          channels = replayRec.channels; replayIdx = 0; replayPlaying = false;
          renderHeader(); renderSessionDropdown(); renderChannelSidebar(); drawCharts();
          showToast("Drive saved (" + r.saved.sample_count + " samples, " + r.saved.duration_s + "s).", true);
        }
      } else {
        liveRunning = true; customZoomRange = null;
        const r = await api("/api/v1/recorder/start", { name: "" });
        appState = r.state; sourceMode = "live"; renderHeader(); renderSessionDropdown();
      }
    });

    document.getElementById("btnClearLive").addEventListener("click", async function () {
      await api("/api/v1/telemetry/clear", {});
      liveBuffer = []; customZoomRange = null; drawCharts();
      showToast("Cleared live telemetry buffer.", true);
    });
    document.getElementById("btnDeleteRec").addEventListener("click", async function () {
      if (sourceMode === "live") return;
      const delId = sourceMode;
      const r = await api("/api/v1/recordings/delete", { recording_id: delId });
      appState = r.state; sourceMode = "live"; replayRec = null; replayPlaying = false; customZoomRange = null;
      renderAllStatic(); showToast("Deleted recording.", true);
    });

    async function dropInlineFlag() {
      const inp = document.getElementById("flagLabelInput");
      const count = (appState && appState.recording && appState.recording.bookmarks ? appState.recording.bookmarks.length : 0) + 1;
      const lbl = inp.value.trim() || ("Event #" + count);
      const r = await api("/api/v1/recorder/bookmark", { label: lbl, severity: "INFO" });
      appState = r.state; inp.value = ""; drawCharts(); showToast("Flagged '" + lbl + "'.", true);
    }
    document.getElementById("btnBookmark").addEventListener("click", dropInlineFlag);
    document.getElementById("flagLabelInput").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); dropInlineFlag(); } });

    document.getElementById("sessionSelect").addEventListener("change", async function (e) {
      sourceMode = e.target.value; hoverIdx = null; customZoomRange = null;
      if (sourceMode === "live") { replayRec = null; replayPlaying = false; }
      else {
        replayRec = await api("/api/v1/recordings/" + encodeURIComponent(sourceMode));
        channels = replayRec.channels; replayIdx = 0; replayPlaying = false;
      }
      renderHeader(); renderSessionDropdown(); renderChannelSidebar(); drawCharts();
    });

    document.getElementById("btnStepBack").addEventListener("click", function () {
      if (sourceMode !== "live" && replayRec) { replayPlaying = false; replayIdx = Math.max(0, replayIdx - 5); renderHeader(); renderChannelSidebar(); drawCharts(); }
    });
    document.getElementById("btnStepFwd").addEventListener("click", function () {
      if (sourceMode !== "live" && replayRec) { replayPlaying = false; replayIdx = Math.min(replayRec.samples.length - 1, replayIdx + 5); renderHeader(); renderChannelSidebar(); drawCharts(); }
    });
    document.getElementById("playSpeed").addEventListener("change", function (e) { replaySpeed = Number(e.target.value); });
    document.getElementById("btnLoop").addEventListener("click", function (e) { replayLoop = !replayLoop; e.target.classList.toggle("active", replayLoop); });

    // Main Canvas: Hover Crosshair + Click-Drag to ZOOM + Double-click to Reset Zoom!
    const canvas = document.getElementById("telemetryCanvas");
    function idxFromMouse(evt) {
      const rect = canvas.getBoundingClientRect(), samples = activeSamples();
      if (samples.length < 2) return null;
      return Math.round(Math.max(0, Math.min(1, (evt.clientX - rect.left - lastPlotGeom.padL) / Math.max(1, lastPlotGeom.plotW))) * (samples.length - 1));
    }
    canvas.addEventListener("mousemove", function (evt) { hoverIdx = idxFromMouse(evt); if (dragStartIdx !== null) dragEndIdx = hoverIdx; drawCharts(); });
    canvas.addEventListener("mousedown", function (evt) { dragStartIdx = idxFromMouse(evt); dragEndIdx = dragStartIdx; });
    window.addEventListener("mouseup", function () {
      if (dragStartIdx !== null && dragEndIdx !== null && Math.abs(dragEndIdx - dragStartIdx) >= 3) {
        const samples = activeSamples();
        const a = Math.min(dragStartIdx, dragEndIdx), b = Math.max(dragStartIdx, dragEndIdx);
        if (samples[a] && samples[b]) {
          customZoomRange = { tMin: samples[a].t_s, tMax: samples[b].t_s };
          if (sourceMode === "live") liveRunning = false;
          renderHeader();
        }
      }
      dragStartIdx = null; dragEndIdx = null; drawCharts();
    });
    canvas.addEventListener("dblclick", function () { customZoomRange = null; renderHeader(); drawCharts(); });
    canvas.addEventListener("mouseleave", function () { hoverIdx = null; drawCharts(); });

    // Bottom Overview Timeline: Real Left / Center / Right Handles to Move & Extend Viewport!
    const scrub = document.getElementById("scrubberCanvas");
    function overviewGeometry() {
      const all = allSourceSamples(), vis = activeSamples();
      if (all.length < 2 || vis.length < 2) return null;
      const rect = scrub.getBoundingClientRect();
      const t0 = all[0].t_s, t1 = Math.max(t0 + 0.1, all[all.length - 1].t_s);
      const xOf = function (t) { return ((t - t0) / (t1 - t0)) * rect.width; };
      return {
        rect: rect, t0: t0, t1: t1,
        vMin: vis[0].t_s, vMax: vis[vis.length - 1].t_s,
        vx0: xOf(vis[0].t_s), vx1: xOf(vis[vis.length - 1].t_s)
      };
    }
    function hitOverviewZone(mx, g) {
      if (Math.abs(mx - g.vx0) <= 10) return "left";
      if (Math.abs(mx - g.vx1) <= 10) return "right";
      if (mx > g.vx0 + 10 && mx < g.vx1 - 10) return "move";
      return "jump";
    }
    scrub.addEventListener("mousemove", function (e) {
      if (overviewDrag) return;
      const g = overviewGeometry();
      if (!g) return;
      const z = hitOverviewZone(e.clientX - g.rect.left, g);
      scrub.style.cursor = (z === "left" || z === "right") ? "ew-resize" : (z === "move" ? "grab" : "pointer");
    });
    scrub.addEventListener("mousedown", function (e) {
      const g = overviewGeometry();
      if (!g) return;
      const mx = e.clientX - g.rect.left;
      const z = hitOverviewZone(mx, g);
      if (sourceMode === "live") liveRunning = false;
      if (z === "jump") {
        const span = Math.max(2.0, g.vMax - g.vMin);
        const centerT = g.t0 + (mx / g.rect.width) * (g.t1 - g.t0);
        const nMin = Math.max(g.t0, Math.min(g.t1 - span, centerT - span * 0.5));
        customZoomRange = { tMin: nMin, tMax: Math.min(g.t1, nMin + span) };
        if (sourceMode !== "live" && replayRec) {
          replayIdx = Math.round(Math.max(0, Math.min(1, mx / g.rect.width)) * (replayRec.samples.length - 1));
        }
        renderHeader(); renderChannelSidebar(); drawCharts();
        return;
      }
      overviewDrag = { mode: z, startX: e.clientX, origMin: g.vMin, origMax: g.vMax, t0: g.t0, t1: g.t1, width: g.rect.width };
      scrub.style.cursor = z === "move" ? "grabbing" : "ew-resize";
    });
    window.addEventListener("mousemove", function (e) {
      if (!overviewDrag) return;
      const dt = ((e.clientX - overviewDrag.startX) / Math.max(1, overviewDrag.width)) * (overviewDrag.t1 - overviewDrag.t0);
      const minSpan = 1.0;
      let nMin = overviewDrag.origMin, nMax = overviewDrag.origMax;
      if (overviewDrag.mode === "move") {
        const span = overviewDrag.origMax - overviewDrag.origMin;
        nMin = Math.max(overviewDrag.t0, Math.min(overviewDrag.t1 - span, overviewDrag.origMin + dt));
        nMax = nMin + span;
      } else if (overviewDrag.mode === "left") {
        nMin = Math.max(overviewDrag.t0, Math.min(overviewDrag.origMax - minSpan, overviewDrag.origMin + dt));
      } else if (overviewDrag.mode === "right") {
        nMax = Math.min(overviewDrag.t1, Math.max(overviewDrag.origMin + minSpan, overviewDrag.origMax + dt));
      }
      customZoomRange = { tMin: nMin, tMax: nMax };
      renderHeader(); renderChannelSidebar(); drawCharts();
    });
    window.addEventListener("mouseup", function () { overviewDrag = null; });

    document.getElementById("canvasWrap").addEventListener("scroll", function () {
      if (hoverIdx !== null) drawCharts();
    });

    window.addEventListener("keydown", function (e) {
      if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT")) return;
      if (e.code === "Space") { e.preventDefault(); togglePlayPause(); }
      else if (e.code === "Escape" && focusedChKey) { focusedChKey = null; drawCharts(); }
      else if (e.code === "ArrowLeft") document.getElementById("btnStepBack").click();
      else if (e.code === "ArrowRight") document.getElementById("btnStepFwd").click();
    });

    // Wi-Fi AP/Client + Password Toggle + Scan + Bus Auto-Detect + Unified Firmware Drag-Drop
    document.getElementById("cfgWifiMode").addEventListener("change", syncWifiModeFields);
    document.getElementById("cfgBusAuto").addEventListener("change", syncBusAutoFields);
    document.querySelectorAll(".pw-toggle").forEach(function (b) {
      b.addEventListener("click", function () {
        const inp = document.getElementById(b.getAttribute("data-target"));
        const show = inp.type === "password";
        inp.type = show ? "text" : "password";
        b.textContent = show ? "Hide" : "Show";
      });
    });
    document.getElementById("btnScanWifi").addEventListener("click", async function () {
      const r = await api("/api/v1/wifi/scan");
      const box = document.getElementById("wifiScanResults");
      box.classList.remove("hidden");
      box.innerHTML = r.networks.map(function (n) {
        return '<button type="button" class="scan-net-btn" data-ssid="' + esc(n.ssid) + '"><strong>' + esc(n.ssid) + '</strong><span class="mono muted">' + esc(n.security) + " · " + n.rssi + " dBm</span></button>";
      }).join("");
      box.querySelectorAll(".scan-net-btn").forEach(function (nb) {
        nb.addEventListener("click", function () {
          document.getElementById("cfgWifiClientSsid").value = nb.getAttribute("data-ssid");
          box.classList.add("hidden");
        });
      });
    });

    const fwIn = document.getElementById("fwFileInput"), fwDz = document.getElementById("fwDropzone");
    fwDz.addEventListener("click", function () { fwIn.click(); });
    fwIn.addEventListener("change", function () {
      if (fwIn.files[0]) { selectedFwFile = fwIn.files[0]; document.getElementById("fwDropLabel").innerHTML = "Selected: <strong>" + esc(selectedFwFile.name) + "</strong> (" + (selectedFwFile.size / 1024).toFixed(1) + " KB)"; }
    });
    fwDz.addEventListener("dragover", function (e) { e.preventDefault(); fwDz.classList.add("dragover"); });
    fwDz.addEventListener("dragleave", function () { fwDz.classList.remove("dragover"); });
    fwDz.addEventListener("drop", function (e) {
      e.preventDefault(); fwDz.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files[0]) {
        selectedFwFile = e.dataTransfer.files[0];
        document.getElementById("fwDropLabel").innerHTML = "Selected: <strong>" + esc(selectedFwFile.name) + "</strong> (" + (selectedFwFile.size / 1024).toFixed(1) + " KB)";
      }
    });
    document.getElementById("btnOtaRun").addEventListener("click", runUnifiedFirmwareInstall);

    // Global actions
    document.getElementById("btnPackAutodetect").addEventListener("click", async function () {
      const r = await api("/api/v1/vehicle/autodetect", {});
      appState = r.state; channels = r.state.channels; liveBuffer = []; lastSeq = 0;
      selectedWfId = null; lastExecReceipt = null; renderAllStatic();
      showToast("Auto-detected platform '" + appState.scan.manufacturer_id + "' from VIN " + appState.scan.vin + ".", true);
    });
    document.getElementById("btnRescan").addEventListener("click", async function () {
      appState = await api("/api/v1/state"); renderAllStatic(); showToast("Rescanned all vehicle ECUs.", true);
    });
    document.getElementById("btnClearAll").addEventListener("click", async function () {
      const r = await api("/api/v1/dtcs/clear", {}); appState = r.state; renderAllStatic(); showToast("Cleared all DTCs.", true);
    });
    async function togglePtGlobal() {
      const next = !(appState && appState.passthrough && appState.passthrough.enabled);
      const r = await api("/api/v1/passthrough/mode", { enabled: next, protocol: "J2534_DOIP" });
      appState = r.state; renderAllStatic();
      showToast(next ? "Pass-Through Mode ENABLED (J2534 / DoIP)." : "Pass-Through Mode disabled.", true);
    }
    document.getElementById("btnPtToggle").addEventListener("click", togglePtGlobal);
    document.getElementById("hdrPassthrough").addEventListener("click", togglePtGlobal);

    const fIn = document.getElementById("backupFileInput"), dz = document.getElementById("backupDropzone");
    document.getElementById("btnBrowseBackup").addEventListener("click", function () { fIn.click(); });
    dz.addEventListener("click", function () { fIn.click(); });
    fIn.addEventListener("change", function () { if (fIn.files[0]) handleBackupFile(fIn.files[0]); fIn.value = ""; });
    dz.addEventListener("dragover", function (e) { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", function () { dz.classList.remove("dragover"); });
    dz.addEventListener("drop", function (e) {
      e.preventDefault(); dz.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files[0]) handleBackupFile(e.dataTransfer.files[0]);
    });

    document.getElementById("btnSaveSettings").addEventListener("click", async function () {
      const payload = {
        wifi_enabled: document.getElementById("cfgWifiOn").checked,
        wifi_mode: document.getElementById("cfgWifiMode").value,
        wifi_ssid: document.getElementById("cfgWifiSsid").value.trim(),
        wifi_password: document.getElementById("cfgWifiPass").value,
        wifi_client_ssid: document.getElementById("cfgWifiClientSsid").value.trim(),
        wifi_client_password: document.getElementById("cfgWifiClientPass").value,
        wifi_client_dhcp: document.getElementById("cfgWifiDhcp").checked,
        wifi_client_ip: document.getElementById("cfgWifiClientIp").value.trim(),
        wifi_channel: Number(document.getElementById("cfgWifiCh").value),
        wifi_security: document.getElementById("cfgWifiSec").value,
        ble_enabled: document.getElementById("cfgBleOn").checked,
        ble_name: document.getElementById("cfgBleName").value.trim(),
        ble_pairing: document.getElementById("cfgBlePair").value,
        usbc_mode: document.getElementById("cfgUsbMode").value,
        bus_auto_detect: document.getElementById("cfgBusAuto").checked,
        write_guard_min_v: Number(document.getElementById("cfgMinV").value),
        ev_sleep_minutes: Number(document.getElementById("cfgSleepMin").value),
        led_brightness: document.getElementById("cfgLed").value,
        buzzer_enabled: document.getElementById("cfgBuzzer").checked
      };
      const r = await api("/api/v1/settings", payload);
      appState = r.state; renderAllStatic();
      showToast("Adapter settings saved.", true);
    });
    window.addEventListener("resize", drawCharts);
  }

  bindEvents();
  api("/api/v1/state").then(function (st) {
    appState = st; channels = st.channels; renderAllStatic();
    pollLive();
    setInterval(pollLive, 200);
    requestAnimationFrame(replayTick);
  });
})();
