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
