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
  let windowSec = 30;
  let customZoomRange = null; // { tMin, tMax } set by dragging on chart or panning bottom overview
  let hoverIdx = null;
  let dragStartIdx = null;
  let dragEndIdx = null;
  let overviewDrag = null; // { mode: "left"|"right"|"move", startX, origMin, origMax }

  // Selection & Filters
  let selectedGroup = "ALL";
  let sensorFilter = "";
  let selectedEcu = null;
  let selectedWfCategory = "ALL";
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
  function fmtMux(v) { return MUX_LABELS[v] || v; }
  function fmtBus(v) { return BUS_LABELS[v] || v; }
  function fmtGate(v) { return GATE_LABELS[v] || v; }
  function fmtDeny(v) { return DENY_LABELS[v] || v; }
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

  function renderHeader() {
    if (!appState) return;
    const s = appState.scan, t = appState.telemetry;
    document.getElementById("hdrVin").textContent = s.vin;
    document.getElementById("hdrModel").textContent = s.manufacturer_name + " — " + s.model_name;
    document.getElementById("hdrVbat").textContent = (t.vbat_mv / 1000).toFixed(2) + " V";
    document.getElementById("hdrSpeed").textContent = t.speed_kmh + " km/h";
    document.getElementById("hdrVbatChip").className = "vbat-pill" + (t.vbat_mv < 12400 ? " low" : "");

    const safe = t.vbat_mv >= 12400 && t.vbat_mv <= 15200 && t.speed_kmh === 0 && t.ignition_on;
    const gp = document.getElementById("hdrGuard");
    gp.className = "guard-badge " + (safe ? "ok" : "bad");
    gp.textContent = safe ? "WRITE ARMED" : "WRITE LOCKED";

    const pt = appState.passthrough || { enabled: false };
    document.getElementById("hdrPassthrough").classList.toggle("hidden", !pt.enabled);

    const dtcTotal = s.ecus.reduce(function (a, e) { return a + e.dtcs.length; }, 0);
    document.getElementById("dtcPill").textContent = String(dtcTotal);
    document.getElementById("wfPill").textContent = String(appState.workflows.length);
    document.getElementById("vaultPill").textContent = String(appState.snapshots.length);

    const isPlaying = sourceMode === "live" ? liveRunning : replayPlaying;
    const btnLive = document.getElementById("btnLiveToggle");
    btnLive.className = "btn btn-live " + (isPlaying ? "running" : "paused");
    btnLive.textContent = isPlaying ? "⏸ Pause" : "▶ Play";
    document.getElementById("btnTransportPlay").textContent = isPlaying ? "⏸ Pause" : "▶ Play";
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
      btnRec.className = "btn btn-rec recording"; btnRec.textContent = "■ Stop";
      btnBm.disabled = false; inpFlag.disabled = false;
      stChip.className = "mono status-chip rec";
      stChip.textContent = "REC " + fmtTime(rec.duration_s) + " · " + rec.sample_count + " pts";
    } else {
      btnRec.className = "btn btn-rec"; btnRec.textContent = "● Record";
      btnBm.disabled = true; inpFlag.disabled = true;
      if (sourceMode !== "live") {
        stChip.className = "mono status-chip replay";
        stChip.textContent = (replayPlaying ? "PLAYING" : "PAUSED") + " · " + (replayRec ? replayRec.samples.length + " pts" : "");
      } else {
        stChip.className = "mono status-chip " + (liveRunning ? "live" : "paused");
        stChip.textContent = liveRunning ? "LIVE · 10 Hz" : "PAUSED";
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
        (t.vbat_mv / 1000).toFixed(2) + " V · KL15 " + (t.ignition_on ? "ON" : "OFF") + " · " + t.speed_kmh + " km/h";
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

  function sparklineSvg(samples, ch) {
    if (samples.length < 2) return "";
    const step = Math.max(1, Math.floor(samples.length / 40));
    const pts = [], span = Math.max(1e-6, ch.max_scale - ch.min_scale);
    let idx = 0, total = Math.max(1, Math.floor(samples.length / step));
    for (let i = 0; i < samples.length; i += step) {
      const v = samples[i].values[ch.key];
      if (v === undefined) continue;
      pts.push(((idx / total) * 100).toFixed(1) + "," + (14 - Math.max(0, Math.min(1, (v - ch.min_scale) / span)) * 12).toFixed(1));
      idx++;
    }
    return '<svg class="ch-spark" viewBox="0 0 100 15" preserveAspectRatio="none"><polyline fill="none" stroke="' + chColor(ch) + '" stroke-width="1.5" points="' + pts.join(" ") + '"/></svg>';
  }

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
    let visibleCnt = 0;
    channels.forEach(function (ch) {
      if (selectedGroup !== "ALL" && ch.group !== selectedGroup) return;
      if (q && ch.name.toLowerCase().indexOf(q) === -1 && ch.group.toLowerCase().indexOf(q) === -1) return;
      if (!groups[ch.group]) groups[ch.group] = [];
      groups[ch.group].push(ch);
      visibleCnt++;
    });

    document.getElementById("sensorMatchCount").textContent = visibleCnt + " / " + channels.length;
    document.getElementById("btnSensorReset").classList.toggle("hidden", selectedGroup === "ALL" && !q);

    let html = "";
    Object.keys(groups).forEach(function (g) {
      html += '<div class="ch-group">' + esc(g) + "</div>";
      groups[g].forEach(function (ch) {
        const on = plottedKeys.has(ch.key), col = chColor(ch);
        const cv = cur && cur.values[ch.key] !== undefined ? cur.values[ch.key] : null;
        const alarm = cv !== null && ((ch.warn_low !== null && cv < ch.warn_low) || (ch.warn_high !== null && cv > ch.warn_high));
        const valStr = cv === null ? "—" : (Math.abs(cv) >= 100 ? cv.toFixed(0) : (Math.abs(cv) >= 10 ? cv.toFixed(1) : cv.toFixed(2)));
        html += '<div class="ch-row' + (on ? " active" : "") + (alarm ? " alarm" : "") + '" data-ch="' + esc(ch.key) + '">';
        html += '<input type="checkbox" class="ch-chk" data-ch="' + esc(ch.key) + '"' + (on ? " checked" : "") + " />";
        html += '<div class="ch-info" data-ch="' + esc(ch.key) + '"><div class="ch-name" title="' + esc(ch.name) + '">' + esc(ch.name) + "</div>" + sparklineSvg(samples, ch) + "</div>";
        html += '<div class="ch-val mono">' + valStr + '<div class="ch-unit">' + esc(ch.unit) + "</div></div>";
        html += '<input type="color" class="ch-color-in" data-ch="' + esc(ch.key) + '" value="' + col + '" title="Change trace color" /></div>';
      });
    });

    const host = document.getElementById("channelList");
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
      inp.addEventListener("input", function () {
        customColors[inp.getAttribute("data-ch")] = inp.value;
        drawCharts();
      });
    });
  }

  function hexToRgba(hex, alpha) {
    const h = hex.replace("#", "");
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4, 6), 16) + "," + alpha + ")";
  }

  function drawCharts() {
    const wrap = document.getElementById("canvasWrap"), canvas = document.getElementById("telemetryCanvas");
    if (!wrap || !canvas || wrap.clientWidth < 10) return;

    const samples = activeSamples();
    const activeChs = channels.filter(function (c) { return plottedKeys.has(c.key); });
    const cSample = cursorSample(samples);

    // Rich Overlaid Legend Strip (so Overlaid mode NEVER loses values or scale ranges!)
    const olBar = document.getElementById("overlaidLegend");
    if (layoutMode === "overlaid" && activeChs.length) {
      olBar.classList.remove("hidden");
      olBar.innerHTML = activeChs.map(function (c) {
        const v = cSample && cSample.values[c.key] !== undefined ? cSample.values[c.key] : "—";
        return '<span class="ol-item mono"><i class="ol-dot" style="background:' + chColor(c) + '"></i><strong>' +
          esc(c.name) + ": " + v + " " + esc(c.unit) + '</strong> <span class="muted">[' + c.min_scale + "–" + c.max_scale + "]</span></span>";
      }).join("");
    } else {
      olBar.classList.add("hidden");
    }

    const dpr = window.devicePixelRatio || 1;
    const W = wrap.clientWidth, H = wrap.clientHeight;
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cs = getComputedStyle(document.documentElement);
    const bgCol = cs.getPropertyValue("--surface").trim();
    const gridCol = cs.getPropertyValue("--grid").trim();
    const hairCol = cs.getPropertyValue("--hairline").trim();
    const inkCol = cs.getPropertyValue("--ink").trim();
    const mutedCol = cs.getPropertyValue("--muted").trim();
    const badCol = cs.getPropertyValue("--bad").trim();
    const warnCol = cs.getPropertyValue("--warn").trim();

    ctx.fillStyle = bgCol; ctx.fillRect(0, 0, W, H);
    if (samples.length < 2 || !activeChs.length) { drawScrubber(); return; }

    const padL = 74, padR = 24, padT = 14, padB = 28;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const t0 = samples[0].t_s, t1 = Math.max(t0 + 0.1, samples[samples.length - 1].t_s);
    const xOfT = function (t) { return padL + ((t - t0) / (t1 - t0)) * plotW; };

    ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
    ctx.font = "11px ui-monospace, Menlo, monospace"; ctx.fillStyle = mutedCol;
    for (let d = 0; d <= 10; d++) {
      const gx = padL + (d / 10) * plotW;
      ctx.beginPath(); ctx.moveTo(gx, padT); ctx.lineTo(gx, padT + plotH); ctx.stroke();
      ctx.textAlign = d === 0 ? "left" : (d === 10 ? "right" : "center");
      ctx.fillText(fmtTime(t0 + (d / 10) * (t1 - t0)), gx, H - 8);
    }
    ctx.textAlign = "left";

    // Drag-to-Zoom selection box
    if (dragStartIdx !== null && dragEndIdx !== null && dragStartIdx !== dragEndIdx) {
      const a = Math.min(dragStartIdx, dragEndIdx), b = Math.max(dragStartIdx, dragEndIdx);
      if (a >= 0 && b < samples.length) {
        const xA = xOfT(samples[a].t_s), xB = xOfT(samples[b].t_s);
        ctx.fillStyle = "rgba(29, 78, 216, 0.16)";
        ctx.fillRect(xA, padT, xB - xA, plotH);
        ctx.strokeStyle = "#1D4ED8"; ctx.strokeRect(xA, padT, xB - xA, plotH);
      }
    }

    // Overlaid mode uses neutral 0-100% normalized Y-axis (each channel's real min-max & live value is in the legend + tooltip)
    if (layoutMode === "overlaid") {
      for (let g = 0; g <= 4; g++) {
        const gy = padT + (g / 4) * plotH;
        ctx.strokeStyle = gridCol;
        ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(padL + plotW, gy); ctx.stroke();
        ctx.fillStyle = mutedCol;
        ctx.fillText((100 - g * 25) + "%", 18, gy + 4);
      }
    }

    const laneCount = layoutMode === "stacked" ? activeChs.length : 1;
    const laneH = plotH / laneCount;

    activeChs.forEach(function (ch, idx) {
      const col = chColor(ch);
      const laneTop = padT + (layoutMode === "stacked" ? idx * laneH : 0) + 6;
      const laneInnerH = (layoutMode === "stacked" ? laneH : plotH) - 14;
      const span = Math.max(1e-6, ch.max_scale - ch.min_scale);
      const yOfV = function (v) { return laneTop + laneInnerH - Math.max(0, Math.min(1, (v - ch.min_scale) / span)) * laneInnerH; };

      if (layoutMode === "stacked") {
        ctx.strokeStyle = gridCol;
        ctx.beginPath(); ctx.moveTo(padL, laneTop + laneInnerH * 0.5); ctx.lineTo(padL + plotW, laneTop + laneInnerH * 0.5); ctx.stroke();
        ctx.strokeStyle = hairCol;
        ctx.beginPath(); ctx.moveTo(padL, laneTop + laneInnerH + 8); ctx.lineTo(padL + plotW, laneTop + laneInnerH + 8); ctx.stroke();

        ctx.fillStyle = col; ctx.font = "bold 11px ui-monospace, Menlo, monospace";
        ctx.fillText(ch.max_scale + " " + ch.unit, 6, laneTop + 11);
        ctx.fillStyle = mutedCol; ctx.font = "10px ui-monospace, Menlo, monospace";
        ctx.fillText(String(ch.min_scale), 6, laneTop + laneInnerH);

        const latestV = samples[samples.length - 1].values[ch.key];
        ctx.fillStyle = col; ctx.font = "bold 11px -apple-system, sans-serif";
        ctx.fillText(ch.name + (latestV !== undefined ? "  ·  " + latestV + " " + ch.unit : ""), padL + 8, laneTop + 12);

        if (ch.warn_low !== null) {
          const yW = yOfV(ch.warn_low);
          ctx.save(); ctx.strokeStyle = badCol; ctx.setLineDash([5, 3]);
          ctx.beginPath(); ctx.moveTo(padL, yW); ctx.lineTo(padL + plotW, yW); ctx.stroke();
          ctx.fillStyle = badCol; ctx.font = "bold 10px ui-monospace, Menlo, monospace";
          ctx.fillText("MIN " + ch.warn_low + " " + ch.unit, padL + plotW - 76, yW - 4);
          ctx.restore();
        }
      }

      ctx.beginPath();
      let firstX = null, lastX = null, lastY = null;
      for (let i = 0; i < samples.length; i++) {
        const v = samples[i].values[ch.key];
        if (v === undefined) continue;
        const x = xOfT(samples[i].t_s), y = yOfV(v);
        if (firstX === null) { ctx.moveTo(x, y); firstX = x; } else ctx.lineTo(x, y);
        lastX = x; lastY = y;
      }
      ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.stroke();
      if (layoutMode === "stacked" && firstX !== null && lastX !== null) {
        ctx.lineTo(lastX, laneTop + laneInnerH); ctx.lineTo(firstX, laneTop + laneInnerH); ctx.closePath();
        ctx.fillStyle = hexToRgba(col, 0.08); ctx.fill();
      }
      if (lastX !== null && lastY !== null) {
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(lastX, lastY, 3.5, 0, Math.PI * 2); ctx.fill();
      }
    });

    activeBookmarks().forEach(function (bm) {
      if (bm.t_s < t0 || bm.t_s > t1) return;
      const bx = xOfT(bm.t_s);
      ctx.save(); ctx.strokeStyle = bm.severity === "FAULT" ? badCol : warnCol; ctx.setLineDash([4, 2]);
      ctx.beginPath(); ctx.moveTo(bx, padT); ctx.lineTo(bx, padT + plotH); ctx.stroke();
      ctx.fillStyle = bm.severity === "FAULT" ? badCol : warnCol; ctx.font = "bold 11px -apple-system, sans-serif";
      ctx.fillText("⚑ " + bm.label, bx + 5, padT + 26);
      ctx.restore();
    });

    const tip = document.getElementById("cursorTooltip");
    if (cSample && (hoverIdx !== null || sourceMode !== "live")) {
      const cx = xOfT(cSample.t_s);
      ctx.strokeStyle = inkCol; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx, padT); ctx.lineTo(cx, padT + plotH); ctx.stroke();
      if (hoverIdx !== null) {
        tip.classList.remove("hidden");
        tip.innerHTML = "<strong>t = " + fmtTime(cSample.t_s) + "</strong><br/>" + activeChs.map(function (c) {
          const v = cSample.values[c.key];
          return '<span style="color:' + chColor(c) + '">■</span> ' + esc(c.name.slice(0, 22)) + ": <strong>" + (v !== undefined ? v : "—") + " " + esc(c.unit) + "</strong>";
        }).join("<br/>");
      } else tip.classList.add("hidden");
    } else tip.classList.add("hidden");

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

    // Full-span RPM silhouette
    ctx.fillStyle = "rgba(29, 78, 216, 0.22)";
    ctx.beginPath(); ctx.moveTo(0, H);
    for (let i = 0; i < all.length; i++) {
      ctx.lineTo(xOf(all[i].t_s), H - Math.min(1, (all[i].values.rpm || 0) / 7000) * (H - 5));
    }
    ctx.lineTo(W, H); ctx.closePath(); ctx.fill();

    // Low-VBAT fault strips
    ctx.fillStyle = "rgba(185, 28, 28, 0.7)";
    for (let i = 0; i < all.length; i++) {
      if ((all[i].values.vbat_v || 13) < 12.4) ctx.fillRect(xOf(all[i].t_s), 0, Math.max(2, W / all.length), 5);
    }

    // Active visible Viewport Window Bracket with visible Left, Center & Right Drag Handles!
    const vis = activeSamples();
    if (vis.length >= 2) {
      const vx0 = xOf(vis[0].t_s), vx1 = xOf(vis[vis.length - 1].t_s);
      const vw = Math.max(18, vx1 - vx0);
      ctx.fillStyle = "rgba(29, 78, 216, 0.14)";
      ctx.fillRect(vx0, 0, vw, H);
      ctx.strokeStyle = "#1D4ED8"; ctx.lineWidth = 2;
      ctx.strokeRect(vx0 + 1, 1, vw - 2, H - 2);

      // Left & right resize grip handles
      const hw = 8;
      ctx.fillStyle = "#1D4ED8";
      ctx.fillRect(vx0, 0, hw, H);
      ctx.fillRect(vx0 + vw - hw, 0, hw, H);
      // Grip lines on handles
      ctx.strokeStyle = "#FFFFFF"; ctx.lineWidth = 1.2;
      [vx0 + 3, vx0 + 5, vx0 + vw - 5, vx0 + vw - 3].forEach(function (gx) {
        ctx.beginPath(); ctx.moveTo(gx, 9); ctx.lineTo(gx, H - 9); ctx.stroke();
      });
      // Center move grip pill
      const midX = vx0 + vw * 0.5;
      if (vw >= 44) {
        ctx.fillStyle = "rgba(29, 78, 216, 0.85)";
        ctx.fillRect(midX - 11, H * 0.5 - 5, 22, 10);
        ctx.strokeStyle = "#FFFFFF";
        [-5, 0, 5].forEach(function (dx) {
          ctx.beginPath(); ctx.moveTo(midX + dx, H * 0.5 - 3); ctx.lineTo(midX + dx, H * 0.5 + 3); ctx.stroke();
        });
      }
    }

    // Bookmark ticks
    activeBookmarks().forEach(function (bm) {
      ctx.fillStyle = bm.severity === "FAULT" ? "#B91C1C" : "#B45309";
      ctx.fillRect(xOf(bm.t_s) - 1, 0, 2, H);
    });

    // Playhead cursor
    const idx = sourceMode === "live" ? all.length - 1 : Math.min(replayIdx, all.length - 1);
    ctx.fillStyle = "#B91C1C"; ctx.fillRect(xOf(all[idx].t_s) - 1.5, 0, 3, H);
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
    svg += '<rect x="16" y="14" width="168" height="44" rx="5" fill="#1D4ED8" />';
    svg += '<text x="100" y="33" text-anchor="middle" fill="#FFF" font-size="11" font-weight="800">OBD-II Connector</text>';
    svg += '<text x="100" y="48" text-anchor="middle" fill="#DBEAFE" font-size="9">' + esc(fmtMux(appState.telemetry.relay_mux)) + "</text>";
    svg += '<line x1="100" y1="58" x2="100" y2="' + (svgH - 44) + '" stroke="#52606D" stroke-width="2" />';

    busLayout.forEach(function (bl) {
      const y = 94 + bl.startRow * 114;
      svg += '<line x1="100" y1="' + y + '" x2="726" y2="' + y + '" stroke="#1D4ED8" stroke-width="1.8" stroke-dasharray="4,3" />';
      svg += '<rect x="112" y="' + (y - 12) + '" width="106" height="24" rx="4" fill="#DBEAFE" stroke="#1D4ED8" />';
      svg += '<text x="165" y="' + (y + 4) + '" text-anchor="middle" fill="#1D4ED8" font-size="10" font-weight="700">' + esc(fmtBus(bl.bus)) + "</text>";

      byBus[bl.bus].forEach(function (ecu, ei) {
        const col = ei % 3, row = Math.floor(ei / 3);
        const x = 228 + col * 168, ny = y + 16 + row * 102;
        const c = !ecu.responsive ? { s: "#52606D", f: "#ECEFEB", l: "OFFLINE" }
          : (ecu.dtcs.length ? { s: "#B91C1C", f: "#FEE2E2", l: ecu.dtcs.length + " FAULT" }
            : (ecu.descriptor.security_gate === "OEM_SFD2_SERMI" ? { s: "#B45309", f: "#FEF3C7", l: "OEM LOCK" } : { s: "#15803D", f: "#DCFCE7", l: "0 DTC · " + ecu.descriptor.ping_ms + "ms" }));
        const sel = ecu.descriptor.address === selectedEcu;
        const lines = wrapTwoLines(ecu.descriptor.name, 24);
        svg += '<g class="ecu-node" data-addr="' + esc(ecu.descriptor.address) + '"><title>' + esc(ecu.descriptor.name) + "</title>";
        if (row === 0) svg += '<line x1="' + (x + 78) + '" y1="' + y + '" x2="' + (x + 78) + '" y2="' + ny + '" stroke="#52606D" stroke-width="1.8" />';
        svg += '<rect x="' + x + '" y="' + ny + '" width="156" height="84" rx="5" fill="' + c.f + '" stroke="' + (sel ? "#1D4ED8" : c.s) + '" stroke-width="' + (sel ? "3" : "1.5") + '" />';
        svg += '<text x="' + (x + 9) + '" y="' + (ny + 18) + '" fill="#11161C" font-size="11" font-weight="800" font-family="monospace">' + esc(ecu.descriptor.address) + " " + esc(ecu.descriptor.short_code) + "</text>";
        svg += '<text x="' + (x + 9) + '" y="' + (ny + 34) + '" fill="#334155" font-size="10">' + esc(lines[0]) + "</text>";
        if (lines[1]) svg += '<text x="' + (x + 9) + '" y="' + (ny + 47) + '" fill="#334155" font-size="10">' + esc(lines[1]) + "</text>";
        svg += '<text x="' + (x + 9) + '" y="' + (ny + 62) + '" fill="#52606D" font-size="9" font-family="monospace">HW ' + esc(ecu.descriptor.hw_part) + "</text>";
        svg += '<text x="' + (x + 9) + '" y="' + (ny + 76) + '" fill="' + c.s + '" font-size="10" font-weight="800" font-family="monospace">' + esc(c.l) + "</text></g>";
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
    html += '<span class="tag ' + (d.security_gate === "OEM_SFD2_SERMI" ? "warn" : "cobalt") + '">' + esc(fmtGate(d.security_gate)) + "</span></div>";

    html += '<div class="meta-grid mono">';
    html += '<div class="meta-cell"><label>Hardware Part #</label><strong>' + esc(d.hw_part) + "</strong></div>";
    html += '<div class="meta-cell"><label>Software Version</label><strong>' + esc(d.sw_version) + "</strong></div>";
    html += '<div class="meta-cell"><label>Calibration ID (CALID)</label><strong>' + esc(d.cal_id) + "</strong></div>";
    html += '<div class="meta-cell"><label>Active Coding Block</label><strong>' + esc(ecu.active_coding_hex) + "</strong></div></div>";
    if (d.provenance) {
      const pv = d.provenance;
      html += '<div style="margin:8px 0 12px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:11px;">' +
        '<span class="tag ' + (pv.confidence === "REQUIRES_BENCH_VERIFY" ? "warn" : "ok") + '">' + esc(pv.confidence) + "</span>" +
        '<span class="tag cobalt">' + esc(pv.license) + "</span>" +
        '<a href="' + esc(pv.source_url) + '" target="_blank" rel="noopener">Source Reference &nearr;</a></div>';
    }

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
      html += '<h3 style="margin-top:16px;">Module Live PIDs</h3><table class="data-tbl"><tbody>' + d.sample_pids.map(function (p) {
        const fTxt = p.formula ? ('<div class="muted mono" style="font-size:10px;">' + esc(p.formula) + "</div>") : "";
        const cTag = p.provenance ? (' <span class="tag ' + (p.provenance.confidence === "REQUIRES_BENCH_VERIFY" ? "warn" : "cobalt") + '" style="font-size:9px;">' + esc(p.provenance.confidence) + "</span>") : "";
        return '<tr><td class="mono">' + esc(p.pid) + "</td><td>" + esc(p.name) + cTag + fTxt + '</td><td class="mono"><strong>' + esc(p.value) + " " + esc(p.unit) + "</strong></td></tr>";
      }).join("") + "</tbody></table>";
    }
    box.innerHTML = html;
    const bClr = document.getElementById("btnClrOne");
    if (bClr) bClr.addEventListener("click", async function () {
      const r = await api("/api/v1/dtcs/clear", { ecu_address: d.address });
      appState = r.state; renderAllStatic(); showToast("Cleared DTCs on " + d.short_code, true);
    });
  }

  function renderWorkflowPreconditionsOnly() {
    if (!appState || !selectedWfId) return;
    const item = appState.workflows.find(function (it) { return it.definition.id === selectedWfId; });
    const ul = document.getElementById("wfPrecondList");
    const btn = document.getElementById("btnExecSelectedWf");
    if (!item || !ul || !btn) return;
    const ev = item.evaluation;
    ul.innerHTML = ev.checks.map(function (c) {
      const mTxt = GATE_LABELS[c.measured] ? fmtGate(c.measured) : c.measured;
      return '<li class="' + (c.passed ? "" : "fail") + '"><div><strong>' + esc(c.label) + "</strong>" + (c.remediation ? '<span class="fix-sub">' + esc(c.remediation) + "</span>" : "") + '</div><span class="mono">' + esc(mTxt) + "</span></li>";
    }).join("");
    btn.className = "btn " + (ev.allowed ? "btn-primary" : "btn-danger");
    btn.innerHTML = ev.allowed ? "Backup &amp; Execute" : ("Blocked — " + esc(fmtDeny(ev.deny_code)));
    // Also refresh badges on left workflow list items without rebuilding focus
    appState.workflows.forEach(function (it) {
      const badge = document.querySelector('.wf-item[data-wf="' + it.definition.id + '"] .tag');
      if (badge) {
        badge.className = "tag " + (it.evaluation.allowed ? "ok" : "warn");
        badge.textContent = it.evaluation.allowed ? "READY" : fmtDeny(it.evaluation.deny_code);
      }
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

    const q = wfSearchQuery.trim().toLowerCase();
    const filtered = allWfs.filter(function (it) {
      const w = it.definition;
      if (selectedWfCategory !== "ALL" && w.category !== selectedWfCategory) return false;
      if (q && (w.title + " " + w.summary + " " + w.category + " " + w.ecu_address).toLowerCase().indexOf(q) === -1) return false;
      return true;
    });

    document.getElementById("wfMatchCount").textContent = filtered.length + " / " + allWfs.length;
    document.getElementById("btnWfReset").classList.toggle("hidden", selectedWfCategory === "ALL" && !q);

    if (!selectedWfId || !filtered.some(function (it) { return it.definition.id === selectedWfId; })) {
      selectedWfId = filtered.length ? filtered[0].definition.id : null;
    }

    const listHost = document.getElementById("wfList");
    if (!filtered.length) {
      listHost.innerHTML = '<div class="muted" style="padding:14px 6px;text-align:center;">No matching procedures.</div>';
    } else {
      listHost.innerHTML = filtered.map(function (it) {
        const w = it.definition, ev = it.evaluation;
        return '<button class="wf-item ' + (w.id === selectedWfId ? "active" : "") + '" data-wf="' + esc(w.id) + '">' +
          '<div class="wf-item-top"><span>' + esc(w.title) + '</span><span class="tag ' + (ev.allowed ? "ok" : "warn") + '">' + (ev.allowed ? "READY" : esc(fmtDeny(ev.deny_code))) + "</span></div>" +
          '<div class="wf-item-sub">' + esc(w.category) + " · ECU " + esc(w.ecu_address) + " · " + esc(fmtGate(w.security_gate)) + "</div></button>";
      }).join("");
    }
    listHost.querySelectorAll("[data-wf]").forEach(function (b) {
      b.addEventListener("click", function () { selectedWfId = b.getAttribute("data-wf"); lastExecReceipt = null; renderWorkflows(); });
    });

    const detailHost = document.getElementById("wfDetailHost");
    const item = filtered.find(function (it) { return it.definition.id === selectedWfId; });
    if (!item) { detailHost.innerHTML = '<div class="muted">Select a procedure.</div>'; return; }
    const w = item.definition, ev = item.evaluation;

    let h = '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;"><div><h2>' + esc(w.title) + '</h2><p class="muted">' + esc(w.summary) + "</p></div>";
    h += '<span class="tag ' + (w.security_gate === "OEM_SFD2_SERMI" ? "warn" : "cobalt") + '">' + esc(fmtGate(w.security_gate)) + "</span></div>";
    h += '<div class="meta-grid mono"><div class="meta-cell"><label>Target Module</label><strong>' + esc(w.ecu_address) + '</strong></div><div class="meta-cell"><label>UDS Service &amp; Block</label><strong>0x' + w.uds_service.toString(16).toUpperCase() + " · " + esc(w.coding_block_id) + "</strong></div></div>";
    if (w.provenance) {
      h += '<div style="margin:6px 0 12px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:11px;">' +
        '<span class="tag ' + (w.provenance.confidence === "REQUIRES_BENCH_VERIFY" ? "warn" : "ok") + '">' + esc(w.provenance.confidence) + "</span>" +
        '<span class="tag cobalt">' + esc(w.provenance.license) + "</span>" +
        '<a href="' + esc(w.provenance.source_url) + '" target="_blank" rel="noopener">Source &nearr;</a></div>';
    }

    if (w.params && w.params.length) {
      h += "<h3>Calibration / Replacement Parameters</h3><div class='param-grid'>";
      w.params.forEach(function (p) {
        h += '<label class="param-field">' + esc(p.label) + '<input class="ctrl-input mono wf-param-in" data-pkey="' + esc(p.key) + '" type="' + esc(p.input_type) + '" value="' + esc(p.default_value) + '" placeholder="' + esc(p.placeholder) + '" /></label>';
      });
      h += "</div>";
    }
    if (w.steps && w.steps.length) {
      h += '<h3>Steps</h3><ol style="margin:0 0 14px 18px;padding:0;line-height:1.7;">' + w.steps.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ol>";
    }

    h += '<h3>Preconditions (Live)</h3><ul id="wfPrecondList" class="chk-list"></ul>';

    const pt = appState.passthrough || { enabled: false, active_challenges: {}, unlocked_ecus: {} };
    if (w.security_gate === "OEM_SFD2_SERMI" && !pt.unlocked_ecus[w.ecu_address]) {
      const ch = pt.active_challenges[w.ecu_address] || "";
      h += '<div class="pt-box"><strong>Authorized OEM / EU SERMI Access Required</strong><div class="pt-split">';
      h += '<div class="pt-col"><h3>Option 1 · Official OEM Software (Pass-Through)</h3><p class="muted">Connect SafeBridge VCI directly to ' + esc(pt.portal_name) + ' via J2534 / DoIP while keeping the 12.4 V battery guard active.</p>';
      h += '<div class="btn-row"><button id="btnWfPtToggle" class="btn ' + (pt.enabled ? "btn-danger" : "btn-primary") + '">' + (pt.enabled ? "Exit Pass-Through Mode" : "Enable Pass-Through Mode") + "</button>";
      h += '<a class="btn" href="' + esc(pt.portal_url) + '" target="_blank" rel="noopener">' + esc(pt.portal_name) + " &nearr;</a></div></div>";
      h += '<div class="pt-col"><h3>Option 2 · Signed Challenge / Unlock Token</h3><div class="btn-row"><button id="btnReadChallenge" class="btn">1. Read ECU Challenge</button></div>';
      if (ch) h += '<div class="code-box mono" style="font-size:11px;word-break:break-all;">Challenge: ' + esc(ch) + "</div>";
      h += '<div style="display:flex;gap:8px;"><input id="inpUnlockToken" class="ctrl-input mono" placeholder="Paste signed OEM unlock token..." /><button id="btnSubmitToken" class="btn btn-primary">Unlock</button></div></div></div></div>';
    }

    h += '<div class="btn-row"><button id="btnExecSelectedWf" class="btn ' + (ev.allowed ? "btn-primary" : "btn-danger") + '" style="height:42px;padding:0 22px;"></button></div>';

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

    detailHost.innerHTML = h;
    renderWorkflowPreconditionsOnly();

    document.getElementById("btnExecSelectedWf").addEventListener("click", async function () {
      const params = {};
      detailHost.querySelectorAll(".wf-param-in").forEach(function (inp) { params[inp.getAttribute("data-pkey")] = inp.value; });
      const r = await api("/api/v1/workflow/execute", {
        workflow_id: w.id, previous_odometer_km: 168450,
        target_odometer_km: params.target_odometer_km ? Number(params.target_odometer_km) : 168450, params: params
      });
      appState = r.state; lastExecReceipt = { wfId: w.id, result: r.result };
      renderAllStatic(); showToast(r.result.message, r.result.ok);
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
    if (!info.vin_match) h += '<label class="switch-lbl" style="margin-bottom:10px;color:var(--warn);"><input type="checkbox" id="chkAllowVinMismatch" /> Confirm cross-VIN restore</label>';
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

    // Vehicle Packs, Make/VIN Coverage Finder & Verified Sources table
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
        covEl.innerHTML = '<strong>' + appState.manufacturers.length + " Platform Packs Covering " + allMakes.length + ' Named Makes + Universal OBD-II Fallback:</strong> ' +
          '<span class="muted">Includes shared-architecture coverage for Jaguar (JLR), Infiniti (Renault–Nissan), Lexus (Toyota), MINI (BMW), Polestar (Volvo), Acura (Honda), Genesis (HMG), Lincoln (Ford), Skoda/SEAT/Cupra (VAG), and universal 1996–2030+ OBD-II / OBDonUDS / ZEVonUDS fallback for every other vehicle.</span>';
      } else if (rows.length) {
        const names = rows.slice(0, 3).map(function (r) { return esc(r.metadata.name) + " (" + r.ecu_count + " ECUs · " + r.workflow_count + " procedures)"; }).join("; ");
        covEl.innerHTML = '<span class="tag ok">COVERED</span> <strong>' + esc(packSearchQuery.trim()) + "</strong> matched " + rows.length + " platform pack(s): " + names;
      } else {
        const fb = appState.manufacturers.find(function (m) { return m.metadata.id === "generic_obd2"; });
        covEl.innerHTML = '<span class="tag cobalt">UNIVERSAL OBD-II FALLBACK</span> No dedicated pack for <strong>' + esc(packSearchQuery.trim()) +
          "</strong> — SafeBridge still connects automatically via <strong>Universal OBD-II / OBDonUDS / ZEVonUDS</strong> (" +
          (fb ? fb.ecu_count + " standard ECUs · " + fb.workflow_count + " baseline service procedures" : "Mode 01–0A + ZEVonUDS") + ").";
      }
    }
    const displayRows = rows.length ? rows : appState.manufacturers.filter(function (m) { return m.metadata.id === "generic_obd2"; });
    tbody.innerHTML = displayRows.map(function (m) {
      const md = m.metadata, isAct = md.id === appState.scan.manufacturer_id;
      const yrs = md.model_years ? (md.model_years[0] + "–" + md.model_years[1]) : "1996–2030";
      const makesHtml = (md.supported_makes && md.supported_makes.length)
        ? md.supported_makes.map(function (mk) { return '<span class="tag cobalt" style="margin:1px 2px 1px 0;">' + esc(mk) + "</span>"; }).join(" ")
        : '<span class="tag">All 1996–2030+</span>';
      const srcs = (md.sources || []).map(function (s) {
        return '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' + esc(s.name) + "</a>";
      }).join(" &middot; ");
      return '<tr><td><strong>' + esc(md.name) + '</strong> ' + (isAct ? '<span class="tag ok">ACTIVE</span>' : "") +
        '<div class="muted" style="font-size:11px;">' + esc(md.generation || md.platform_code || "") + "</div>" +
        "</td><td>" + makesHtml +
        '</td><td class="mono">' + esc(yrs) +
        '</td><td class="mono">' + esc(md.wmi_prefixes.join(", ") || "ALL") +
        '</td><td class="mono">' + m.ecu_count + '</td><td class="mono">' + m.workflow_count +
        '</td><td>' + esc(fmtMux(md.default_mux_mode)) + '</td><td class="src-cell">' + srcs +
        '</td><td><button class="btn sel-pack-btn" style="height:28px;padding:0 10px;" data-pid="' + esc(md.id) + '"' + (isAct ? " disabled" : "") + ">" + (isAct ? "Active" : "Load") + "</button></td></tr>";
    }).join("");
    tbody.querySelectorAll(".sel-pack-btn").forEach(function (b) {
      b.addEventListener("click", async function () {
        const pid = b.getAttribute("data-pid");
        const r = await api("/api/v1/vehicle/select", { plugin_id: pid, explicit_platform: true });
        appState = r.state; channels = r.state.channels; liveBuffer = []; lastSeq = 0;
        selectedWfId = null; lastExecReceipt = null; renderAllStatic();
        showToast("Loaded platform pack '" + pid + "'.", true);
      });
    });
  }

  function renderAllStatic() {
    renderHeader();
    renderSessionDropdown();
    renderChannelSidebar();
    renderTopology();
    renderWorkflows();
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
      if (appState) { appState.telemetry = data.telemetry; appState.recording = data.recording; }
      renderHeader();
      if (sourceMode === "live") { renderChannelSidebar(); drawCharts(); }

      // Refresh Part Replacement preconditions live every ~600 ms without wiping inputs!
      pollTickCount++;
      if (pollTickCount % 3 === 0) {
        const fresh = await api("/api/v1/state");
        const vehChanged = fresh.scan.vin !== appState.scan.vin || fresh.scan.manufacturer_id !== appState.scan.manufacturer_id;
        appState = fresh;
        if (vehChanged) {
          channels = fresh.channels; liveBuffer = []; lastSeq = 0; customZoomRange = null;
          selectedWfId = null; lastExecReceipt = null; renderAllStatic();
        } else {
          renderSessionDropdown();
          renderWorkflowPreconditionsOnly();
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
    const wrap = document.getElementById("fwProgressWrap");
    const fill = document.getElementById("fwProgFill");
    const stage = document.getElementById("fwProgStage");
    const pct = document.getElementById("fwProgPct");
    const list = document.getElementById("fwProgSteps");
    const btn = document.getElementById("btnOtaRun");
    const fname = selectedFwFile ? selectedFwFile.name : "safebridge-bundle-v1.1.0.sbfw";
    const fsize = selectedFwFile ? selectedFwFile.size : 524288;

    const steps = [
      { p: 20, label: "1. Verifying bundle signature (" + fname + ")" },
      { p: 50, label: "2. Flashing Wi-Fi Host (ESP32-C6) & unpacking bundled core" },
      { p: 82, label: "3. Flashing Diagnostic Core (STM32H735 via AN2606 ROM)" },
      { p: 100, label: "4. Readback verified & rebooted (ECU backups intact)" }
    ];
    btn.disabled = true;
    wrap.classList.remove("hidden");

    for (let i = 0; i < steps.length; i++) {
      stage.textContent = steps[i].label;
      pct.textContent = steps[i].p + "%";
      fill.style.width = steps[i].p + "%";
      list.innerHTML = steps.map(function (s, idx) {
        const cls = idx < i ? "done" : (idx === i ? "active" : "");
        const mark = idx < i ? "✓ " : (idx === i ? "▶ " : "○ ");
        return '<li class="' + cls + '">' + mark + esc(s.label) + "</li>";
      }).join("");
      await new Promise(function (res) { setTimeout(res, 380); });
    }
    const r = await api("/api/v1/ota/simulate", { filename: fname, size_bytes: fsize });
    appState = r.state;
    list.innerHTML = steps.map(function (s) { return '<li class="done">✓ ' + esc(s.label) + "</li>"; }).join("");
    stage.textContent = "Update Complete";
    btn.disabled = false;
    renderSettingsAndPacks();
    showToast("Installed firmware bundle '" + fname + "' (Wi-Fi Host + Diagnostic Core updated).", true);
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

    document.getElementById("btnTheme").addEventListener("click", function () {
      const root = document.documentElement;
      const next = root.getAttribute("data-theme") === "daylight" ? "night" : "daylight";
      root.setAttribute("data-theme", next);
      document.getElementById("btnTheme").textContent = next === "daylight" ? "Night Bay" : "Daylight";
      drawCharts();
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
    document.getElementById("btnWfReset").addEventListener("click", function () {
      wfSearchQuery = ""; selectedWfCategory = "ALL"; document.getElementById("wfSearchInput").value = ""; renderWorkflows();
    });

    // Pack Search
    document.getElementById("packSearchInput").addEventListener("input", function (e) { packSearchQuery = e.target.value; renderSettingsAndPacks(); });

    // Layout & Zoom controls
    document.querySelectorAll("[data-layout]").forEach(function (b) {
      b.addEventListener("click", function () {
        document.querySelectorAll("[data-layout]").forEach(function (x) { x.classList.remove("active"); });
        b.classList.add("active"); layoutMode = b.dataset.layout; drawCharts();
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
      return Math.round(Math.max(0, Math.min(1, (evt.clientX - rect.left - 74) / Math.max(1, rect.width - 94))) * (samples.length - 1));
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

    window.addEventListener("keydown", function (e) {
      if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT")) return;
      if (e.code === "Space") { e.preventDefault(); togglePlayPause(); }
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
