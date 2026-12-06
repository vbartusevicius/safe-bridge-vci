(function () {
  "use strict";

  const WORKFLOWS = [
    { id: "oil_reset", title: "Oil & Inspection Service Reset", desc: "Reset oil-life, periodic inspection & brake fluid CBS counters after garage service.", opClass: 0 },
    { id: "epb_service", title: "EPB Brake Pad Service & ABS Bleed", desc: "Retract rear calipers (incl. Porsche 4-stage air-gap/cal), bleed ABS & zero brake sensors.", opClass: 0 },
    { id: "bms_reg", title: "12 V BMS Battery Registration", desc: "Register replacement AGM/EFB/LiFePO4 battery capacity & reset aging counters.", opClass: 0 },
    { id: "dpf_replace", title: "DPF / GPF / EGR / SCR Service", desc: "Reset replacement DPF ash/G450, run stationary regen, or prime replacement AdBlue/NOx (no deletes).", opClass: 0 },
    { id: "injector_ima", title: "Injector IMA & Fuel/Throttle Learn", desc: "Code injector IMA/QR trims, prime diesel lift pump, relearn throttle/CKP/Valvetronic.", opClass: 0 },
    { id: "gearbox_awd", title: "Gearbox (PDK/DSG/ZF/Aisin/CVT) & AWD", desc: "Calibrate clutch kiss-points, ATF shift adaptations, Haldex/VTG/Q4 pumps & shift-by-wire.", opClass: 0 },
    { id: "steer_susp", title: "Steering (SAS/EPS) & Air Suspension", desc: "Zero steering angle/torque sensors, calibrate 4-corner ride heights & rear-axle steering.", opClass: 0 },
    { id: "ev_hv", title: "EV / Hybrid HV-BMS & Thermal Bleed", desc: "Read ZEVonUDS SOH/cell delta, bleed HV/Octovalve coolant & calibrate ICCU/OBC.", opClass: 0 },
    { id: "adas_body", title: "ADAS Camera/Radar, HVAC & Body", desc: "Aim front camera/radar/360° mats, level LED headlamps, normalize windows/sunroof/HVAC flaps.", opClass: 0 },
    { id: "cluster_sync", title: "Cluster Mileage Sync (Upward Only)", desc: "Match replaced virgin cluster upward to true mileage (rollback blocked; SFD2/SERMI via pass-through).", opClass: 1 }
  ];

  let telemetry = { vbat_mv: null, ripple_mv: null, speed_kmh: null, temp_c: null, write_allowed: false };

  function logErr(ctx, err) {
    const el = document.getElementById("otaLog");
    if (el) el.textContent += "\n[ERR " + ctx + "] " + (err && err.message ? err.message : String(err));
  }

  function renderGuardian() {
    const vEl = document.getElementById("vbatVal");
    const rEl = document.getElementById("rippleVal");
    const sEl = document.getElementById("speedVal");
    const tEl = document.getElementById("tempVal");
    const gEl = document.getElementById("guardBadge");
    vEl.textContent = telemetry.vbat_mv === null ? "--.- V" : (telemetry.vbat_mv / 1000).toFixed(2) + " V";
    rEl.textContent = telemetry.ripple_mv === null ? "--- mV" : telemetry.ripple_mv + " mV";
    sEl.textContent = telemetry.speed_kmh === null ? "-- km/h" : telemetry.speed_kmh + " km/h";
    tEl.textContent = telemetry.temp_c === null ? "-- °C" : telemetry.temp_c + " °C";
    if (telemetry.vbat_mv === null) {
      gEl.className = "badge warn";
      gEl.textContent = "NO TELEMETRY";
    } else if (telemetry.write_allowed) {
      gEl.className = "badge ok";
      gEl.textContent = "WRITE GUARD READY";
    } else {
      gEl.className = "badge bad";
      gEl.textContent = "WRITE LOCKED (<12.4V / MOVING)";
    }
  }

  async function apiJson(url, opts) {
    const r = await fetch(url, opts);
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  async function pollTelemetry() {
    const cs = document.getElementById("connState");
    try {
      telemetry = await apiJson("/api/v1/telemetry");
      cs.className = "badge ok";
      cs.textContent = "SPI2 LIVE";
    } catch (err) {
      telemetry = { vbat_mv: null, ripple_mv: null, speed_kmh: null, temp_c: null, write_allowed: false };
      cs.className = "badge warn";
      cs.textContent = "OFFLINE / DEMO";
    }
    renderGuardian();
  }

  function initTabs() {
    document.querySelectorAll(".tab").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll(".tab").forEach(function (b) { b.classList.remove("active"); });
        document.querySelectorAll(".panel").forEach(function (p) { p.classList.remove("active"); });
        btn.classList.add("active");
        document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
      });
    });
  }

  function initWorkflows() {
    const grid = document.getElementById("workflowGrid");
    const box = document.getElementById("precondBox");
    WORKFLOWS.forEach(function (wf) {
      const c = document.createElement("div");
      c.className = "card";
      c.innerHTML = "<h3>" + wf.title + "</h3><p class='muted'>" + wf.desc + "</p><button class='primary'>Check Preconditions</button>";
      c.querySelector("button").addEventListener("click", function () {
        const vOk = telemetry.vbat_mv !== null && telemetry.vbat_mv >= 12400;
        const sOk = telemetry.speed_kmh === 0;
        box.innerHTML =
          "<strong>" + wf.title + "</strong><br/>" +
          "- Battery &ge; 12.4 V: " + (vOk ? "<span class='badge ok'>PASS</span>" : "<span class='badge bad'>BLOCKED</span>") + "<br/>" +
          "- Stationary 0 km/h: " + (sOk ? "<span class='badge ok'>PASS</span>" : "<span class='badge bad'>BLOCKED</span>") + "<br/>" +
          "- Pre-write 32 MB Snapshot Vault: <span class='badge ok'>AUTO-ARMED</span>";
      });
      grid.appendChild(c);
    });
  }

  function initControls() {
    document.getElementById("btnScan").addEventListener("click", async function () {
      try {
        const data = await apiJson("/api/v1/scan", { method: "POST" });
        const tbody = document.getElementById("dtcBody");
        tbody.innerHTML = (data.dtcs || []).map(function (d) {
          return "<tr><td>" + d.ecu + "</td><td><strong>" + d.code + "</strong></td><td>" + d.ftb + "</td><td>" + d.status + "</td><td>" + d.desc + "</td></tr>";
        }).join("") || "<tr><td colspan='5' class='muted'>0 DTCs stored across scanned ECUs.</td></tr>";
      } catch (err) {
        logErr("scan", err);
      }
    });

    document.querySelectorAll("[data-mux]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const mode = Number(btn.dataset.mux);
        try {
          await apiJson("/api/v1/mux", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: mode }) });
          document.getElementById("muxStatus").textContent = "Active mode: " + btn.textContent;
        } catch (err) {
          logErr("mux", err);
        }
      });
    });

    document.getElementById("btnFlashStm32").addEventListener("click", async function () {
      const f = document.getElementById("stm32Bin").files[0];
      const log = document.getElementById("otaLog");
      if (!f) { log.textContent = "Select a signed STM32H735 .bin image first."; return; }
      log.textContent = "Uploading " + f.name + " (" + f.size + " bytes) -> ESP32-C6 AN2606 flasher...";
      try {
        const resp = await apiJson("/api/v1/ota/stm32", { method: "POST", body: await f.arrayBuffer() });
        log.textContent += "\nResult: " + JSON.stringify(resp);
      } catch (err) {
        logErr("ota", err);
      }
    });
  }

  initTabs();
  initWorkflows();
  initControls();
  pollTelemetry();
  setInterval(pollTelemetry, 2000);
})();
