# SafeBridge VCI — EVT Rev A Manufacturing Release Pack

Generated automatically by `hardware/eda/release.py` inside Docker `eda` after passing all gates (`DRC: 0 errors`, `0 unrouted`, `0 silk violations`, `0 planar anomalies`, `cad_audit.py: PASS`).

## 1. PCB + SMT Assembly (`board/`)
- **JLCPCB:** Upload **`board/safebridge_gerbers.zip`** (**4 layers, `1.6 mm`, FR4, ENIG, Green Soldermask, White Silkscreen**), enable **Both Sides (Standard PCBA)**, and upload **`board/safebridge_bom_jlc.csv`** + **`board/safebridge_cpl_jlc.csv`** (**134 SMT parts across 53 unique LCSC lines**). Inspect JLCPCB's 3D Viewer for Pin-1 of `U6`, `U10`, `K1–K3`, `J2`, `LED1–LED2`, and `D1–D17`.
- **EU / Global Fabs (AISLER, Eurocircuits, PCBWay):** Upload **`board/safebridge_odb.zip`** (or `board/safebridge_gerbers.zip`) together with generic **`board/safebridge_bom.csv`** and KiCad-format **`board/safebridge_cpl.csv`**.

## 2. Mandatory Parts Ordered Elsewhere (`order_elsewhere.csv`, `assembly_parts.csv` & `board/safebridge_hand_fit.csv`)
These mandatory parts are **excluded from JLCPCB's BOM/CPL** (not stocked on LCSC) and must be ordered via `order_elsewhere.csv` (consigned to JLCPCB or hand-soldered/reflowed after PCBA delivery):
- **`U1` (`STM32H735VGT6`):** Mandatory 550 MHz Cortex-M7 + HW Crypto MCU (RS Components `2102687` / Mouser `511-STM32H735VGT6` / Digi-Key `497-STM32H735VGT6-ND`; pin-compatible crypto alt `STM32H733VGT6`).
- **`U2` (`ESP32-C6-MINI-1-N8`):** Mandatory 8 MB Flash Wi-Fi 6 / BLE 5.3 Web-UI & OTA Host (Mouser `492-ESP32-C6-MINI-1-N8` / Digi-Key `1965-ESP32-C6-MINI-1-N8-ND`; pin/8 MB-identical `-40..+105 °C` alt `ESP32-C6-MINI-1-H8`).
- **`J1` (`OBD-M-PCB-16P`):** 16-pin SAE J1962 male OBD-II connector (hand-soldered THT).
- **4× `M2.5 × 14 mm` screws:** Fasten `bottom_shell` through PCB `MH1–MH4` into `top_shell` blind bosses.

## 3. 1-Cable USB-C Flashing & Wired Pass-Through (`U15` `FSUSB42MUX`, `C11355`)
No external debug cables or pogo tools are required for bring-up:
- **`USB_MUX_SEL = 0` (Default on blank/reset `U1` via `R47` `100 kΩ` pull-down):** `J2` USB-C routes directly to **`U2` (`ESP32-C6-MINI-1` native USB-Serial/JTAG Pin 17 `IO12/D-`, Pin 18 `IO13/D+`)** — plug in USB-C and flash blank `U2` with `idf.py flash` / `esptool.py`, then let `U2` flash `U1` (`STM32H735`) via ST AN2606 over `USART1` (`PA9`/`PA10`).
- **`USB_MUX_SEL = 1` (Driven by `U1` `PE1`):** `J2` USB-C switches directly to **`U1` (`STM32H735` `PA11`/`PA12`)** for deterministic wired J2534 / D-PDU / DoIP pass-through (`U2` can be powered OFF at `0 µA`).
- **Recovery back to `U2`:** Hold `SW1` on USB-C plug-in (or command `U1` to pull `PE1 = LOW`) to switch USB-C back to `U2`.

## 4. Enclosure 3D Print (`enclosure/` — STEP + STL, 3-Part Wide-Top Exo-Visor)
- Print **`enclosure/bottom_shell.stl`** / **`.step`** (**Night Graphite** PA12-FR / PETG-CF), **`enclosure/top_shell.stl`** / **`.step`** (**Matte White** optical core with `0.45 mm` zero-epoxy RGB diffuser skin), and **`enclosure/orange_visor.stl`** / **`.step`** (**Signal Orange `#F05A1A`** thin `1.05 mm` glued U-Visor; run `mechanical/cad/enclosure.py --unbranded` for LEG-7 unbranded commercial EVT prints) — ultra-slim **`78.9 × 46.8 × 21.4 mm`** assembled envelope with 360° `OBD2-Shop 110169` corpus crevice lock (`1.70 mm` groove).
- Inspect exploded assembly stackup in **`enclosure/exploded_view.step`** (plus `enclosure/j1962_plug.step` reference OBD2-Shop 110169 wide-top corpus).
- Full per-unit hand-fit, fastener, adhesive, cable, and print checklist: **`assembly_parts.csv`**.
