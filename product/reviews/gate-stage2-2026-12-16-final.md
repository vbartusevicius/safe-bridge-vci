# Stage-2 Pre-EVT Gate Review — SafeBridge VCI Rev A (Final Re-Audit)

- **Date:** 2026-12-16
- **Variant / Revision:** `SafeBridge VCI Rev A` (`66.0 × 41.0 × 1.6 mm` 4-layer ENIG PCB, `195` parts / `185` nets, `193` JLCPCB SMT parts / `64` unique LCSC lines, `STM32H723VGT6` + `ESP32-S3-MINI-1-N8`, `100% 0805` general passives; `88.9 × 46.8 × 21.4 mm` 3-part Wide-Top Exo-Visor)
- **Supersedes:** `product/reviews/gate-stage2-2026-12-16.md` (`NO-GO` due to `F1`)
- **Stage:** `STAGE_2_EVT_PROCUREMENT_AND_BRINGUP` (`0` physical units built)
- **Requested Spend:** Unbranded **EVT-5** batch (`~€920–1,050` landed est. across 4L Standard PCBA + JLC3DP PA12-FR shells + `OBD2-Shop 110169` plugs)

---

## Executive Verdict: **`GO` (for Unbranded EVT-5 Prototype Spend — 0 `FAIL`s across all 4 independent lenses)**

| Independent Lens | Verdict | Summary |
| :--- | :---: | :--- |
| **Adversarial HW Auditor** | **`CONDITIONAL-GO`** *(0 FAIL)* | **`F1`, `R1` (@ 14.4 V), `R3`, `R4` CLOSED & PASS.** Copper-extracted `ngspice` proves active SAE J1850 VPW (`6.5–8.75 V` @ `12.6 V` & `28 V`), PWM (`3.9–5.2 V` / `< 0.5 V`), RX logic levels (`10 kΩ / 22 kΩ` + `BAT54S`), `< 1 µA` EV sleep, `2× 1 kΩ 1206` (`0.50 W`) K-Line shorted-bus `< 0.21 W`/part, and `P3V3_MAIN_EN`-gated `Q14`/`Q15` ideal-OR. `DRC = 0`, `unrouted = 0`, `jlc_cpl_audit = PASS (193 parts, 0 FAILs)`. Flagged 5 non-blocking analog margin risks (`R-N1`..`R-N5`) for EVT bench tracking & Rev B hardening. |
| **Supply-Chain Buyer** | **`CONDITIONAL-FIX`** *(GO for EVT-5)* | **0 OOS / EOL / High-Difficulty blockers** across all `64` unique LCSC lines (`C2145`, `C4410`, `C17408`, `C17520`, `C8598` all Basic with `>1 M` stock; `C2123` Extended `11.3 k+`, net Extended feeder delta = **`0`**). **Mandatory upload condition:** panelize `66 × 41 mm` PCB into **`≥ 70 × 70 mm` array** (e.g. `3 × 2` with rails/fiducials) for **JLCPCB Standard PCBA + X-ray** on `C2913206`. Track NRND `G6K-2F-Y` (`C2982926`, `9,458` stock) RFQ before DVT. |
| **Compliance & Legal** | **`GO` (EVT-5 Unbranded)** | Tri-license `LICENSE.md`, unbranded `--unbranded` EVT visor (`LEG-7`), stationary-use labeling, and `SAFEBRIDGE` USPTO Reg. `6234822` guardrails **PASS**. Residual R7 doc/UI sync items (`2AC7Z-ESP32S3MINI1` FCC ID in `legal-risk-register.md`, `stage1-silicon-and-bom-spec.md`, `software/webui/index.html`, `readme-banner-*.svg`, `enclosure.py` docstring) cleaned up in this release baseline. |
| **Finance & GTM** | **`VIABLE` (`GO` EVT-5)** | Incremental Option 1 BOM + placement delta is **`~€0.08–0.10/unit` (`€0` setup delta, `~€0.50` total on EVT-5, est.)** — immaterial. `qty_50` GM **`59.4%`** (`≥ 55%` DTC @ `€199`) and `qty_500` GM **`74.5%`** (`≥ 65%` dist) remain intact with full Pillar #4 J1850 coverage restored. |

---

## 1. Blocking `FAIL` Items
- **None (`0` FAILs).** `F1` from `gate-stage2-2026-12-16.md` is closed in hardware and verified in routed-copper `ngspice`.

## 2. Accepted EVT-5 `RISK` & Operational Conditions (Track in Bench / Rev B)

| ID | Lens | Risk / Condition | Disposition |
| :--- | :--- | :--- | :--- |
| **R-N1** | HW | `Q20` (`MMBT5551` SOT-23) dissipates `~0.45 W` (`12.6 V`) / `~2.1 W` (`28 V`) if J1850 TX stays stuck-ON continuously into a dead-shorted `J1.2` (`> 0.35 W` DC rating; normal 200 µs VPW pulses are safe). | **Accept for EVT-5** with mandatory firmware hardware-timer TX watchdog (`≤ 1 ms` max dominant pulse); evaluate SOT-89/SOT-223 NPN in Rev B. |
| **R-N2** | HW | `R44A` + `R44B` (`2× 1 kΩ 1206` = `0.50 W`) survives a continuous `14.4 V` shorted K-Line (`0.207 W`/part), but a `28 V` truck K-Line dead short dissipates `~0.78 W`/part. | **Accept for 12 V-fleet EVT-5**; keep firmware K-Line short-detect timeout, and consider `2512 1 W` for 24 V truck Rev B. |
| **R-N3** | HW | `R81` (`2.2 kΩ 0805`) dissipates `163 mW` (`> 125 mW` DC) if VPW TX stays stuck-ON at `28 V` (`~80 mW` average at 50% TX duty). | **Accept for 12 V EVT-5** (`12.6 V` → `5.6 mW`); bump `R81` to `4.7 kΩ` in Rev B. |
| **R-N4** | HW | `D19`/`D20` (`B5819W`, `40 V` VRRM) has only `~1.1 V` margin against a `38.9 V` load dump conducted directly onto `J1.2`. | **Accept for 12 V EVT-5**; swap to `60 V` Schottky (e.g. `B160`/equivalent) in Rev B. |
| **R-N5** | HW | `R17/R19` (`10 kΩ/22 kΩ`) relies on `D17` (`BAT54S`, `0.39 mA`) clamping `J1850_RX_CAP` during every VPW dominant pulse. | **Accept for EVT-5** (within STM32 abs-max); inspect `P3V3_MCU` ripple on bench. |
| **SC-1** | Supply | `ESP32-S3-MINI-1-N8` (`C2913206`) requires **JLCPCB Standard PCBA + X-ray**, minimum single-board size `70 × 70 mm`. | **Mandatory at upload:** panelize `66 × 41 mm` PCB into **`3 × 2` panel** (or `≥ 70 × 70 mm` array with rails/fiducials) and upload Gerbers + BOM + CPL atomically. |
| **SC-2** | Supply | `G6K-2F-Y-TR DC5` (`C2982926`, `9,458` stock) is NRND; `TPS7A1633DGNR` & `SP60P11P8` thin at qty-500+. | **OK for EVT-5**; open Aratas/Omron + TI/Vishay second-source RFQs before DVT. |
| **LEG-7** | Legal | Live USPTO Class 9 `SAFEBRIDGE` (Reg. `6234822`, Bufferzone Security). | **Mandatory:** keep EVT-5 shells & silkscreen strictly **unbranded** (`--unbranded`); clear house mark before DVT packaging/sales. |
| **PROC-1** | Process | Uncommitted git working tree during audit. | Commit & tag the audited EVT-5 baseline before uploading to JLCPCB. |

---

## 3. Verified Digital `PASS` Evidence (Docker-First)
- **PCB & Routing:** `66.0 × 41.0 × 1.6 mm` 4-layer FR4, `195` parts, `185` nets, `100% 0805` general passives, **`DRC = 0`**, **`unrouted = 0`**, `0` silk/planar errors.
- **EDA & Routed-Copper `ngspice` (`drun.py eda`):** **`33/33` passed** (`10/10` copper-extracted `ngspice`, incl. active J1850 VPW/PWM/RX/sleep, `0.50 W` parallel K-Line, `P3V3_MAIN_EN` ideal-OR, ISO 7637-2 Pulse 5b, CAN-FD SIC, DoIP Option 1/2).
- **Automated Audits:** `schematic_erc_audit.py` **`PASS` (0 findings)**; `jlc_cpl_audit.py` **`PASS` (193 parts, 0 FAILs)**; `validate_product_repo.py` **`OK`**.
- **Mechanical CAD (`drun.py cad`):** **`6/6` passed** (`88.9 × 46.8 × 21.4 mm`, `Solids = 1`, `0.0 mm³` interference).
- **Firmware & Software (`drun.py fw`, `drun.py lint`):** `BoardPins.hpp` (`82` pins, `PD11 J1850_TX_VPW`), **`1/1` ASan/UBSan ctest**, **`27/27` software pytest + `ruff` clean**.

---

## 4. Items Only Physical Bench Testing Can Prove (`bench/results/` EVT Exit Gate)
1. Real EV deep-sleep current (`< 0.50 mA` hard limit, `< 0.20 mA` target) on `VBAT = 12.6 V` with `U14`/`U2` off and `Q13`/`Q17`/`Q19` blocking.
2. Active SAE J1850 VPW (`6.25–8.75 V`) & PWM (`3.8–5.25 V / ≤ 1.2 V`) waveforms into real GM/Chrysler/Ford bus capacitance + `Q20`/`D19`/`D20` thermal margin & `D17` clamp behavior on `P3V3_MCU`.
3. `LAN8742AI` `50 MHz REFCLKO` phase jitter and `100BASE-TX` DoIP Option 1/2 eye diagram through `G6K-2F-Y` relays and `HX1188NLT` magnetics.
4. Direct `ESP32-S3` USB-C `CDC-NCM` Zero-App Web-UI (`U15 SEL = 0`), deterministic `STM32H723` USB-C J2534 (`U15 SEL = 1` with `U2` powered OFF), and `USART1` AN2606 recovery OTA.
5. `OBD2-Shop 110169` `360°` crevice capture, flush USB-C fit, `0.45 mm` RGB diffuser luminance, and `MLT-5020` acoustic output in real JLC3DP PA12-FR shells.
6. Pre-order visual check of `U1`, `U2`, `U14`, `J2`, `Q18–Q21`, `D19–D20`, `DZ4–DZ5`, and `K1–K3` in JLCPCB's 3D viewer.
