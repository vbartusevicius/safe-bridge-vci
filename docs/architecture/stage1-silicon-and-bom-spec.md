# Stage-1 Silicon Selection, Locked Rev A BOM & Budgets

**Last Updated:** 2026-12-16 *(aligned with `hardware/product/spec.yaml` & `product/reviews/gate-stage2-2026-12-16-final.md`)*
**Product:** `SafeBridge VCI` (Direct-Plug J1962 OBD-II VCI with Flush USB-C + Wi-Fi 4 / BLE 5.0 + Native USB OTG)
**Scope:** Locked EVT Rev A critical silicon (`195` total PCB parts across `185` nets: `193` JLCPCB SMT parts / `64` unique LCSC lines incl. `U1` & `U2` + hand-fit `J1` & screws), dual-sourcing, J1962 pin-mux topology, EV sleep budget (`< 0.50 mA`), thermal envelope, and direct-plug mechanical envelope.

---

## 1. Locked EVT Rev A Critical BOM (Synced to `hardware/product/spec.yaml`)

*All stock/pricing snapshots checked during Dec 2026 Stage-2 gate review; audited landed COGS (`€184.00 @ 5u`, `€80.50 @ 50u`, `€50.50 @ 500u`) live in `product/economics.yaml`.*

| Subsystem | Ref | Locked Rev A MPN | Mfr | Package (Max H) | LCSC # / Assembly | Procurement & Dual Source (Dec 2026 Gate Review) | Key Engineering Rationale |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **RT Protocol MCU** | U1 | **`STM32H723VGT6`** *(PVT drop-in: `STM32H733VGT6`)* | ST | LQFP-100 14×14 mm (`1.60 mm`) | `C730142` (Ext) | LCSC `C730142` (`2,219+` in stock); pin-identical DS13313 crypto drop-in **`STM32H733VGT6`** (`C730160`) for PVT DoIP TLS 1.3 & EU CRA | 550 MHz Cortex-M7, 3× FDCAN, 10/100 RMII Ethernet, USB OTG FS, 16-bit ADC; DS13313 LDO-only LQFP-100 (80 I/Os) |
| **Wi-Fi 4 / BLE 5.0 + USB OTG** | U2 | **`ESP32-S3-MINI-1-N8`** | Espressif | SMD-65 LGA 15.4×20.5 mm (`2.40 mm`) | `C2913206` (Ext, Standard PCBA + X-ray) | LCSC `C2913206` (`7,420+` in stock); Mouser/DigiKey; PSRAM alt `ESP32-S3-MINI-1-N4R2` | Mandatory **8 MB Flash** + **native USB OTG** (`U15 SEL=0` direct Zero-App `CDC-NCM` Web-UI with zero STM32 load); pre-certified **CE RED** & **FCC `2AC7Z-ESP32S3MINI1`**; load-switched to `0 µA` in wired flash & EV sleep |
| **CAN-FD SIC (×3)** | U3–U5 | **`TJA1462AT/0Z`** | NXP | SOIC-8 (`1.75 mm`) | `C3234095` (Ext) | Mouser `771-TJA1462AT/0Z`; TI **`TCAN1462VDRQ1`** alt; future pin-for-pin drop-in NXP `TJA1482` (20 Mbps CAN SIC XL) | **ISO 11898-2:2024 CAN-FD SIC up to 8 Mbps**, AEC-Q100, ±40 V bus fault, **2 µA standby**, eliminates star-bus ringing on MY2025–2030+ cars |
| **DoIP Ethernet PHY** | U6 | **`LAN8742AI-CZ-TR`** | Microchip | VQFN-24 4×4 mm (`0.90 mm`) | `C621425` (Ext) | LCSC `C621425` (7k+); DigiKey `LAN8742AI-CZ-CT-ND`; alt **`KSZ8081RNAIA-TR`** (`C145623`) | Industrial **`-40°C to +85°C`**, RMII (`nINTSEL=0` → `50 MHz` `REFCLKO` to `PA1`), Auto-MDIX, flexPWR sleep |
| **DoIP Magnetics** | T1 | **`HX1188NLT`** | Pulse | SOIC-16W (`5.97 mm`) | `C9363` (Ext) | LCSC `C9363` (56k+); alt `HX1188NL` (`C6176011`) / HanRun `H1102NLT` (`C18584`) | Mandatory **1650 Vrms galvanic isolation** on 100BASE-TX DoIP pairs (`-40..+85 °C`) |
| **OBD Pin-Mux Relays (×3)** | K1–K3 | **`G6K-2F-Y DC5`** | Omron | SMD-8 10.0×6.5 mm (`5.20 mm`) | `C2982926` (Ext) | LCSC `C2982926` (23k+); Mouser `653-G6K-2F-Y-DC5`; DigiKey `Z2673CT-ND` | `<1 pF` contact capacitance preserves DoIP eye diagram while surviving automotive bus shorts; NC defaults draw `0 mA` for CAN/SW-CAN |
| **K-Line & L-Line (×2)** | U7–U8 | **`TJA1027T/20/1J`** | NXP | SOIC-8 (`1.75 mm`) | `C194371` (Ext) | LCSC `C194371` (61k+); alt TI **`TLIN1027DRQ1`** (`C2870086`, AEC-Q100) | Replaces obsolete `L9637D`; **NO TXD Dominant Timeout** so ISO 9141-2 & KWP2000 5-baud init (200 ms bits) succeeds reliably |
| **GM SW-CAN (Pin 1)** | U9 | **`NCV7356D1R2G`** | onsemi | SOIC-8 (`1.75 mm`) | `C235992` (Ext) | LCSC `C235992` (360); Newark `79Y9437`; PVT dual-source **`NCV7356D2R2G`** | Full GMLAN 33.3 kbps normal + 83.3 kbps high-speed download + HV wake-up |
| **Snapshot Vault Flash** | U10 | **`W25Q128JVSIQ`** | Winbond | SOIC-8-208mil (`2.16 mm`) | **`C97521` (BASIC)** | LCSC `C97521` (89k+); DigiKey `W25Q128JVSIQ-ND`; alt `GD25Q128ESIG` | **16 MB (128 Mbit) SPI4 NOR Flash**, **JLCPCB Basic ($0 feeder fee)**, 1 µA standby, holds hundreds of pre-write SHA-256/CRC-32 ECU snapshots |
| **60 V Automotive Buck** | U11 | **`TPS54360BDDAR`** | TI | HSOIC-8-EP (`1.70 mm`) | `C524806` (Ext) | LCSC `C524806` (7k+); alt TI `TPS54260DGQR` (`C51800`) | 4.5–60 V input (12 V & 24 V trucks), 3.5 A, **2 µA shutdown Iq**, `-40°C to +150°C` TJ |
| **Always-On Sleep LDO** | U12 | **`TPS7A1633DGNR`** | TI | MSOP-8-EP (`1.10 mm`) | `C181239` (Ext) | LCSC `C181239`; Mouser `595-TPS7A1633DGNR`; DigiKey `296-37846-1-ND` | 60 V wide-Vin ultra-low-Iq (`5 µA`) 3.3 V LDO keeping `U1` wake domain alive while `U11` buck is off |
| **FDCAN3 / SW-CAN Switch** | U13 | **`TS3A24159DRCR`** | TI | VSON-10 3×3 mm (`1.00 mm`) | `C471870` (Ext) | LCSC `C471870` (2.3k+); alt `TS3A24159DGSR` (`C129329`) | Dual SPDT 2:1 digital bus switch multiplexing `FDCAN3` TX/RX cleanly between CAN-FD Ch3 (`U5`) and GM SW-CAN (`U9`) |
| **Load-Dump TVS** | D1 | **`5.0SMDJ24CA`** | DOWO / Littelfuse | SMC / DO-214AB (`2.62 mm`) | `C284111` (Ext) | LCSC `C284111` (4,595 in stock @ $0.40); alts Littelfuse `C3720939` / PAKER `C3012614` | **Bidirectional 5.0 kW / 129 A** (±24 Vrwm / 38.9 Vcl, 5 µA) — backed by upstream 1.5 A PTC `F1`; survives `-24 V` reverse battery, 24 V trucks & ISO 7637-2 Pulse 5b in compact `7.1 × 6.2 mm` SMC |
| **Reverse-Polarity FET** | Q1 | **`SP60P11P8`** | Siliup | SOIC-8 / SOP-8L (`1.75 mm`) | `C41355205` (Ext) | LCSC `C41355205` (792+); PVT dual-source `SQJ461EP-T1_GE3` / `FDS6679AZ` | `-60 V`, `-12 A`, `11.5 mΩ` P-MOSFET providing low-drop reverse-polarity protection on `VBAT` |
| **J1962 16-Pin Male Plug** | J1 | **`OBD-M-PCB-16P`** | Cactus / OBD2-Shop | THT edge-straddle (`17.5 mm`) | `HAND_FIT` (THT) | OBD2-Shop `110169` / Cactus `OBD-M-PCB-16P` / M4KEY `J1962-M-90` | Direct-plug mechanical anchor with early-make GND pins 4/5; load transferred via shell ribs |
| **Flush USB-C Receptacle** | J2 | **`TYPE-C-31-M-12`** | HRO | SMD 16-pin (`3.26 mm`) | **`C165948` (BASIC)** | LCSC `C165948`; alt GCT `USB4105-GF-A` / Molex `2169900001` | Flush-mounted on `+X` rear edge with `USBLC6-2SC6` ESD and anti-backfeed power-OR |
| **Legacy J1850** | Q9–Q10, Q18–Q21, DZ4–DZ5 | **Active Discrete VPW (~7.5 V) + PWM (~4.6 V / 0.1 V)** | Changjiang / AOS / BORN | SOT-23 + SOD-123 | Basic (`C2145`/`C15127`/`C8598`) + `C2123`/`C431496` | Commodity multi-sourced discretes | Full active SAE J1850 VPW & PWM TX/RX driven by `U1` (`PE9`/`PE11`/`PE12`/`PD11`), `0 nA` EV sleep via high-side `Q19` `SI2309` |

---

## 2. Resolved Rev A Architecture Trade-Offs

### A. Pin-Mux Relay Topology (3× Omron `G6K-2F-Y DC5`)
Using 3 miniature SMD DPDT signal relays (`10.0 × 6.5 × 5.2 mm` each) cleanly separates **100BASE-TX DoIP** from **CAN-FD / SW-CAN** with `< 1 pF` parasitic capacitance and zero semiconductor overvoltage vulnerability:

| Relay | J1962 Pins | NC Default (`0 mA` coil) | NO Energized (`~20 mA` coil) |
| :--- | :--- | :--- | :--- |
| **K1** | **Pin 3 & Pin 11** | CAN-FD SIC Ch2 (Ford MS-CAN / Vendor CAN) | **DoIP Option 1** Ethernet RX+/RX- (to `T1` magnetics) |
| **K2** | **Pin 1 & Pin 9** | Pin 1 → GM SW-CAN (`NCV7356`), Pin 9 → Vendor tap | **DoIP Option 2** Ethernet RX+/RX- (to `T1` magnetics) |
| **K3** | **Pin 12 & Pin 13** | CAN-FD SIC Ch3 (Vendor CAN) | **DoIP Option 1 & 2** Ethernet TX+/TX- (to `T1` magnetics) |

- **Automatic DoIP Option 1 vs Option 2 Detection:** `U1` measures **Pin 8-to-Pin 5 resistance** (`PA4`) per ISO 13400-3 before energizing K1+K3 (Option 1) or K2+K3 (Option 2) and driving 5 V activation onto Pin 8 via `Q11`/`Q7`.
- **Anti-Contention Interlock:** Firmware (`RelayPinMux`) enforces strict mutual exclusion between K1 and K2 (`K1 & K2` never energized simultaneously).

### B. USB-C Isolation & PHY Decision
- **Finding:** External 480 Mbps `ADuM3165` USB isolators cost `$13.65–$16.87` (~30% of PVT BOM).
- **Rev A Decision:** Wire `J2` directly to `U1` embedded **USB OTG Full-Speed (`PA11`/`PA12`)** with `USBLC6-2SC6` ESD protection + **strict power-OR isolation** so USB 5 V never back-feeds Pin 16 `VBAT` (`< 0.1 V` verified in `ngspice`). DoIP Ethernet is **inherently 1650 Vrms isolated** via `T1` (`HX1188NLT`). Offer an optional external USB isolator accessory for shops using ungrounded mains battery chargers.

### C. Legacy J1850 & 18 V FEPS (Rev A Scope)
- **Rev A Decision:** Keep K3 NC cleanly routed to CAN-FD Ch3 without an active 18 V FEPS boost stage on EVT Rev A (zero parasitic loading on DoIP TX-), and implement **full active SAE J1850 VPW (`~7.5 V`) & PWM (`~4.6 V / 0.1 V`) TX + `10 kΩ / 22 kΩ` clamped RX** via `Q9/Q10/Q18–Q21` (`PD11` repurposed to `J1850_TX_VPW`, `0 nA` EV sleep).

---

## 3. Power, EV Sleep & Thermal Budgets

| Operating State | Active Rails / Blocks | Est. Current @ 12.6 V | Power Dissipation | Compliance vs. Target |
| :--- | :--- | :--- | :--- | :--- |
| **EV Deep Sleep** (IGN off / bus idle) | `U12` Always-on LDO (`5 µA`) + `STM32H723/H733` STOP/STANDBY (`35 µA`) + `TJA1462A` ×3 Standby (`6 µA`) + `TPS54360B` Shutdown (`2 µA`) + high-side switched VBAT divider & J1850 (`0 µA` off) + TVS leakage | **`< 0.20 mA`** design target (`< 0.50 mA` hard limit, **to be proven on EVT bench**) | `< 2.5 mW` | **Target PASS** (Stage-2 `bench/results/` gate) |
| **Wireless Scan** (CAN-FD + Wi-Fi/BLE) | `STM32H723/H733` + `ESP32-S3-MINI-1-N8` + 1× CAN-FD + RGB LEDs | `~140–220 mA` (est.) | `~1.8–2.8 W` | Acceptable (`ΔT < 22 °C` est. inside 88.9×46.8×21.4 mm shell) |
| **Wired J2534 DoIP Flash** (Worst-Case Continuous) | `STM32H723/H733` 550 MHz + `LAN8742AI` + 2× `G6K-2F-Y` coils (`40 mA`) + `W25Q128` + USB (`ESP32-S3` powered OFF = `0 µA`) | `~160–210 mA` (est.) | `~2.0–2.6 W` | **Target PASS** (`< 2.8 W` worst-case; verify thermal rise on EVT bench) |

---

## 4. Direct-Plug Mechanical Envelope (Locked Rev A CAD)

- **Outer Housing Dimensions:** **`88.9 mm (L: 72.7 mm main body + 16.2 mm SAE J1962 wide-top snout) × 46.8 mm (W) × 21.4 mm (H)`** — 3-part Wide-Top Exo-Visor (`Night Graphite` lower chassis + `Matte White` flush optical core + `1.05 mm` glued `Signal Orange #F05A1A` U-Visor), housing the **4-layer FR4 PCB (`66.0 × 41.0 × 1.6 mm`, `1.8 mm` corner fillets, `0805` Basic passives)** with clean RF keepout for the `ESP32-S3-MINI-1` PCB antenna along the `+Y` edge away from vehicle sheet metal.
- **USB-C Placement:** Flush rounded pill/stadium cutout (`10.0 × 4.0 mm` with `0.65 mm` blind-mate bevel) on the `+X` rear wall aligned 1:1 with overhanging `J2` (`TYPE-C-31-M-12`), allowing short-barrel USB-C cables to mate cleanly.
- **PCB Retention & 360° J1962 Corpus Capture:** 6-DOF boss capture (`4× M2.5` screws entering `bottom_shell` counterbores through PCB `MH1–MH4` into `top_shell` blind bosses) + **`1.56 mm` 360° enclosure collar clamping directly into `OBD2-Shop 110169`'s `1.70 mm` corpus retention crevice** (`34.0 × 14.5 mm` floor, `2.60 mm` rear flange) so 100% of plug/unplug loads transfer into the corpus with zero load on solder pins.
- **Enclosed User Interface on Flush Matte White Top (`+Z = 21.40 mm`):**
  - **2× addressable RGB status LEDs (`LED1`, `LED2` — `SK6805-EC20`)** behind Matte White cylindrical light-baffle tubes terminating at a **`0.45 mm` sealed white shine-through diffuser skin** (true-color RGB, zero epoxy, zero dust openings).
  - **1× recessed tactile Wake/Recovery button (`SW1`)** actuated via an integrated C-shaped living-hinge cantilever spring tab (`0.80 mm` flexure, `<= 2.5%` peak strain, `0.5 mm` anti-snag recess).
  - **1× 4 kHz piezo buzzer (`BZ1`)** beneath a sealed internal `1.0 mm` blind acoustic diaphragm (zero dust/moisture slots).
