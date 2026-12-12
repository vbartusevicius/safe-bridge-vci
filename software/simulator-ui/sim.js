(function () {
  "use strict";

  const SCENES = [
    { id: "IDLE_BAY", title: "Workshop Bay Idle", desc: "0 km/h · 780 RPM · 12.76 V · Safe for coding & part replacement" },
    { id: "CITY_SPIN", title: "City Traffic Spin", desc: "0–60 km/h · Gears 1→4 stop-and-go accelerations & stops" },
    { id: "SPIRITED_PULL", title: "Spirited WOT Pull", desc: "2nd→4th full throttle · 6,400 RPM · 1.4 bar boost · 150 km/h" },
    { id: "DPF_REGEN_HEAT", title: "Highway DPF Regen", desc: "95 km/h steady cruise · 645 °C EGT · Active soot burn-off" },
    { id: "ALTERNATOR_SAG_FAULT", title: "Alternator Regulator Fault", desc: "VBAT drops <11.7 V + 480 mV ripple · Triggers WriteGuard lock" }
  ];

  let st = null;
  let liveVals = {};

  async function api(url, body) {
    const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    const res = await fetch(url, opts);
    return res.json();
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function arcGaugeSvg(label, value, unit, minV, maxV, color, warnLow) {
    const frac = Math.max(0, Math.min(1, (value - minV) / Math.max(1e-6, maxV - minV)));
    const startDeg = 140, sweepDeg = 260;
    const endDeg = startDeg + sweepDeg * frac;
    function pt(deg, r) {
      const rad = (deg * Math.PI) / 180;
      return [60 + r * Math.cos(rad), 58 + r * Math.sin(rad)];
    }
    function arcPath(a0, a1, r) {
      const p0 = pt(a0, r), p1 = pt(a1, r);
      const large = Math.abs(a1 - a0) > 180 ? 1 : 0;
      return "M " + p0[0].toFixed(1) + " " + p0[1].toFixed(1) + " A " + r + " " + r + " 0 " + large + " 1 " + p1[0].toFixed(1) + " " + p1[1].toFixed(1);
    }
    const isAlarm = warnLow !== null && value < warnLow;
    const activeCol = isAlarm ? "#F43F5E" : color;
    const valStr = Math.abs(value) >= 100 ? value.toFixed(0) : (Math.abs(value) >= 10 ? value.toFixed(1) : value.toFixed(2));
    let svg = '<div class="gauge-card"><svg viewBox="0 0 120 98" xmlns="http://www.w3.org/2000/svg">';
    svg += '<path d="' + arcPath(startDeg, startDeg + sweepDeg, 44) + '" fill="none" stroke="#1E242E" stroke-width="7.5" stroke-linecap="round" />';
    if (warnLow !== null) {
      const wFrac = Math.max(0, Math.min(1, (warnLow - minV) / (maxV - minV)));
      svg += '<path d="' + arcPath(startDeg, startDeg + sweepDeg * wFrac, 44) + '" fill="none" stroke="rgba(244,63,94,0.34)" stroke-width="7.5" stroke-linecap="round" />';
    }
    if (frac > 0.005) {
      svg += '<path d="' + arcPath(startDeg, endDeg, 44) + '" fill="none" stroke="' + activeCol + '" stroke-width="7.5" stroke-linecap="round" />';
    }
    svg += '<text x="60" y="57" text-anchor="middle" fill="#F2F4F7" font-size="15.5" font-weight="600" font-family="JetBrains Mono, ui-monospace, monospace">' + valStr + "</text>";
    svg += '<text x="60" y="72" text-anchor="middle" fill="#687385" font-size="9" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(unit) + "</text>";
    svg += '<text x="60" y="92" text-anchor="middle" fill="#9AA4B2" font-size="8.5" font-weight="600" font-family="JetBrains Mono, ui-monospace, monospace">' + esc(label) + "</text></svg></div>";
    return svg;
  }

  function renderCluster() {
    if (!st) return;
    const t = st.telemetry;
    const rpm = liveVals.rpm !== undefined ? liveVals.rpm : 780;
    const spd = liveVals.speed_kmh !== undefined ? liveVals.speed_kmh : t.speed_kmh;
    const vbat = liveVals.vbat_v !== undefined ? liveVals.vbat_v : (t.vbat_mv / 1000);
    const boost = liveVals.boost_bar !== undefined ? liveVals.boost_bar : 0.35;
    const egt = liveVals.egt_c !== undefined ? liveVals.egt_c : 240;
    const coolant = liveVals.coolant_c !== undefined ? liveVals.coolant_c : 86;
    const thr = liveVals.throttle_pct !== undefined ? liveVals.throttle_pct : 4;
    const gear = spd < 2 ? "P" : (spd < 30 ? "1" : (spd < 60 ? "2" : (spd < 95 ? "3" : (spd < 130 ? "4" : "5"))));

    document.getElementById("gaugeHost").innerHTML =
      arcGaugeSvg("ENGINE RPM", rpm, "rpm", 0, 7000, "#4F8BFF", null) +
      arcGaugeSvg("SPEED", spd, "km/h", 0, 180, "#2DD4A0", null) +
      arcGaugeSvg("BATTERY VBAT", vbat, "V", 10.0, 15.5, "#2DD4A0", 12.4) +
      arcGaugeSvg("BOOST / MAP", boost, "bar", 0.2, 2.5, "#F05A1A", null);

    document.getElementById("clusterMeta").innerHTML =
      '<div class="cm-cell"><label>Gear</label><strong>' + gear + "</strong></div>" +
      '<div class="cm-cell"><label>Throttle</label><strong>' + thr.toFixed(1) + "%</strong></div>" +
      '<div class="cm-cell"><label>Coolant</label><strong>' + coolant.toFixed(1) + " °C</strong></div>" +
      '<div class="cm-cell"><label>Exhaust / DPF</label><strong>' + egt.toFixed(0) + " °C</strong></div>";

    const milOn = st.scan.ecus.some(function (e) { return e.dtcs.some(function (d) { return d.mil_on; }); });
    document.getElementById("ttMil").className = "tt" + (milOn ? " on" : "");
    document.getElementById("ttBatt").className = "tt" + (t.vbat_mv < 12400 ? " bad" : "");
    document.getElementById("ttHood").className = "tt" + (t.hood_open ? " on" : "");
    document.getElementById("ttIgn").className = "tt" + (t.ignition_on ? " ok" : "");
    document.getElementById("ttPt").className = "tt" + (st.passthrough && st.passthrough.enabled ? " on" : "");

    document.getElementById("simLivePill").textContent =
      st.scenario + " · " + vbat.toFixed(2) + " V · " + Math.round(rpm) + " RPM · " + spd.toFixed(0) + " km/h";
  }

  function renderFull() {
    if (!st) return;
    renderCluster();
    const t = st.telemetry;

    const sel = document.getElementById("simVehicleSel");
    if (sel.options.length !== st.manufacturers.length) {
      const byBrand = {};
      st.manufacturers.forEach(function (m) {
        const b = m.metadata.brand_name || m.metadata.name;
        if (!byBrand[b]) byBrand[b] = [];
        byBrand[b].push(m);
      });
      sel.innerHTML = Object.keys(byBrand).sort().map(function (b) {
        return '<optgroup label="' + esc(b) + '">' + byBrand[b].map(function (m) {
          const md = m.metadata;
          const yrs = md.model_years ? (" " + md.model_years[0] + "–" + md.model_years[1]) : "";
          return '<option value="' + esc(md.id) + '">' + esc(md.platform_code || md.id) + yrs + " · " + esc(md.sample_model) + "</option>";
        }).join("") + "</optgroup>";
      }).join("");
    }
    sel.value = st.scan.manufacturer_id;

    const sg = document.getElementById("scenarioGrid");
    sg.innerHTML = SCENES.map(function (sc) {
      return '<button class="scene-card ' + (st.scenario === sc.id ? "active" : "") + '" data-sc="' + sc.id + '">' +
        "<strong>" + esc(sc.title) + "</strong><span>" + esc(sc.desc) + "</span></button>";
    }).join("");
    sg.querySelectorAll("[data-sc]").forEach(function (b) {
      b.addEventListener("click", async function () {
        const r = await api("/api/v1/drive/scenario", { scenario: b.getAttribute("data-sc") });
        st = r.state; renderFull();
      });
    });

    const bIgn = document.getElementById("btnToggleIgn"), bHood = document.getElementById("btnToggleHood");
    bIgn.className = "switch-tile" + (t.ignition_on ? " on" : "");
    document.getElementById("lblIgnTile").textContent = t.ignition_on ? "ON (KOEO)" : "OFF (SLEEP)";
    bHood.className = "switch-tile" + (t.hood_open ? " on" : "");
    document.getElementById("lblHoodTile").textContent = t.hood_open ? "OPEN" : "CLOSED";

    document.getElementById("sVbat").value = String(t.vbat_mv);
    document.getElementById("sVbatLbl").textContent = (t.vbat_mv / 1000).toFixed(2) + " V";
    document.getElementById("sSpeed").value = String(t.speed_kmh);
    document.getElementById("sSpeedLbl").textContent = t.speed_kmh + " km/h";
    document.getElementById("sRip").value = String(t.ripple_mv_pp);
    document.getElementById("sRipLbl").textContent = t.ripple_mv_pp + " mVpp";
    document.getElementById("sTemp").value = String(t.board_temp_c);
    document.getElementById("sTempLbl").textContent = t.board_temp_c + " °C";

    const tbl = document.getElementById("simEcuTable");
    tbl.innerHTML = st.scan.ecus.map(function (e) {
      const d = e.descriptor;
      return '<div class="ecu-line"><div><strong class="mono">' + esc(d.address) + " " + esc(d.short_code) + "</strong> · " +
        '<span class="mono" style="color:var(--muted)">' + e.dtcs.length + ' DTC</span></div><div class="ecu-line-acts">' +
        '<button class="mini-hil ' + (e.responsive ? "ok" : "bad") + ' tog-ecu" data-addr="' + esc(d.address) + '" data-on="' + (!e.responsive) + '">' + (e.responsive ? "Online" : "Bus Fault") + "</button>" +
        '<button class="mini-hil inj-dtc" data-addr="' + esc(d.address) + '">+ DTC</button>' +
        '<button class="mini-hil clr-dtc" data-addr="' + esc(d.address) + '">Clear</button></div></div>';
    }).join("");
    tbl.querySelectorAll(".tog-ecu").forEach(function (b) {
      b.addEventListener("click", async function () {
        const r = await api("/api/v1/emulator/ecu_online", { ecu_address: b.getAttribute("data-addr"), online: b.getAttribute("data-on") === "true" });
        st = r.state; renderFull();
      });
    });
    tbl.querySelectorAll(".inj-dtc").forEach(function (b) {
      b.addEventListener("click", async function () {
        const parts = document.getElementById("quickDtcPreset").value.split("|");
        const r = await api("/api/v1/emulator/inject_dtc", { ecu_address: b.getAttribute("data-addr"), code: parts[0], description: parts[1] });
        st = r.state; renderFull();
      });
    });
    tbl.querySelectorAll(".clr-dtc").forEach(function (b) {
      b.addEventListener("click", async function () {
        const r = await api("/api/v1/dtcs/clear", { ecu_address: b.getAttribute("data-addr") });
        st = r.state; renderFull();
      });
    });

    const chBox = document.getElementById("simChallengeBox");
    const chs = (st.passthrough && st.passthrough.active_challenges) || {};
    const addrs = Object.keys(chs);
    if (!addrs.length) {
      chBox.textContent = "No pending ECU challenge. Click '1. Read ECU Challenge' on a locked module in the User UI.";
    } else {
      chBox.innerHTML = addrs.map(function (a) {
        return '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">' +
          '<span>ECU <strong>' + esc(a) + "</strong> · " + esc(chs[a].slice(0, 14)) + '...</span>' +
          '<button class="mini-hil ok sign-tok" data-addr="' + esc(a) + '">Sign Test Token</button></div>';
      }).join("") + '<div id="signedTokOut" style="color:var(--green);margin-top:6px;word-break:break-all;"></div>';
      chBox.querySelectorAll(".sign-tok").forEach(function (b) {
        b.addEventListener("click", async function () {
          const r = await api("/api/v1/simulator/sign_token", { ecu_address: b.getAttribute("data-addr") });
          document.getElementById("signedTokOut").textContent = "Signed Token: " + r.token;
        });
      });
    }

    document.getElementById("logCountLbl").textContent = st.bus_log.length + " events";
    document.getElementById("simBusLog").textContent = st.bus_log.slice().reverse().join("\n");

    renderHvBench();
  }

  function renderHvBench() {
    if (!st) return;
    const hv = st.hv_battery || { supported: false, report: null, faults: {} };
    const f = hv.faults || {};
    const strip = document.getElementById("simHvStatusStrip");
    if (strip) {
      if (!hv.supported || !hv.report) {
        strip.innerHTML = '<div class="hv-st-cell warn"><label>Active Vehicle</label><strong>ICE Only (No HV BMS)</strong></div>' +
          '<div class="hv-st-cell"><label>Action</label><strong>Pick an EV/PHEV button above</strong></div>';
      } else {
        const r = hv.report;
        const vCls = r.health_verdict === "HEALTHY" ? "ok" : (r.health_verdict === "MONITOR_IMBALANCE" ? "warn" : "bad");
        const dCls = r.load_delta_mv >= 120 || r.rest_delta_mv >= 100 ? "bad" : (r.load_delta_mv >= 75 || r.rest_delta_mv >= 50 ? "warn" : "ok");
        const iCls = r.isolation_kohm < 100 ? "bad" : (r.isolation_kohm < 500 ? "warn" : "ok");
        strip.innerHTML =
          '<div class="hv-st-cell ' + vCls + '"><label>Verdict / SOH</label><strong>' + esc(r.health_verdict) + " · " + r.soh_pct.toFixed(1) + "%</strong></div>" +
          '<div class="hv-st-cell ' + dCls + '"><label>Cell Delta (Rest / Load)</label><strong>' + r.rest_delta_mv + " / " + r.load_delta_mv + " mV (#" + r.worst_cell_index + ")</strong></div>" +
          '<div class="hv-st-cell ' + iCls + '"><label>HV Isolation</label><strong>' + r.isolation_kohm.toFixed(0) + " kΩ</strong></div>" +
          '<div class="hv-st-cell ' + (r.crash_status.crash_flag_set || !r.crash_status.pyrofuse_intact ? "bad" : "ok") + '"><label>Pyro / Crash / Unlock</label><strong>' + (r.crash_status.pyrofuse_intact ? "OK" : "FIRED") + " · " + esc(r.crash_status.unlock_path) + "</strong></div>" +
          '<div class="hv-st-cell"><label>Pack / BMS</label><strong>' + r.cell_count + "S · " + esc(r.bms_address) + (r.bench_mode ? " (BENCH)" : "") + "</strong></div>";
      }
    }

    document.querySelectorAll(".hv-veh-btn").forEach(function (b) {
      b.className = "mini-hil hv-veh-btn" + (b.getAttribute("data-pid") === st.scan.manufacturer_id ? " ok" : "");
    });

    const sag = Number(f.weak_cell_sag_mv || 0);
    const cellIdx = Number(f.weak_cell_index || document.getElementById("sHvCellIdx").value || 42);
    const iso = Number(f.isolation_kohm !== undefined ? f.isolation_kohm : 2850);
    document.getElementById("sHvSag").value = String(sag);
    document.getElementById("sHvCellIdx").value = String(cellIdx);
    document.getElementById("sHvSagLbl").textContent = sag > 0 ? ("Cell #" + cellIdx + " · " + sag + " mV sag") : "None (0 mV)";
    document.getElementById("sHvIso").value = String(Math.round(iso));
    document.getElementById("sHvIsoLbl").textContent = Math.round(iso) + " kΩ";

    const bHvil = document.getElementById("btnHvHvil"), bPyro = document.getElementById("btnHvPyro");
    const bCrash = document.getElementById("btnHvCrash"), bBench = document.getElementById("btnHvBench");
    bHvil.className = "switch-tile " + (f.hvil_closed !== false ? "on" : "bad");
    document.getElementById("lblHvHvil").textContent = f.hvil_closed !== false ? "CLOSED" : "OPEN (FAULT)";
    bPyro.className = "switch-tile " + (f.pyrofuse_intact !== false ? "on" : "bad");
    document.getElementById("lblHvPyro").textContent = f.pyrofuse_intact !== false ? "INTACT" : "FIRED (OPEN)";
    bCrash.className = "switch-tile " + (f.crash_lock ? "bad" : "");
    document.getElementById("lblHvCrash").textContent = f.crash_lock ? "LATCHED" : "CLEAR";
    bBench.className = "switch-tile " + (f.bench_mode ? "on" : "");
    document.getElementById("lblHvBench").textContent = f.bench_mode ? "BENCH (120 Ω)" : "IN-VEHICLE";
  }

  function setHvNote(msg) {
    const el = document.getElementById("simHvTestNote");
    if (el) el.textContent = msg;
  }

  document.getElementById("simVehicleSel").addEventListener("change", async function (e) {
    const r = await api("/api/v1/vehicle/select", { plugin_id: e.target.value }); st = r.state; renderFull();
  });
  document.getElementById("btnSimVin").addEventListener("click", async function () {
    const vin = document.getElementById("simCustomVin").value.trim();
    if (vin.length < 3) return;
    const r = await api("/api/v1/vehicle/select", { vin: vin }); st = r.state; renderFull();
  });
  document.getElementById("btnToggleIgn").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { ignition_on: !(st && st.telemetry.ignition_on) }); st = r.state; renderFull();
  });
  document.getElementById("btnToggleHood").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { hood_open: !(st && st.telemetry.hood_open) }); st = r.state; renderFull();
  });

  async function pushSliders() {
    const r = await api("/api/v1/emulator/faults", {
      vbat_mv: Number(document.getElementById("sVbat").value),
      speed_kmh: Number(document.getElementById("sSpeed").value),
      ripple_mv_pp: Number(document.getElementById("sRip").value),
      board_temp_c: Number(document.getElementById("sTemp").value)
    });
    st = r.state; renderFull();
  }
  ["sVbat", "sSpeed", "sRip", "sTemp"].forEach(function (id) { document.getElementById(id).addEventListener("change", pushSliders); });

  document.getElementById("btnPresetHealthy").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { reset_overrides: true, vbat_mv: 12780, speed_kmh: 0, ripple_mv_pp: 45, board_temp_c: 34, ignition_on: true, hood_open: true });
    st = r.state; renderFull();
  });
  document.getElementById("btnPresetLowV").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { vbat_mv: 11600, speed_kmh: 0, ripple_mv_pp: 190 }); st = r.state; renderFull();
  });
  document.getElementById("btnPresetCrank").addEventListener("click", async function () {
    await api("/api/v1/emulator/faults", { vbat_mv: 9600, speed_kmh: 0, ripple_mv_pp: 420 });
    setTimeout(async function () {
      const r = await api("/api/v1/emulator/faults", { vbat_mv: 14100, speed_kmh: 0, ripple_mv_pp: 65 });
      st = r.state; renderFull();
    }, 1400);
  });
  document.getElementById("btnPresetRipple").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { vbat_mv: 13100, speed_kmh: 0, ripple_mv_pp: 580 }); st = r.state; renderFull();
  });
  document.getElementById("btnPresetMoving").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { vbat_mv: 14150, speed_kmh: 65 }); st = r.state; renderFull();
  });
  document.getElementById("btnPresetThrottleSnap").addEventListener("click", async function () {
    await api("/api/v1/emulator/faults", { speed_kmh: 0, rpm: 4000, vbat_mv: 14100 });
    setTimeout(async function () {
      const r = await api("/api/v1/emulator/faults", { speed_kmh: 0, rpm: null });
      st = r.state; renderFull();
    }, 1800);
  });
  document.getElementById("btnPresetCold").addEventListener("click", async function () {
    const r = await api("/api/v1/emulator/faults", { speed_kmh: 0, coolant_c: 45 }); st = r.state; renderFull();
  });
  document.querySelectorAll(".hv-veh-btn").forEach(function (b) {
    b.addEventListener("click", async function () {
      const pid = b.getAttribute("data-pid");
      const r = await api("/api/v1/vehicle/select", { plugin_id: pid, explicit_platform: true });
      st = r.state; renderFull();
      setHvNote("Loaded " + st.scan.model_name + " (" + st.scan.vin + ") — open User UI → HV Battery tab to inspect.");
    });
  });

  async function ensureEvSelected(preferredPid) {
    if (!st || !st.hv_battery || !st.hv_battery.supported || (preferredPid && st.scan.manufacturer_id !== preferredPid)) {
      const r = await api("/api/v1/vehicle/select", { plugin_id: preferredPid || "mitsubishi_can_uds", explicit_platform: true });
      st = r.state;
    }
  }

  document.getElementById("sHvSag").addEventListener("change", async function () {
    await ensureEvSelected();
    const sag = Number(document.getElementById("sHvSag").value);
    const idx = Number(document.getElementById("sHvCellIdx").value || 42);
    const r = await api("/api/v1/simulator/hv_faults", sag > 0 ? { weak_cell_index: idx, weak_cell_sag_mv: sag } : { clear_weak_cell: true });
    st = r.state; renderFull();
  });
  document.getElementById("sHvCellIdx").addEventListener("change", async function () {
    const sag = Number(document.getElementById("sHvSag").value);
    if (sag <= 0) return;
    await ensureEvSelected();
    const r = await api("/api/v1/simulator/hv_faults", { weak_cell_index: Number(this.value || 42), weak_cell_sag_mv: sag });
    st = r.state; renderFull();
  });
  document.getElementById("sHvIso").addEventListener("change", async function () {
    await ensureEvSelected();
    const r = await api("/api/v1/simulator/hv_faults", { isolation_kohm: Number(this.value) });
    st = r.state; renderFull();
  });
  document.getElementById("btnHvHvil").addEventListener("click", async function () {
    await ensureEvSelected();
    const cur = !(st.hv_battery && st.hv_battery.faults && st.hv_battery.faults.hvil_closed === false);
    const r = await api("/api/v1/simulator/hv_faults", { hvil_closed: !cur }); st = r.state; renderFull();
  });
  document.getElementById("btnHvPyro").addEventListener("click", async function () {
    await ensureEvSelected();
    const cur = !(st.hv_battery && st.hv_battery.faults && st.hv_battery.faults.pyrofuse_intact === false);
    const r = await api("/api/v1/simulator/hv_faults", { pyrofuse_intact: !cur }); st = r.state; renderFull();
  });
  document.getElementById("btnHvCrash").addEventListener("click", async function () {
    await ensureEvSelected();
    const cur = Boolean(st.hv_battery && st.hv_battery.faults && st.hv_battery.faults.crash_lock);
    const r = await api("/api/v1/simulator/hv_faults", { crash_lock: !cur }); st = r.state; renderFull();
  });
  document.getElementById("btnHvBench").addEventListener("click", async function () {
    await ensureEvSelected();
    const cur = Boolean(st.hv_battery && st.hv_battery.faults && st.hv_battery.faults.bench_mode);
    const r = await api("/api/v1/hv/bench_mode", { enabled: !cur, terminated_120r: true }); st = r.state; renderFull();
  });

  document.getElementById("btnHvWeakCell").addEventListener("click", async function () {
    await ensureEvSelected();
    const r = await api("/api/v1/simulator/hv_faults", { weak_cell_index: 42, weak_cell_sag_mv: 95 });
    st = r.state; renderFull();
    setHvNote("Injected Hidden Weak Cell #42 (95 mV sag) while headline SOH stays >= 90%. Check User UI → HV Battery!");
  });
  document.getElementById("btnHvRunLoad").addEventListener("click", async function () {
    await ensureEvSelected();
    const r = await api("/api/v1/hv/load_test", {});
    st = r.state; renderFull();
    setHvNote("Executed 140 A load-sag test -> Verdict: " + r.report.health_verdict + " (Δ" + r.report.load_delta_mv + " mV) · Archived to Vault #" + r.vault_slot);
  });
  document.getElementById("btnHvLowIso").addEventListener("click", async function () {
    await ensureEvSelected("mitsubishi_can_uds");
    const r = await api("/api/v1/simulator/hv_faults", { isolation_kohm: 180 });
    st = r.state; renderFull();
    setHvNote("Outlander PHEV isolation set to 180 kΩ — Outlander DBCAM procedure will now enforce live isolation block!");
  });
  document.getElementById("btnHvLeafP3102").addEventListener("click", async function () {
    await ensureEvSelected("renault_nissan_cmf");
    const r = await api("/api/v1/emulator/inject_dtc", { ecu_address: "0x79B", code: "P3102", description: "Invalid HV Battery / LBC-VCM Pairing Required", mil_on: true });
    st = r.state; renderFull();
    setHvNote("Injected Nissan Leaf P3102 on LBC 0x79B — run 'LBC-to-VCM Pairing' in User UI → Part Replacement.");
  });
  document.getElementById("btnHvVoltShvcs").addEventListener("click", async function () {
    await ensureEvSelected("gm_global_a_swcan");
    await api("/api/v1/emulator/inject_dtc", { ecu_address: "0x7E4", code: "P1FFF", description: "SHVCS Isolation / Coolant Sensor Latched Fault", mil_on: true });
    await api("/api/v1/emulator/inject_dtc", { ecu_address: "0x7E4", code: "P0AA6", description: "Hybrid/EV Battery Voltage System Isolation Fault", mil_on: true });
    const r = await api("/api/v1/simulator/hv_faults", { isolation_kohm: 240 });
    st = r.state; renderFull();
    setHvNote("Injected GM Volt/Ampera SHVCS (P1FFF + P0AA6) & 240 kΩ isolation on BECM 0x7E4.");
  });
  document.getElementById("btnHvCrashLock").addEventListener("click", async function () {
    await ensureEvSelected();
    const r = await api("/api/v1/simulator/hv_faults", { crash_lock: true, pyrofuse_intact: false });
    st = r.state; renderFull();
    setHvNote("Triggered Post-Crash Pyrofuse Lockout (" + st.hv_battery.report.crash_status.unlock_path + ").");
  });
  document.getElementById("btnHvRomBackup").addEventListener("click", async function () {
    await ensureEvSelected();
    const addr = (st.hv_battery && st.hv_battery.report && st.hv_battery.report.bms_address) || "0x761";
    const r = await api("/api/v1/passthrough/backup_rom", { ecu_address: addr });
    if (r.ok) {
      st = r.state; renderFull();
      setHvNote("Backed up " + (r.backup.size_bytes / 1024).toFixed(0) + " KB ROM (" + r.backup.mcu_hint + ") -> Vault #" + r.backup.slot + " CRC " + r.backup.crc32_hex);
    } else {
      setHvNote("ROM backup blocked: " + (r.error || "Check 12.4 V / stationary preconditions"));
    }
  });
  document.getElementById("btnHvHealthy").addEventListener("click", async function () {
    await ensureEvSelected();
    const bmsAddr = st.hv_battery && st.hv_battery.report && st.hv_battery.report.bms_address;
    if (bmsAddr) {
      await api("/api/v1/dtcs/clear", { ecu_address: bmsAddr });
    }
    const r = await api("/api/v1/simulator/hv_faults", { clear_weak_cell: true, isolation_kohm: 2850, crash_lock: false, pyrofuse_intact: true, hvil_closed: true, bench_mode: false });
    st = r.state; renderFull();
    setHvNote("Restored healthy HV pack (2850 kΩ isolation, balanced cells, pyrofuse intact, BMS DTCs cleared).");
  });
  document.getElementById("btnSeedSpin").addEventListener("click", async function () {
    const r = await api("/api/v1/simulator/seed_spin", {}); st = r.state; renderFull();
  });

  api("/api/v1/state").then(function (d) { st = d; renderFull(); });
  setInterval(async function () {
    try {
      const live = await api("/api/v1/telemetry/live?since=0");
      if (live.samples.length) liveVals = live.samples[live.samples.length - 1].values;
      if (st) st.telemetry = live.telemetry;
      renderCluster();
    } catch (_) {}
  }, 300);
  setInterval(function () {
    api("/api/v1/state").then(function (d) { st = d; renderFull(); }).catch(function () {});
  }, 1500);
})();
