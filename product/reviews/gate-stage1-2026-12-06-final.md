# Stage-1 Final Pre-EVT Gate Review Memo — SafeBridge VCI Rev A

- **Date:** 2026-12-06
- **Stage Reviewed:** `STAGE_1_EE_MECH_FW_DESIGN` → **`STAGE_2_EVT_PROCUREMENT_AND_BRINGUP`**
- **Release Package:** `hardware/releases/evt-reva/`
- **Overall Gate Verdict:** **`GO` for 5× Unbranded EVT Prototypes** *(Zero blocking hardware/CAD/firmware/compliance `FAIL`s across all 4 independent lenses; `CONDITIONAL-FIX` on commercial brand name before DVT packaging/legend freeze.)*
- **Automated Verification Executed Inside Pinned Docker:**
  - `eda`: **`27 / 27 PASS`** (`DRC = 0`, `0` unrouted, `0` planar/silk violations, **`10 / 10` `ngspice-42`** incl. 5 routed-copper-extracted tests)
  - `cad`: **`5 / 5 PASS`** + **`cad_audit.py PASS`** (`Solids = 1` on all 3 parts, `0.0 mm³` interference)
  - `fw`: **`9 / 9` ASan + UBSan suites PASS** + Cortex-M7 `arm-none-eabi-g++ -Werror` clean (`2,793 B .text / 0 B .bss`)

---

## Executive Verdict by Independent Lens

| Lens | Verdict | Summary |
| :--- | :---: | :--- |
| **1. Adversarial HW & 3D CAD Auditor** | **`GO`** | **Zero blocking FAILs.** All 12 prior FAILs + 3 post-audit catches closed in source AND frozen `evt-reva` release; BOM↔CPL 132/132 match; Gerber/CPL origin math verified. |
| **2. Supply-Chain & Procurement Buyer** | **`CONDITIONAL-FIX (GO for EVT-5)`** | **Zero NO-GO items.** 52/52 LCSC lines reconcile cleanly. Buy 10× `STM32H735VGT6` immediately from **RS Components (`2102687`, 166 in stock @ £8.26)** (DigiKey OOS/52-wk LT) & use **`ESP32-C6-MINI-1-H8`** (`$5.46` @ Mouser, identical 8 MB/pinout, `-40..+105 °C`) if `-N8` is out. Fix `"THT"` text on SMD `U1`/`U2` in `hand_fit.csv`. |
| **3. Compliance, Legal & IP Counsel** | **`GO` (unbranded EVT) / `CONDITIONAL-FIX` (launch brand)** | Zero regulatory blockers for 5 unbranded EVT units. **High-Risk Trademark Catch:** **Bufferzone Security Ltd.** owns live **USPTO Class 9 `SAFEBRIDGE` (Reg. 6234822)** covering computer hardware/software. Keep EVT unbranded; run EUIPO clearance or pick an unencumbered house mark before DVT/packaging. Add `LICENSE.md` before sharing repo. |
| **4. Finance & GTM Analyst** | **`VIABLE`** | Realistic audited COGS (**€189 @ qty 5**, **€80.50 @ qty 50**, **€50.50–56 @ qty 500**) yields **59.5% GM @ 50** and **72–74.6% GM @ 500** at **€199 ex-VAT base / €249 pro** (~130–160-unit NRE break-even). **€950–1,100 EVT-5 budget is GO.** |

---

## Consolidated Blocking FAILs: **0** (for Unbranded EVT-5 Order)

---

## Consolidated RISK & Pre-Upload Action Items

| ID | Lens | Severity | Finding & Bounded Action |
| :--- | :--- | :---: | :--- |
| **R1** | Supply Chain | **HIGH (Act Now)** | **`STM32H735VGT6` OOS at DigiKey (52-wk LT):** Order 10 pcs immediately from **RS Components (`2102687`, 166 in stock @ £8.26)** or Mouser; pin-compatible crypto alternate is `STM32H733VGT6`. |
| **R2** | Supply Chain | **HIGH (Act Now)** | **`ESP32-C6-MINI-1-N8` thinly stocked:** Confirm Mouser live stock or substitute pin/8 MB-identical **`ESP32-C6-MINI-1-H8`** (in stock @ Mouser `$5.46`, `-40..+105 °C`). |
| **R3** | IP / Legal | **HIGH (Pre-Launch)** | **Live USPTO Class 9 `SAFEBRIDGE` (Reg. 6234822, Bufferzone Security):** Do **not** print brand or CE/WEEE marks on EVT shells; complete EUIPO clearance or pick a clean house mark before DVT packaging. |
| **R4** | HW / Bus | **MEDIUM** | **Permanent CAN1 120 Ω (`R8/R9`):** Vehicle bus + 120 Ω loads bus to ~40 Ω. **Action:** Depopulate `R8/R9` on 2 of 5 EVT boards to A/B bus loading on real cars. |
| **R5** | HW / DFM | **MEDIUM** | **JLCPCB CPL centroid & `SP60P11P8` SOP-8L pads:** Visually verify `J2`, `K1–K3`, `T1`, `U6`, `U10`, and `Q1` (`C41355205`) inside JLCPCB's 3D Placement Viewer before confirming checkout. |
| **R6** | HW / Spec | **LOW** | **J1850 is pull-down/RX-only** (no 8 V high-side TX driver); `spec.yaml` still mentions `P8V_J1850`; `hand_fit.csv` says `"Hand-soldered THT"` on SMD `U1`/`U2`. Clean up in `evt-reva` before fab upload. |
| **R7** | Supply Chain | **LOW (PVT)** | **`NCV7356D1R2G` (360 @ LCSC) & `SP60P11P8` (792 @ LCSC):** Fine for EVT/DVT; qualify `NCV7356D2R2G` (Newark/OnlineComponents) & `FDS6679AZ` before 500-unit PVT. |
| **R8** | Process | **LOW (Pre-Order)** | Commit & tag `evt-reva` in `git` and add `LICENSE.md` before uploading release ZIPs. |

---

## Updated Audited COGS & Margin Waterfall (`€199 ex-VAT` Base / `€249` Pro)

| Tier | Landed COGS (est.) | GM @ €199 Base | GM @ €249 Pro | Guardrail (`>=55%` DTC / `>=65%` Dist) |
| :--- | :---: | :---: | :---: | :--- |
| **Qty 5 (EVT)** | **€189.00** *(updated w/ €20.50 real external `U1/U2/J1`)* | 5.0% | 24.1% | EVT prototype NRE (~€950–1,100 total) |
| **Qty 50 (DVT)** | **€80.50** | **59.5%** | **67.7%** | **PASS DTC** (`>= 55%`) |
| **Qty 500 (PVT)** | **€50.50–56.00** | **71.9–74.6%** | **77.5–79.7%** | **PASS DTC & Distributor** (~130–160-unit NRE payback) |

---

## Items Only Physical Bench Testing Can Prove (Stage-2 `bench/results/`)
1. Measured EV deep-sleep current `< 0.50 mA` across `Q1`, `D1`, `F1`, `U12`, `U1` STOP/STANDBY, and `Q2` divider clamp chain.
2. Live `50 MHz` `REFCLKO` from `LAN8742AI` (`U6.14`) into `PA1` + `100BASE-TX` DoIP eye diagram & EMC through `G6K-2F-Y` relay contacts.
3. Physical ISO 7637-2 Pulse 5b transient clamping survival & thermal rise under sustained DoIP + 3× CAN-FD traffic.
4. End-to-end wireless `ESP32-C6 → STM32H735` ST AN2606 ROM flashing over `USART1` (`PA9/PA10`) + `TC2030` SWD pogo access.
5. Physical PA12-FR enclosure fit: `J1962` snout retention, flush rounded USB-C insertion, `SW1` C-spring click life, `LED1/LED2` glow through `0.40 mm` diffuser skin, `BZ1` 4 kHz SPL through `1.0 mm` blind diaphragm, and M2.5 self-tapping boss torque.
6. Real-vehicle CAN1 bus loading comparison (`R8/R9` populated vs. depopulated on 2 of 5 EVT boards).
