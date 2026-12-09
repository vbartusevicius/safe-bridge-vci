# SafeBridge VCI — Brand, Design System & Instrument UI/UX Specification

Single source of truth for SafeBridge VCI's visual identity, brand colors, physical-to-digital CMF alignment, component craft, telemetry oscilloscope UX, and guided workshop interaction rules.

Grounded in precision engineering instruments — **Braun / Dieter Rams**, **Teenage Engineering**, **Linear**, **Saleae Logic 2**, **MoTeC i2 Pro**, **PicoScope 7 Automotive**, **Foxglove Studio**, and **Autel MaxiSYS Ultra** — explicitly avoiding generic SaaS/marketing webpage patterns.

---

## 1. Brand Identity & Physical-to-Digital Alignment

### Aesthetic Archetype: **Hybrid Tactile Instrument**
SafeBridge VCI is a physical precision diagnostic instrument, not a consumer web app. Both software and hardware share one calm, matte, machined language where live vehicle telemetry and safety interlocks are the only high-chroma signals:

- **Night Bay (Default Software Theme — Graphite Precision × Tactile Instrument):** Matte bead-blasted charcoal surfaces, recessed digital meter wells, subtle top specular highlights, crisp `3–6 px` machined radii, glowing `6 px` micro-LEDs. Optimized for dim garage bays and under-dash diagnostics.
- **Daylight Bench (Companion Light Theme — Braun Stone × Tactile Instrument):** Warm anodized bone/stone chassis, ceramic-paper instrument planes, solid machined seam borders, subtle physical button bevels. Optimized for sunlit driveways and bright open bays.
- **Enclosure & Hardware CMF Direction — 3-Part Wide-Top Exo-Visor (`78.9 × 46.8 × 21.4 mm`, `mechanical/cad/enclosure.py`) *(run `--unbranded` for commercial EVT per `docs/compliance/legal-risk-register.md` `LEG-7`)*:**
  - **Part 1 — Night Graphite Lower Chassis (`bottom_shell.step`):** Matte dark graphite (`#141820` PA12-FR / PETG-CF) extended wide-top SAE J1962 trapezoid locking 360° into `OBD2-Shop 110169`'s `1.70 mm` corpus retention crevice, with flush rounded USB-C lead-in and 4× M2.5 counterbores.
  - **Part 2 — Matte White Flush Optical Core (`top_shell.step`):** Pure Matte White (`#F2F4F7`) functional upper shell sitting **flush at `Z = 21.40 mm`** and flush at the rear wall — provides a zero-epoxy `0.45 mm` white shine-through diffuser skin for `LED1`/`LED2` (seamless pure white when OFF, true-color Emerald/Blue/Crimson glow when ON), integral C-spring `SW1` wake button, sealed `1.0 mm` `BZ1` acoustic diaphragm + Braun 3×3 blind acoustic dots, and blind M2.5 clamp bosses.
  - **Part 3 — Glued Signal Orange U-Visor (`orange_visor.step`):** Thin `1.05 mm` **Signal Orange (`#F05A1A` / RAL 2004)** wrap-around U-visor glued flush into a `1.20 mm` registration shelf with razor-sharp White↔Orange seams, finger-friendly external edge fillets (`R = 2.6 / 1.05 mm`), tactile side grip flutes, and debossed `SafeBridge VCI` across the front brow — doubles as brand signature and a high-visibility dark-footwell locator.
  - **Packaging & Documentation:** Warm Braun Stone (`#E9E6DF` / `#F7F5F0`) with Graphite ink (`#161719`), Signal Orange hardware seal, and Precision Blue technical schematics.

---

## 2. Color System & Dual-Accent Semantic Roles

Never hardcode raw hex values in components, SVGs, or `<canvas>` renderers; consume semantic CSS custom properties so Night Bay and Daylight Bench stay 100% coherent.

### Strict Accent & Status Separation Rules
1. **Signal Orange (`--accent`) = Physical Hardware & Primary Action (`< 5%` of viewport):**
   - Reserved exclusively for: brand mark (`SB`), primary execution CTA (`Backup & Execute`, `Rescan Vehicle`, `Save Settings`), active navigation rail detent bar (`2.5 px`), and hardware toggle switch `ON` state.
2. **Precision Blue (`--data`) = Data, Telemetry & Selection:**
   - Reserved exclusively for: active selection borders (ECU topology node, procedure list item), keyboard `:focus-visible` rings, interactive links (`a:not(.btn)`), telemetry zoom/scrubber viewport brackets, `ROAD CAL` active monitoring badge, and primary oscilloscope trace.
3. **Vehicle Health & Safety (Calibrated Away from Signal Orange):**
   - **Emerald (`--ok`):** Healthy ECU (`0 DTC`), `WRITE ARMED`, passing preconditions.
   - **Golden Yellow (`--warn`):** Shifted cleanly toward yellow-gold so it is never confused with Signal Orange. Reserved for `OEM Pass-Through` (`OEM_SFD2_SERMI`), paused states, and `Needs bench verification`.
   - **Cherry Crimson (`--bad`):** Shifted cleanly toward cool crimson-rose so it is never confused with Signal Orange. Reserved for DTC faults, `WRITE LOCKED`, `12.4 V` redlines, and destructive/abort actions.
4. **No Loud "Alert-Box" Borders:** Status badges and fault cards use low-opacity surface tints (`9–13%`) paired with subtle `28–34%` borders and a `3 px` left status rail — never saturated pastel fills with matching heavy solid borders.

### Complete Design Token Reference

| Token | Hybrid Night Bay (Default) | Hybrid Daylight Bench | Role |
| :--- | :--- | :--- | :--- |
| `color-scheme` | `dark` | `light` | Native form/scrollbar polarity |
| `--bg` | `#0A0C0F` | `#E9E6DF` | Outer app shell / canvas floor |
| `--surface` | `#12151B` | `#F7F5F0` | Primary cards, nav rail, plot plane |
| `--surface-2` | `#191D25` | `#EFECE5` | Raised buttons, hover rows, ECU cards |
| `--surface-3` | `#202631` | `#FFFFFF` | Overlays, toasts, inline crosshair pills |
| `--well` | `#0D1015` | `#E2DFD7` | Recessed meter wells, inputs, table headers |
| `--hairline` | `rgba(255, 255, 255, 0.08)` | `#D2CEC4` | Card edges, table rules, dividers |
| `--border-ctrl` | `rgba(255, 255, 255, 0.145)` | `#B9B3A7` | Interactive inputs, buttons, switches |
| `--border-strong` | `rgba(255, 255, 255, 0.25)` | `#928C80` | Hovered control borders, bus trunks |
| `--grid` | `rgba(255, 255, 255, 0.055)` | `rgba(22, 23, 25, 0.08)` | Oscilloscope gridlines & subtle row rules |
| `--ink` | `#F2F4F7` | `#161719` | Primary headings, values, active labels |
| `--muted` | `#9AA4B2` | `#4E5157` | Body copy, inactive tabs, descriptions |
| `--subtle` | `#687385` | `#75777D` | Units, micro-labels, placeholders, footers |
| `--accent` / hover | `#F05A1A` / `#FF6D2E` | `#E85012` / `#CF430A` | **Signal Orange** — hardware & primary CTA |
| `--data` / ink | `#4F8BFF` / `#7FB0FF` | `#1E50D8` / `#1E50D8` | **Precision Blue** — data, focus, links |
| `--ok` | `#2DD4A0` | `#057A55` | Healthy / Write Armed / Pass |
| `--warn` | `#F5C542` | `#A87600` | Golden Yellow — OEM gate / Warn |
| `--bad` | `#F43F5E` | `#C81E3A` | Cherry Crimson — Fault / Write Locked |
| `--r-sm` / `md` / `lg` | `3px` / `4px` / `6px` | `3px` / `4px` / `6px` | Machined instrument corner radii |

### Shared Cross-Surface Mandate
All three UIs in the repository inherit this exact token system:
1. **Companion Workshop Workbench:** `software/webui/` (`app.css`, `index.html`, `app.js`)
2. **Embedded ESP32-C6 Offline Console:** `webui/src/` (packed into `firmware/generated/WebAssets.hpp` via `webui/scripts/pack_webui.py`; hard flash gate `< 16,384 B` gzipped)
3. **HIL Vehicle & OBD-II Bench Simulator:** `software/simulator-ui/` (Night Bay theme, strictly isolated at `/simulator`)

---

## 3. Typography, Iconography & Tactile Controls

1. **100% Offline-Safe Typography (Zero External Font CDNs):**
   - Sans stack: `"Inter", -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", system-ui, sans-serif`
   - Monospace stack: `"JetBrains Mono", "SF Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` with `font-variant-numeric: tabular-nums` on every live numeric readout, address, VIN, and timestamp so 10 Hz updates never jitter layout.
   - **Weight Discipline:** Body/controls `13px` at `400/500`; page titles `18px` at `600` (`-0.02em`); tracked uppercase mono section kickers `10.5px` at `600` (`+0.08em`). Avoid `700/800` weight inflation.
2. **Inline Vector Iconography:**
   - Use crisp `1.75 px`-stroke inline SVG icons (`viewBox="0 0 24 24"`, `stroke="currentColor"`). Never ship raw Unicode control symbols (`⏸ ▶ ● ■ ⚑ ✓ ✗`) that misalign across OSes.
3. **Tactile Instrument Controls & Scrollbars:**
   - Replace raw checkboxes with pill toggle switches (`.switch-lbl` + `.sw-track`, Signal Orange when `checked`), style `<select>` with custom SVG chevrons, use recessed segmented controls (`.seg-group`), and style scrollbars with `color-scheme` + thin `8 px` theme-matched thumbs (`transparent` track, `--border-ctrl` thumb) so light-grey OS scrollbars never break Night Bay.
4. **Low-Cognitive-Load Badges & Provenance:**
   - Routine access levels (`Standard Access`, `Open Access`, `Gateway Auth`) render as quiet neutral pills (`.tag.off`). Reserve color badges strictly for actionable states (`OEM Pass-Through` amber, `Guided` green, DTC faults red).
   - Never display raw `SCREAMING_SNAKE_CASE` database enums (`VERIFIED_STANDARD`, `PUBLIC_STANDARD`, `USER_ACTION`). Humanize them and place data provenance into a single quiet hairline footer (`.prov-footer`) at the bottom of the inspector/procedure card with a high-contrast `--data-ink` `Reference ↗` link.

---

## 4. Layout Shell, Topology & Live Oscilloscope UX

1. **Inverted-L Instrument Shell (`100vh`):**
   - Left navigation rail (`226 px` desktop; collapses to `58 px` icon-only below `1040 px`) with Signal Orange active detent bar, live fault count badge, USB-C status well, and persistent Night Bay / Daylight Bench toggle (`localStorage["sb-theme"]`).
   - Top `50 px` context & Anti-Brick strip: ellipsizing vehicle model + VIN (`flex: 1; min-width: 0`) paired with a non-shrinking (`flex-shrink: 0`) recessed live VBAT meter (with `12.4 V` fill bar), vehicle speed, and `WRITE ARMED` / `WRITE LOCKED` / `ROAD CAL` guard pill.
2. **Vehicle & ECU Topology + Live Module Measurements:**
   - Theme-aware SVG Gateway-rooted bus map (`HS-CAN-FD`, `MS-CAN`, `DoIP Opt 1/2`, `GM SW-CAN`) with `3 px` left status rails and Precision Blue selection rings.
   - Selected ECU Inspector displays **Live Module Measurements** ticking in-place at 10 Hz from `oem_<ecu>_<pid>` channels with 1-click **`Plot →`** / **`Plot All →`** buttons that open Live Telemetry with the sensor plotted and focused (raw byte formulas & source confidence live cleanly in row hover tooltips).
3. **High-DPI `60 fps` Multi-Channel Oscilloscope (`software/webui/`):**
   - **Single Unified Interactive Legend & Cursor HUD (`#scopeHud`):** Zero duplicate legend bars or giant floating tooltip boxes. Displays cursor timestamp, drag-to-zoom `Δt`, and clickable channel chips with stripped PID names and tabular readouts.
   - **Stacked Mode:** Enforces `94 px` minimum lane height with smooth vertical scrolling and mirrored top/bottom time axes when tall. Clicking any HUD chip **expands that lane to ~56% viewport height (`>= 220 px`, 5 Y-axis ticks)** with smooth scroll-into-view while keeping other lanes as compact synchronized reference strips (`Esc` or click again to restore).
   - **Overlaid Mode:** Adaptive color-coded **real physical multi-Y-axes** (no generic `0–100%` axis), automatically sharing axes across compatible same-unit sensors and fitting as many `46 px` left/right axes as fit within 45% of canvas width. Clicking any HUD chip solo-highlights that trace (`2.4 px` + area fill + warning redline) and pins its Y-axis to the primary left edge.
   - **Smart Engineering Auto-Scaling (`Auto Y` default + `Full Y` toggle):** Snaps bounds to `1-2-2.5-5` oscilloscope decades with zero-anchoring and sensible minimum span headroom (e.g., `44–52 mV` AC ripple scales to `0–100 mV` rather than flat-lined `0–600 mV` or noisy `40–55 mV`; `12.74 V` frames `11.5–13.5 V` around the `12.4 V` redline).
   - **Inline Crosshair Hover Pills:** Hovering the chart renders a dashed vertical crosshair, ringed trace intersection dots, a blue X-axis timestamp pill, and compact color-railed value pills directly beside each trace (with vertical anti-collision relaxation in Overlaid mode and automatic left/right edge flipping). X-axis tick density adapts to `Math.floor(plotW / 105)` so labels never collide.
4. **Plain Workshop Verbs:**
   - Never expose internal flash part numbers or marketing jargon in UI controls. Use short direct verbs: **`Pause` / `Play`**, **`Record` / `Stop`**, **`Backup & Execute`**, **`Backups`**, **`Restore`**, **`Update Adapter Firmware`**.

---

## 5. Interactive Guided Procedure UX Guardrails

1. **Above-the-Fold Active Session & Zero Contradictory Preconditions:**
   - Render `#wfProcedureHost` directly beneath the compact workflow header/meta grid and **hide `#wfPreStartWrap`** (static overview steps, 3-chip rail, pre-start stationary `Preconditions (Live)`, and Start CTA) whenever a guided procedure is active or displaying its completion summary. Never show a red `Vehicle Stationary (0 km/h)` pre-start error while an authorized dynamic road calibration is in progress.
2. **Phase-Aware Header & List Badges:**
   - Top bar right-hand guard pill (`flex-shrink: 0` so long vehicle titles never clip it) displays **`ROAD CAL · 0x31 0x03`** (Precision Blue) while an `allow_while_moving` routine is actively monitoring, and returns to `WRITE ARMED` / `WRITE LOCKED` otherwise.
   - Left-rail active procedure card displays **`ROAD CAL`**, **`ACTION`**, or **`RUNNING`** instead of `Vehicle Moving`.
3. **Zero Duplicate Copy & Zero Raw Enum Names:**
   - Never duplicate `instruction` verbatim inside `.proc-guidance` — display `.proc-guidance` only for live status/criterion feedback distinct from the static step instruction.
   - Map internal enums (`USER_ACTION` → `Driver / Tech Step`, `LIVE_POLL` → `Live ECU Monitoring`, `VERIFY_DTCS` → `Final Verification`, `OEM_DOC_REF` → `OEM service manual`) to plain workshop labels.
4. **Immediate State Sync & Fresh Local Assets:**
   - When a live procedure transitions to `COMPLETED`, `ABORTED`, or `FAILED`, immediately fetch `/api/v1/state` and re-render so the Backups counter, Vault table, and Topology DTC counts update without delay.
   - Serve local workbench `.html`/`.js`/`.css` assets with `Cache-Control: no-store` and wrap interactive button handlers in `try/catch` error toasts.
