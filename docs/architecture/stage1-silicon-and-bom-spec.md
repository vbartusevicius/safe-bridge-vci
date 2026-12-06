# Stage-1 Silicon Selection, Live-Vetted BOM & Budgets (Rev A)

**Date:** 2026-12-05
**Product:** `SafeBridge VCI` (Direct-Plug J1962 OBD-II VCI with Recessed USB-C + Wi-Fi/BLE)
**Scope:** Locked Rev A critical silicon, verified live distributor stock & pricing (Dec 2026), dual-sourcing, J1962 pin-mux topology, EV sleep budget (`< 0.5 mA`), thermal envelope, and direct-plug mechanical envelope.

---

## 1. Live-Vetted Critical BOM (Checked 2026-12-05)

*All prices verified from distributor pages on 2026-12-05 unless explicitly marked `(est.)`. USD converted to EUR at `0.92 EUR/USD (est.)` in `product/economics.yaml`.*

| Subsystem | Ref | Primary MPN | Mfr | Package (Max H) | LCSC # / Class | Live Stock & Price (Source, Dec 2026) | Dual Source / Pin-Compatible Alt | Key Engineering Rationale |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **RT Protocol MCU** | U1 | **`STM32H723VGT6`** | ST | LQFP-100 14×14 mm (`1.6 mm`) | `C730142` (Ext) | **2,603** @ LCSC: $13.43 (1+) / **$10.62** (90+) (`lcsc.com`) | `STM32H735VGT6` (`C730166`, exact same LQFP-100 pinout, adds HW AES/HASH); `STM32H743VIT6TR` (`C5271084`, 809 in stock, $8.13 @ 100) | 550 MHz Cortex-M7, 1 MB ECC Flash, 564 KB ECC SRAM, **3× native FDCAN**, **10/100 RMII Ethernet**, USB OTG, 2× OSPI, 16-bit ADC; runs DoIP TLS 1.3 in `<8 ms` |
| **Wi-Fi 6 / BLE 5.3** | U2 | **`ESP32-C6-MINI-1-N4`** | Espressif | SMD-53 13.2×16.6 mm (`2.4 mm`) | `C5736265` (Ext, Std PCBA) | **2,669** @ LCSC: $4.04 (1+) / **$2.80** (650+) (`lcsc.com`, `jlcpcb.com`) | `ESP32-S3-MINI-1-N8` (`C2913206`, 9,059 @ LCSC, CE RED `0370-RED-4972`) | Pre-certified **CE RED `SN23C0148`** & **FCC `2AC7Z-ESPC6MINI1`**; load-switched to `0 µA` during USB-C flashing & EV sleep |
| **CAN-FD SIC (×3)** | U3–U5 | **`TJA1462AT/0Z`** | NXP | SOIC-8 (`1.75 mm`) | `C3234095` (Ext) | **29,916** @ Mouser (€0.699 @ 100); **2,601** @ DigiKey ($0.72 @ 500); **7,059** @ NXP (`mouser.fi`, `digikey.com`, `nxp.com`) | **TI `TCAN1462VDRQ1`** (SOIC-8, AEC-Q100) / `TCAN1462VDRBRQ1` (`C5215833`) | **ISO 11898-2:2024 CAN-FD SIC up to 8 Mbps**, AEC-Q100, ±40 V bus fault, **2 µA standby**, eliminates star-bus ringing on MY2025–2027+ cars; drop-in footprint path to CAN XL SIC |
| **DoIP Ethernet PHY** | U6 | **`LAN8742AI-CZ-TR`** | Microchip | VQFN-24 4×4 mm (`0.9 mm`) | `C621425` (Ext) | **7,362** @ LCSC ($0.82 @ 500); **65,907** @ DigiKey; **3,346** @ Newark (`lcsc.com`, `digikey.com`) | `KSZ8081RNAIA-TR` (`C145623`, 2,566 @ LCSC, 57,317 @ DigiKey) | Industrial **`-40°C to +85°C`** (rejected commercial `LAN8742A-CZ`), RMII, Auto-MDIX, flexPWR sleep |
| **DoIP Magnetics** | T1 | **`HX1188FNL` / `H1102NL`** | Pulse / HanRun | SOIC-16 (`5.6 mm`) | Verify in Stage-1 CAD/EDA | ~$0.45–$0.85 @ 500 (est.) | Multiple pin-compatible 100BASE-TX 1:1 1500 Vrms transformers | Provides mandatory **1500 Vrms galvanic isolation** on 100BASE-TX DoIP pairs |
| **OBD Pin-Mux Relays (×3)** | K1–K3 | **`G6K-2F-Y DC5`** | Omron | SMD-8 10.0×6.5 mm (`5.2 mm`) | `C2982926` (Ext) | **23,021** @ LCSC: $1.18 (1+) / **$0.72** (500+) (`lcsc.com`) | Panasonic `TX2SA-5V` (`C2981427`, 6,616 @ DigiKey) — note larger footprint | Ultra-low capacitance (`<1 pF`) preserves 100BASE-TX DoIP eye diagram while surviving ±40 V automotive shorts; NC defaults draw `0 mA` for CAN/SW-CAN |
| **K-Line & L-Line (×2)** | U7–U8 | **`TJA1027T/20/1J`** | NXP | SOIC-8 (`1.75 mm`) | `C194371` (Ext) | **61,462** @ LCSC: $0.62 (1+) / **$0.33** (500+); **24,118** @ NXP (`lcsc.com`, `nxp.com`) | **TI `TLIN1027DRQ1`** (`C2870086`, AEC-Q100, 307 @ LCSC) | Replaces obsolete `L9637D`; **NO TXD Dominant Timeout** so ISO 9141-2 & KWP2000 5-baud init (200 ms bits) succeeds reliably |
| **GM SW-CAN (Pin 1)** | U9 | **`NCV7356D1R2G`** | onsemi | SOIC-8 (`1.75 mm`) | `C235992` (Ext) | **360** @ LCSC ($1.24 @ 500); **4,964** @ Newark ($1.38 @ 500) (`lcsc.com`, `newark.com`) | `NCV7356D2R2G` (onsemi Active); Melexis `TH8056` | Full GMLAN 33.3 kbps normal + 83.3 kbps high-speed download + HV wake-up |
| **Snapshot Vault Flash** | U10 | **`W25Q128JVSIQ`** | Winbond | SOIC-8 208mil (`2.16 mm`) | **`C97521` (BASIC!)** | **63,254** @ LCSC ($1.78 @ 100); **59,212** @ DigiKey (`nexteverything.io`, Oct 2026) | `W25Q256JVEIQ` (`C2682312`, WSON-8) / GigaDevice `GD25Q128` | **JLCPCB Basic Part ($0 feeder fee)**; 16 MB QSPI NOR, 1 µA standby, stores hundreds of SHA-256 verified pre-write ECU snapshots |
| **60 V Automotive Buck** | U11 | **`TPS54360BDDAR`** | TI | HSOIC-8-EP (`1.7 mm`) | `C524806` (Ext) | **7,133** @ LCSC: $0.74 (1+) / **$0.44** (500+) (`lcsc.com`) | **TI `TPS54260DGQR`** (`C51800`, 3.5–60 V, 2.5 A); `LM5164DDAR` (`C477928`, 100 V 1 A) | Genuine TI (rejected clone); 4.5–60 V input (12 V & 24 V trucks), 3.5 A, **2 µA shutdown Iq**, `-40°C to +150°C` TJ |
| **Always-On Sleep LDO** | U12 | **`TPS7A1633` / `MCP1703A-3302E`** | TI / Microchip | SOT-223 / MSOP-8 | Verify in Stage-1 EDA | ~$0.45–$0.90 @ 500 (est.) | Wide-Vin (up to 60 V) ultra-low-Iq (`<5 µA`) 3.3 V LDO | Keeps STM32H7 RTC/wake domain alive while `TPS54360B` is shut down (`<0.15 mA` total EV sleep) |
| **Load-Dump TVS** | D1 | **`SM8S24A`** | Vishay / Littelfuse / BORN | DO-218AB (`4.8 mm`) | `C151945` / `C2940162` (Ext) | **176+** @ LCSC ($1.49 @ 10+); Mouser/DigiKey Vishay `SM8S24AHE3` (`lcsc.com`) | Littelfuse `SM8S24A` / Vishay `SM8S24AHE3` (AEC-Q101) | **6.6 kW 10/1000 µs**, 24 Vrwm / 38.9 Vcl, rated for **ISO 7637-2 Pulse 5a/5b** load dump on 12 V & 24 V vehicles |
| **J1962 16-Pin Male Plug** | J1 | **Right-Angle / PCB-Mount J1962 Male (Type A, gold contacts)** | Cactus `OBD-M-PCB` / OBD2-Shop `110169` / M4KEY | Custom TH / edge-straddle | Hand-fit / Custom | €1.80–€4.45 (qty-dependent; `obd2-shop.eu`, `m4key.com`, `cactus-elec.com`) | Multiple J1962 Type-A 12V/24V compatible OEM mold houses | Direct-plug mechanical anchor; load transferred via enclosure boss ribs, never solder joints alone |
| **Legacy J1850 PWM/VPW** | Q/U_J1850 | **Discrete Automotive MOSFET/BJT + `LM393` Comparator** | Generic / TI | SOT-23 + SOIC-8 | JLCPCB Basic parts | ~$0.60 total (est.) | Commodity multi-sourced discretes | Zero-royalty open-firmware J1850 PWM (Pins 2/10) & VPW (Pin 2) driven by STM32H7 hardware timers |

---

## 2. Resolved Stage-1 Architecture Trade-Offs

### A. Pin-Mux Relay Topology (3× Omron `G6K-2F-Y DC5`)
Using 3 miniature SMD DPDT signal relays (`10.0 × 6.5 × 5.2 mm` each) cleanly separates **100BASE-TX DoIP** from **CAN-FD / SW-CAN** with `< 1 pF` parasitic capacitance and zero semiconductor overvoltage vulnerability:

| Relay | J1962 Pins | NC Default (`0 mA` coil) | NO Energized (`~20 mA` coil) |
| :--- | :--- | :--- | :--- |
| **K1** | **Pin 3 & Pin 11** | CAN-FD SIC Ch2 (Ford MS-CAN / Vendor CAN) | **DoIP Option 1** Ethernet RX+/RX- (to `T1` magnetics) |
| **K2** | **Pin 1 & Pin 9** | Pin 1 → GM SW-CAN (`NCV7356`), Pin 9 → Vendor K-Line/CAN tap | **DoIP Option 2** Ethernet RX+/RX- (to `T1` magnetics) |
| **K3** | **Pin 12 & Pin 13** | CAN-FD SIC Ch3 (Vendor CAN + optional DNP 18 V FEPS tap on Pin 13) | **DoIP Option 1 & 2** Ethernet TX+/TX- (to `T1` magnetics) |

- **Automatic DoIP Option 1 vs Option 2 Detection:** STM32H7 measures **Pin 8-to-Pin 5 resistance** per ISO 13400-3 before energizing K1+K3 (Option 1) or K2+K3 (Option 2) and driving 5 V activation onto Pin 8.
- **Anti-Contention Interlock:** Firmware enforces mutual exclusion between K1 and K2 (`K1 & K2` never energized simultaneously).

### B. USB-C Isolation Decision (480 Mbps High-Speed vs. $14 Isolator Penalty)
- **Finding:** `ADuM3160` ($3.68 @ 1k) is limited to **12 Mbps USB Full-Speed** (bottlenecking 100 Mbps DoIP flashes), while 480 Mbps `ADuM3165` costs **$13.65–$16.87** at JLCPCB (~38% of entire PVT BOM!).
- **Decision:** Wire **native 480 Mbps USB-C High-Speed** (direct to STM32H7 USB OTG + `USBLC6-2SC6` ESD + common-mode choke + **strict ideal-diode power-OR isolation** so USB 5 V never back-feeds Pin 16 `VBAT`). DoIP Ethernet is **inherently 1500 Vrms isolated** via `T1` magnetics. Offer an optional external USB-HS isolator accessory for shops using ungrounded AC mains chargers.

### C. 18 V FEPS on Pin 13 (Pre-2011 Ford Flashing)
- **Decision:** Place a compact current-limited 18 V boost (`TPS61040` + opto-MOSFET gate) on the **NC side of K3 (Pin 13)** as a **Rev A build-option** so it has **zero capacitive loading** on the DoIP TX- differential pair and can be SPICE-validated before deciding whether to populate at PVT.

---

## 3. Power, EV Sleep & Thermal Budgets

| Operating State | Active Rails / Blocks | Est. Current @ 12.6 V | Power Dissipation | Compliance vs. Target |
| :--- | :--- | :--- | :--- | :--- |
| **EV Deep Sleep** (IGN off / 120 s bus idle) | `U12` Always-on LDO (`5 µA`) + `STM32H7` STOP/STANDBY (`35 µA`) + `TJA1462A` ×3 Standby (`6 µA`) + `TPS54360B` Shutdown (`2 µA`) + VBAT divider (`40 µA`, load-switched) + TVS leakage (`<50 µA`) | **`< 0.15 mA`** (est.) | `< 2 mW` | **PASS** (target `< 0.50 mA` — >10 years on a 45 Ah EV 12 V battery) |
| **Wireless Scan** (CAN-FD + Wi-Fi/BLE) | `STM32H7` + `ESP32-C6` TX/RX + 1× CAN-FD + LEDs | `~140–220 mA` (est.) | `~1.8–2.8 W` | Acceptable (`ΔT < 22°C` inside 68×46×26 mm shell) |
| **Wired J2534 DoIP Flash** (Worst-Case Continuous) | `STM32H7` 550 MHz + `LAN8742AI` + 2× `G6K-2F-Y` coils (`40 mA`) + `W25Q128` + USB-HS (`ESP32-C6` powered OFF = `0 mA`) | `~160–210 mA` (est.) | `~2.0–2.6 W` | **PASS** (`< 2.8 W` worst-case; requires 4-layer 2 oz/1 oz Cu thermal vias under `U11` & `U1`) |

---

## 4. Direct-Plug Mechanical Envelope (Stage-1 CAD Target)

- **Target Outer Housing Dimensions:** **`76 mm (L: 60 mm main body + 16 mm SAE J1962 shroud) × 46 mm (W) × 26 mm (H)`** — fits standard recessed passenger-car J1962 pockets while holding our full **4-layer PCB (`56.0 × 41.0 mm`, `1.8 mm` corner fillets)** with clean RF keepout for the `ESP32-C6-MINI-1` PCB antenna along the `+Y` edge away from vehicle sheet metal.
- **USB-C Placement:** Recessed on the rear face (with an angled chamfered bezel protecting the receptacle from accidental kicks), positioned opposite the `ESP32-C6` antenna corner.
- **PCB Retention & Strain Relief:** 6-DOF enclosure boss capture + 4× M2.5 self-tapping/heat-set inserts + internal ribs bracing the J1962 connector body directly against the PC/ABS UL94-V0 shell.
- **User Interface on Rear Face:** 3× recessed light-pipe status LEDs (**VBAT/Guard**, **Bus TX/RX**, **Armed/Write**), acoustic piezo vent slot, and recessed hardware Wake/Recovery button.
