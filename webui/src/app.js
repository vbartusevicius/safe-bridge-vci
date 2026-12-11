(function () {
  "use strict";

  const COMMUNITY_BUILD = /*__COMMUNITY_BUILD__*/{totals:{v:0,c:0,i:0,o:0,t:0},s:{}};
  let telemetry = { vbat_mv: null, ripple_mv: null, speed_kmh: null, temp_c: null, write_allowed: false };
  let workflows = [];
  let selectedWfId = null;

  function commBadge(wf) {
    let st = wf.community_status || "";
    let cnt = wf.community_verified_count || wf.community_total_reports || 0;
    if (!st && COMMUNITY_BUILD.s && COMMUNITY_BUILD.s[wf.id]) {
      const p = COMMUNITY_BUILD.s[wf.id].split(":");
      st = { V: "VERIFIED", C: "CAVEATS", I: "ISSUE", O: "OEM_GATE" }[p[0]] || "UNTESTED";
      cnt = Number(p[1] || 0);
    }
    if (st === "VERIFIED") return '<span class="badge ok mono">VERIFIED (' + cnt + ")</span>";
    if (st === "CAVEATS") return '<span class="badge warn mono">CAVEATS (' + cnt + ")</span>";
    if (st === "ISSUE") return '<span class="badge bad mono">ISSUE (' + cnt + ")</span>";
    if (st === "OEM_GATE") return '<span class="badge data mono">OEM GATE</span>';
    return '<span class="badge mono">UNTESTED</span>';
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function logErr(ctx, err) {
    const el = document.getElementById("otaLog");
    if (el) el.textContent += "\n[ERR " + ctx + "] " + (err && err.message ? err.message : String(err));
  }

  async function apiJson(url, opts) {
    const r = await fetch(url, opts);
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function renderGuardian() {
    document.getElementById("vbatVal").textContent = telemetry.vbat_mv === null ? "--.- V" : (telemetry.vbat_mv / 1000).toFixed(2) + " V";
    document.getElementById("rippleVal").textContent = telemetry.ripple_mv === null ? "--- mV" : telemetry.ripple_mv + " mV";
    document.getElementById("speedVal").textContent = telemetry.speed_kmh === null ? "-- km/h" : telemetry.speed_kmh + " km/h";
    document.getElementById("tempVal").textContent = telemetry.temp_c === null ? "-- °C" : telemetry.temp_c + " °C";
    const gEl = document.getElementById("guardBadge");
    if (telemetry.vbat_mv === null) {
      gEl.className = "badge warn mono";
      gEl.innerHTML = '<span class="led warn"></span>NO LINK';
    } else if (telemetry.write_allowed) {
      gEl.className = "badge ok mono";
      gEl.innerHTML = '<span class="led ok"></span>WRITE ARMED';
    } else {
      gEl.className = "badge bad mono";
      gEl.innerHTML = '<span class="led bad"></span>WRITE LOCKED';
    }
  }

  async function pollTelemetry() {
    const cs = document.getElementById("connState");
    try {
      telemetry = await apiJson("/api/v1/telemetry");
      cs.className = "badge ok mono";
      cs.innerHTML = '<span class="led ok"></span>CONNECTED';
    } catch (_) {
      telemetry = { vbat_mv: null, ripple_mv: null, speed_kmh: null, temp_c: null, write_allowed: false };
      cs.className = "badge bad mono";
      cs.innerHTML = '<span class="led bad"></span>DISCONNECTED';
    }
    renderGuardian();
  }

  function renderSelectedWorkflow() {
    const box = document.getElementById("precondBox");
    const wf = workflows.find(function (w) { return w.id === selectedWfId; });
    if (!wf) {
      box.textContent = "Select a procedure below to check live preconditions and execute.";
      return;
    }
    const checks = (wf.checks || []).map(function (c) {
      return '<div class="chk-row' + (c.passed ? "" : " fail") + '"><span>' + esc(c.label) +
        '</span><span class="badge mono ' + (c.passed ? "ok'>PASS" : "bad'>BLOCKED") + "</span></div>";
    }).join("");
    box.innerHTML =
      '<div class="row" style="margin-bottom:8px;"><div><strong>' + esc(wf.title) +
      '</strong> ' + commBadge(wf) + '</div><button id="btnRunWf" class="primary"' + (wf.allowed ? "" : " disabled") + ">" +
      (wf.allowed ? "Backup &amp; Execute" : "Blocked (" + esc(wf.deny_code || "GUARD") + ")") + "</button></div>" +
      checks;
    const runBtn = document.getElementById("btnRunWf");
    if (runBtn) {
      runBtn.addEventListener("click", async function () {
        runBtn.disabled = true;
        try {
          const resp = await apiJson("/api/v1/workflow/execute", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workflow_id: wf.id })
          });
          const msg = resp.result ? resp.result.message : "Executed.";
          box.innerHTML += '<div class="info-well mono" style="margin-top:8px;margin-bottom:0;">' + esc(msg) + "</div>";
          loadVault();
          loadWorkflows();
        } catch (err) {
          logErr("workflow", err);
          runBtn.disabled = false;
        }
      });
    }
  }

  async function loadWorkflows() {
    const grid = document.getElementById("workflowGrid");
    try {
      const data = await apiJson("/api/v1/workflows");
      workflows = data.workflows || [];
      if (!workflows.length) {
        grid.innerHTML = '<p class="muted">No procedures returned by adapter.</p>';
        return;
      }
      grid.innerHTML = workflows.map(function (wf) {
        const sel = wf.id === selectedWfId ? " selected" : "";
        return '<div class="card' + sel + '" data-wf="' + esc(wf.id) + '"><div class="card-top"><h4>' + esc(wf.title) +
          "</h4>" + commBadge(wf) + '</div><p class="muted">' + esc(wf.summary || "") +
          '</p><button class="btn-sm">Select</button></div>';
      }).join("");
      grid.querySelectorAll(".card").forEach(function (card) {
        card.addEventListener("click", function () {
          selectedWfId = card.dataset.wf;
          grid.querySelectorAll(".card").forEach(function (x) { x.classList.toggle("selected", x.dataset.wf === selectedWfId); });
          renderSelectedWorkflow();
        });
      });
      renderSelectedWorkflow();
    } catch (err) {
      grid.innerHTML = '<p class="muted">Connect adapter API to load procedures.</p>';
      logErr("workflows", err);
    }
  }

  async function loadVault() {
    const tbody = document.getElementById("vaultBody");
    try {
      const data = await apiJson("/api/v1/vault");
      const snaps = data.snapshots || [];
      if (!snaps.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="muted">No backups stored yet.</td></tr>';
        return;
      }
      tbody.innerHTML = snaps.map(function (s) {
        return '<tr><td class="mono">#' + s.slot + '</td><td class="mono">' + esc(s.vin) +
          '</td><td class="mono">' + esc(s.ecu_address) + '</td><td class="mono">' + esc(s.block_id) +
          '</td><td class="mono">' + esc(s.payload_hex || "") + '</td><td class="mono">' + esc(s.crc32_hex || "") +
          '</td><td><button class="btn-sm" data-rb="' + s.slot + '">Restore</button></td></tr>';
      }).join("");
      tbody.querySelectorAll("[data-rb]").forEach(function (b) {
        b.addEventListener("click", async function () {
          try {
            await apiJson("/api/v1/vault/rollback", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ slot: Number(b.dataset.rb) })
            });
            loadVault();
          } catch (err) {
            logErr("rollback", err);
          }
        });
      });
    } catch (err) {
      tbody.innerHTML = '<tr><td colspan="7" class="muted">Adapter API unavailable.</td></tr>';
      logErr("vault", err);
    }
  }

  async function runScan() {
    const tbody = document.getElementById("dtcBody");
    try {
      const data = await apiJson("/api/v1/scan", { method: "POST" });
      tbody.innerHTML = (data.dtcs || []).map(function (d) {
        return '<tr><td class="mono">' + esc(d.ecu) + '</td><td class="mono"><strong>' + esc(d.code) +
          '</strong></td><td class="mono">' + esc(d.ftb) + "</td><td>" + esc(d.status) + "</td><td>" + esc(d.desc) + "</td></tr>";
      }).join("") || '<tr><td colspan="5" class="muted">0 DTCs stored across scanned ECUs.</td></tr>';
    } catch (err) {
      tbody.innerHTML = '<tr><td colspan="5" class="muted">Scan failed — check adapter link.</td></tr>';
      logErr("scan", err);
    }
  }

  function initTabs() {
    document.querySelectorAll(".tab").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll(".tab").forEach(function (b) { b.classList.remove("active"); });
        document.querySelectorAll(".panel").forEach(function (p) { p.classList.remove("active"); });
        btn.classList.add("active");
        document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
        if (btn.dataset.tab === "replace") loadWorkflows();
        if (btn.dataset.tab === "vault") loadVault();
      });
    });
  }

  function initControls() {
    const tBtn = document.getElementById("btnTheme");
    if (tBtn) {
      tBtn.addEventListener("click", function () {
        const root = document.documentElement;
        const next = root.getAttribute("data-theme") === "night" ? "daylight" : "night";
        root.setAttribute("data-theme", next);
        tBtn.textContent = next === "night" ? "Daylight" : "Night Bay";
      });
    }

    document.getElementById("btnScan").addEventListener("click", runScan);
    document.getElementById("btnClearDtc").addEventListener("click", async function () {
      try {
        await apiJson("/api/v1/dtcs/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        await runScan();
      } catch (err) {
        logErr("clear", err);
      }
    });
    document.getElementById("btnRefreshVault").addEventListener("click", loadVault);

    document.querySelectorAll("[data-mux]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const mode = Number(btn.dataset.mux);
        document.querySelectorAll("[data-mux]").forEach(function (x) { x.classList.remove("active"); });
        btn.classList.add("active");
        try {
          await apiJson("/api/v1/mux", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: mode }) });
          document.getElementById("muxStatus").textContent = "Active: " + btn.textContent;
        } catch (err) {
          logErr("mux", err);
        }
      });
    });

    const binIn = document.getElementById("stm32Bin");
    if (binIn) {
      binIn.addEventListener("change", function () {
        const f = binIn.files[0];
        document.getElementById("binName").textContent = f ? (f.name + " (" + (f.size / 1024).toFixed(1) + " KB)") : "Choose firmware image (.bin)...";
      });
    }

    document.getElementById("btnFlashStm32").addEventListener("click", async function () {
      const f = document.getElementById("stm32Bin").files[0];
      const log = document.getElementById("otaLog");
      if (!f) { log.textContent = "Select a firmware .bin image first."; return; }
      log.textContent = "Uploading " + f.name + " (" + f.size + " bytes)...";
      try {
        const resp = await apiJson("/api/v1/ota/stm32", { method: "POST", body: await f.arrayBuffer() });
        log.textContent += "\nResult: " + JSON.stringify(resp);
      } catch (err) {
        logErr("ota", err);
      }
    });
  }

    const cb = document.getElementById("commBuildBadge");
    if (cb && COMMUNITY_BUILD.totals) {
      const t = COMMUNITY_BUILD.totals;
      cb.textContent = "COMMUNITY: " + t.v + " / " + t.t + " VERIFIED";
      if (t.v > 0) cb.classList.add("ok");
    }

    initTabs();
  initControls();
  pollTelemetry();
  loadWorkflows();
  loadVault();
  setInterval(pollTelemetry, 2000);
})();
