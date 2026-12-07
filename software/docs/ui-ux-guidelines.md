# SafeBridge VCI — Pro Telemetry & Diagnostic Workbench UI/UX Guidelines

Grounded in real-world cross-industry precision instruments — **MoTeC i2 Pro**, **AiM Race Studio 3**, **PicoScope 7 Automotive**, **Foxglove Studio**, **Saleae Logic 2**, **Hella Gutmann SDI**, and **Autel MaxiSYS Ultra S2** — explicitly avoiding generic SaaS/AI webpage patterns.

---

## 1. Visual Architecture (Zero-Waste Instrument Workbench)
1. **Locked Full-Viewport Instrument Shell (`100vh`):** No marketing headers, no floating drop-shadow SaaS cards, no decorative gradients or neon glows. Every pixel earns its place via `1 px` crisp structural dividers (`--hairline`).
2. **Dual Calibrated Themes:**
   - **Swiss Daylight Bench (Default):** `#F6F7F6` instrument surface, `#FFFFFF` plot & table planes, `#101418` primary ink, high-contrast WCAG AA+ legibility under garage skylights.
   - **Graphite Oscilloscope (Night Bay):** `#0D1014` matte charcoal canvas, `#141920` plot surface, muted technical gridlines (`#222A35`) so colored sensor waveforms pop with zero eye glare.
3. **Tabular Monospace Instrumentation:** Every numeric channel (`12.74 V`, `3,420 rpm`, `1.38 bar`, `0x7E0`, `00:14.80`) uses `font-variant-numeric: tabular-nums` so live 10 Hz updates never shift layout.
4. **Calibrated 8-Channel Trace Palette (Colorblind-Safe & High-Contrast):** Distinct engineering trace colors (`Cobalt #2563EB`, `Crimson #DC2626`, `Emerald #059669`, `Amber #D97706`, `Violet #7C3AED`, `Cyan #0891B2`, `Magenta #DB2777`, `Slate #475569`) paired with active channel markers and redlines (`12.4 V` Anti-Brick threshold).

---

## 2. Real-Time Sensor Telemetry, Recording & Replay (MoTeC i2 + PicoScope 7 + Foxglove)
1. **Top Navigation & Safety Guard Strip (`software/webui/`):**
   - Clean single-row workbench header: Mode Tabs (**`Vehicle & Topology`**, **`Live Telemetry`**, **`Part Replacement`**, **`Backups`**, **`Settings`**) + Connected Vehicle VIN/Platform pill + Live VBAT & Speed pill + **`WRITE ARMED` / `WRITE LOCKED`** guard badge + **`Night Bay` / `Daylight`** theme toggle.
   - Simulation, fault injection, and driving scenario controls live strictly in the separate **HIL Vehicle & OBD-II Bench Simulator** (`software/simulator-ui/` at `/simulator`) so the Workshop User UI stays 100% clean.
2. **Left Channel Inspector Sidebar (`320 px`, AiM Race Studio 3 / MoTeC i2):**
   - Shows **ALL live vehicle sensors** (universal OBD-II + active OEM plugin sensors) grouped cleanly by subsystem (`Power / Guard`, `Powertrain / Air`, `OEM / EV / Emissions`).
   - Every row displays: color toggle swatch, sensor name, **Cursor Value** (live or at replay playhead), **Min / Avg / Max** statistics, and an inline micro-sparkline.
3. **High-DPI `<canvas>` Multi-Channel Waveform Engine (`60 fps`):**
   - **Stacked Lanes** (synchronized independent Y-axes per channel — zero scale clipping) OR **Overlaid Normalized** toggle (`G` shortcut, MoTeC style).
   - **Synchronized Crosshair Cursor:** Hovering anywhere draws a crisp vertical cursor across all visible lanes with exact per-channel values at `t`.
   - **Delta Ruler (`Click + Drag` on chart, AiM/MoTeC `Delta`):** Measures `Δt` and per-channel `Δy` between any two points on the drive!
   - **Bookmark / Event Flags:** `[+ Flag]` drops an annotated vertical marker on the timeline (`"Misfire felt"`, `"Voltage sag"`).
4. **Docked Bottom Foxglove Playback & Scrubber Bar (`60 px`):**
   - Full-width overview scrubber displaying the drive's **RPM/Speed silhouette**, bookmark ticks, and fault-zone shading.
   - Transport buttons (`|◀` step back, `▶/⏸` play/pause `Space`, `▶|` step forward `←`/`→`), speed selector (`0.25×`, `0.5×`, `1×`, `2×`, `4×`), Loop toggle, Saved Drive Selector, and 1-click **CSV / JSON Export**.

---

## 3. Plain Workshop Copy & Safety Honesty
- **Plain Workshop Verbs — Zero Hardware/Marketing Jargon in UI Controls:** Technicians do not care about flash chip part numbers (`W25Q256JVEIQ`), memory sizes (`32 MB`), or internal marketing names (`Snapshot Vault`, `Play Replay`). Use short, direct verbs: **`Pause` / `Play`**, **`Record` / `Stop`**, **`Backup & Execute`**, **`Backups`**, **`Restore`**, **`Update Adapter Firmware`**.
- **Master-Detail Filtering (Carbon / Visa PDS):** Never crowd narrow sidebars with >5 wrapping filter pills. Use an instant **Search input** + single-select **Category dropdown with item counts** + live **match counter & 1-click Reset**.
- **Compact Object Headers (Polaris / Linear / Stripe):** Keep entity headers to 2 scannable rows (Breadcrumb + Title + <=2 primary actions; concise metadata chips) — never dump multi-sentence paragraphs into top headers.
- **ECU Topology Map:** Interactive SVG bus graph grouped by physical wire (`HS-CAN-FD`, `MS-CAN`, `DoIP Opt 1/2`, `GM SW-CAN`) with slide-in ECU Inspector.
- **Precondition Transparency:** Never hide why a write is blocked; show exact failing measurement and physical fix, save a verified backup automatically before any write, and offer 1-click Restore.
- **Honest OEM Security Gates:** Label `OEM_SFD2_SERMI` modules clearly as OEM pass-through only.
