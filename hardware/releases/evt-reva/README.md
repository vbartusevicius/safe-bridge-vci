# SafeBridge VCI — EVT Rev A Manufacturing Release Pack

Generated automatically by `hardware/eda/release.py` inside Docker `eda` after passing all gates (`DRC: 0 errors`, `0 unrouted`, `0 silk violations`, `0 planar anomalies`, `cad_audit.py: PASS`).

## 1. PCB + SMT Assembly (`board/`)
- **JLCPCB:** Upload **`board/safebridge_gerbers.zip`** (**4 layers, `1.6 mm`, FR4, ENIG, Green Soldermask, White Silkscreen**), enable **Both Sides (Standard PCBA)**, and upload **`board/safebridge_bom_jlc.csv`** + **`board/safebridge_cpl_jlc.csv`** (**193 SMT parts across 64 unique LCSC lines**). Inspect JLCPCB's 3D Viewer for Pin-1 of `U6`, `U10`, `K1–K3`, `J2`, `LED1–LED2`, and `D1–D17`.
- **EU / Global Fabs (AISLER, Eurocircuits, PCBWay):** Upload **`board/safebridge_odb.zip`** (or `board/safebridge_gerbers.zip`) together with generic **`board/safebridge_bom.csv`** and KiCad-format **`board/safebridge_cpl.csv`**.

## 2. Mandatory Parts Ordered Elsewhere (`order_elsewhere.csv`, `assembly_parts.csv` & `board/safebridge_hand_fit.csv`)
Both **`U1` (`STM32H723VGT6`, `C730142`; `DS13313` pin-identical drop-in for `STM32H733VGT6` `C730160`)** and **`U2` (`ESP32-S3-MINI-1-N8`, `C2913206`; pin-identical `-N4R2` PSRAM alt `C3013941`)** are included directly in JLCPCB's SMT BOM/CPL. Only the hand-fitted THT connector and enclosure hardware are ordered separately:
- **`J1` (`OBD-M-PCB-16P`):** 16-pin SAE J1962 male OBD-II connector (hand-soldered THT).
- **4× `M2.5 × 14 mm` screws:** Fasten `bottom_shell` through PCB `MH1–MH4` into `top_shell` blind bosses.

## 3. Direct USB-C Zero-App Web-UI, 1-Cable Flashing & Wired Pass-Through (`U15` `FSUSB42MUX`, `C11355`)
- **`USB_MUX_SEL = 0` (Default via `R47` `100 kΩ` pull-down):** `J2` USB-C routes directly to **`U2` (`ESP32-S3-MINI-1` native USB OTG + USB-Serial/JTAG Pin 23 `IO19/D-`, Pin 24 `IO20/D+`)** — serves the unified Zero-App Web-UI directly over USB `CDC-NCM` (`192.168.7.1`, Wi-Fi radio OFF, **zero Web-UI load on STM32**) and handles 1-cable blank flashing + ST AN2606 flashing of `U1` over `USART1` (`PA9`/`PA10`).
- **`USB_MUX_SEL = 1` (Driven by `U1` `PE1`):** `J2` USB-C switches directly to **`U1` (`STM32H723`/`H733` `PA11`/`PA12`)** for deterministic wired J2534 / D-PDU / DoIP pass-through (`U2` powered completely OFF at `0 µA` via `Q3`).
- **`J3` Tag-Connect `TC2030-IDC-NL`:** 6-pin bare-pad SWD (`VTREF`, `SWDIO`, `NRST`, `SWCLK`, `GND`, `SWO`) for bench bring-up & debugger recovery.

## 4. Enclosure 3D Print (`enclosure/` — STEP + STL, 3-Part Wide-Top Exo-Visor)
- Print **`enclosure/bottom_shell.stl`** / **`.step`** (**Night Graphite** PA12-FR / PETG-CF), **`enclosure/top_shell.stl`** / **`.step`** (**Matte White** optical core with `0.45 mm` zero-epoxy RGB diffuser skin), and **`enclosure/orange_visor.stl`** / **`.step`** (**Signal Orange `#F05A1A`** thin `1.05 mm` glued U-Visor; run `mechanical/cad/enclosure.py --unbranded` for LEG-7 unbranded commercial EVT prints) — **`88.9 × 46.8 × 21.4 mm`** assembled envelope (`66.0 × 41.0 mm` PCB) with 360° `OBD2-Shop 110169` corpus crevice lock (`1.70 mm` groove).
- Inspect exploded assembly stackup in **`enclosure/exploded_view.step`** (plus `enclosure/j1962_plug.step` reference OBD2-Shop 110169 wide-top corpus).
- Full per-unit hand-fit, fastener, adhesive, cable, and print checklist: **`assembly_parts.csv`**.
