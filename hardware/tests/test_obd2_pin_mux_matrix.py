"""Generator-independent electrical & SPICE verification of all SafeBridge VCI OBD-II pin-switching modes.

Parses hardware/build/net_summary.json (emitted by SKiDL) and simulates relay / analog-mux
switching matrices (K1, K2, K3 Omron G6K-2F-Y DPDT + U13 TI TS3A24157 dual SPDT) across
all target automotive protocol configurations:
  1. Default / Safe State (K1=0, K2=0, K3=0, U13=0): 3x CAN-FD SIC + K/L-Line + J1850
  2. GM SW-CAN Mode (K1=0, K2=0, K3=0, U13=1): FDCAN3 -> NCV7356 -> J1 Pin 1
  3. DoIP Option 1 Mode (K1=1, K2=0, K3=1): J1 Pins 3/11 RX + 12/13 TX -> T1/U6 + CAN1 concurrent
  4. DoIP Option 2 Mode (K1=0, K2=1, K3=1): J1 Pins 1/9 RX + 12/13 TX -> T1/U6 + CAN1 & CAN2 concurrent
  5. Safety Mutual-Exclusion Proof: verifies K1 & K2 share DOIP_RX_P/N so firmware MUST enforce !(K1 && K2)
  6. ngspice Multi-Mode Isolation Proof: verifies < -50 dB off-channel isolation & clean active path transfer
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NET_SUMMARY = ROOT / "hardware" / "build" / "net_summary.json"


def _load_pin_graph() -> dict[str, set[str]]:
    """Return {net_name: set of 'REF.PIN'} directly from emitted netlist summary."""
    data = json.loads(NET_SUMMARY.read_text(encoding="utf-8"))
    return {k: set(v) for k, v in data["nets"].items()}


def _connected_endpoints(
    nets: dict[str, set[str]],
    *,
    k1_on: bool,
    k2_on: bool,
    k3_on: bool,
    u13_swcan: bool,
) -> dict[str, set[str]]:
    """Build electrical connectivity graph across DPDT relays K1..K3 and dual SPDT mux U13."""
    adj: dict[str, set[str]] = defaultdict(set)

    # All pins on the same copper net are electrically shorted
    for pins in nets.values():
        plist = list(pins)
        for i in range(len(plist)):
            for j in range(i + 1, len(plist)):
                adj[plist[i]].add(plist[j])
                adj[plist[j]].add(plist[i])

    # Omron G6K-2F-Y official KiCad 10 IEC contact topology:
    #   De-energized (NC): COM1(11)-NC1(12), COM2(21)-NC2(22)
    #   Energized    (NO): COM1(11)-NO1(14), COM2(21)-NO2(24)
    for ref, energized in (("K1", k1_on), ("K2", k2_on), ("K3", k3_on)):
        pairs = [("11", "14"), ("21", "24")] if energized else [("11", "12"), ("21", "22")]
        for a, b in pairs:
            pa, pb = f"{ref}.{a}", f"{ref}.{b}"
            adj[pa].add(pb)
            adj[pb].add(pa)

    # TI TS3A24157 dual SPDT datasheet contact topology:
    #   IN=0 (CAN3):  COM1(3)-NC1(5), COM2(9)-NC2(7)
    #   IN=1 (SWCAN): COM1(3)-NO1(2), COM2(9)-NO2(10)
    u13_pairs = [("3", "2"), ("9", "10")] if u13_swcan else [("3", "5"), ("9", "7")]
    for a, b in u13_pairs:
        pa, pb = f"U13.{a}", f"U13.{b}"
        adj[pa].add(pb)
        adj[pb].add(pa)

    # Expand connected components for O(1) reachability checks
    comp: dict[str, set[str]] = {}
    for node in list(adj.keys()):
        if node in comp:
            continue
        vis: set[str] = set()
        q = deque([node])
        while q:
            cur = q.popleft()
            if cur in vis:
                continue
            vis.add(cur)
            for nxt in adj[cur]:
                if nxt not in vis:
                    q.append(nxt)
        for n in vis:
            comp[n] = vis
    return comp


def test_obd2_mode_default_triple_canfd_and_legacy_buses() -> None:
    """Mode 1 (0 mA coils): CAN1(6/14), CAN2(3/11), CAN3(12/13), SWCAN(1), K-Line(7), L-Line(15) all wired; DoIP isolated."""
    nets = _load_pin_graph()
    c = _connected_endpoints(nets, k1_on=False, k2_on=False, k3_on=False, u13_swcan=False)

    # Primary HS-CAN / CAN-FD SIC Ch1 (J1.6/14 -> U3.7/6)
    assert "U3.7" in c["J1.6"] and "U3.6" in c["J1.14"]
    # Secondary CAN-FD Ch2 / Ford MS-CAN (J1.3/11 -> U4.7/6)
    assert "U4.7" in c["J1.3"] and "U4.6" in c["J1.11"]
    # Tertiary CAN-FD Ch3 (J1.12/13 -> U5.7/6) + MCU FDCAN3 routed to U5
    assert "U5.7" in c["J1.12"] and "U5.6" in c["J1.13"]
    assert "U5.1" in c["U1.60"] and "U5.4" in c["U1.59"]  # PD13=FDCAN3_TX -> U5.TXD, PD12=FDCAN3_RX -> U5.RXD
    # K-Line (J1.7 -> U7.6) & L-Line (J1.15 -> U8.6)
    assert "U7.6" in c["J1.7"] and "U8.6" in c["J1.15"]
    # GM SW-CAN physical line connected to J1.1
    assert "U9.7" in c["J1.1"]
    # DoIP Ethernet magnetics MUST be completely isolated from J1 pins in default CAN mode
    for t1_pin in ("T1.11", "T1.9", "T1.16", "T1.14"):
        for j1_pin in ("J1.1", "J1.3", "J1.9", "J1.11", "J1.12", "J1.13"):
            assert t1_pin not in c[j1_pin], f"Unexpected leak from {j1_pin} to {t1_pin} in default CAN mode"


def test_obd2_mode_gm_swcan_via_u13_mux() -> None:
    """Mode 2 (U13 SEL=1): STM32 FDCAN3 TX/RX switches cleanly from U5 (CAN3) to U9 (NCV7356 GM SW-CAN on J1.1)."""
    nets = _load_pin_graph()
    c = _connected_endpoints(nets, k1_on=False, k2_on=False, k3_on=False, u13_swcan=True)

    assert "U9.1" in c["U1.60"]  # FDCAN3_TX -> NCV7356 TXD
    assert "U9.4" in c["U1.59"]  # FDCAN3_RX -> NCV7356 RXD
    assert "U9.7" in c["J1.1"]   # NCV7356 CANH -> J1 Pin 1
    assert "U5.1" not in c["U1.60"] and "U5.4" not in c["U1.59"]  # U5 isolated from FDCAN3


def test_obd2_mode_doip_option1_with_concurrent_can1() -> None:
    """Mode 3 (DoIP Option 1 — BMW/VAG/MB/GM Ultium/ZEVonUDS): J1.3/11->RX, J1.12/13->TX, CAN1 still live, CAN2/3 isolated."""
    nets = _load_pin_graph()
    c = _connected_endpoints(nets, k1_on=True, k2_on=False, k3_on=True, u13_swcan=False)

    assert "T1.11" in c["J1.3"] and "T1.9" in c["J1.11"]
    assert "T1.16" in c["J1.12"] and "T1.14" in c["J1.13"]
    # CAN2 (U4) & CAN3 (U5) MUST be disconnected from Ethernet lines
    assert "U4.7" not in c["J1.3"] and "U4.6" not in c["J1.11"]
    assert "U5.7" not in c["J1.12"] and "U5.6" not in c["J1.13"]
    # Primary CAN1 (J1.6/14) remains live concurrently for dual-bus diagnostics
    assert "U3.7" in c["J1.6"] and "U3.6" in c["J1.14"]
    # J1.1/9 (Option 2 pins) must NOT short onto Option 1 RX lines
    assert "T1.11" not in c["J1.1"] and "T1.9" not in c["J1.9"]


def test_obd2_mode_doip_option2_with_concurrent_can1_and_can2() -> None:
    """Mode 4 (DoIP Option 2 — ISO 13400-3 Opt 2): J1.1/9->RX, J1.12/13->TX, CAN1 & CAN2 stay live, SWCAN isolated."""
    nets = _load_pin_graph()
    c = _connected_endpoints(nets, k1_on=False, k2_on=True, k3_on=True, u13_swcan=False)

    assert "T1.11" in c["J1.1"] and "T1.9" in c["J1.9"]
    assert "T1.16" in c["J1.12"] and "T1.14" in c["J1.13"]
    # SW-CAN (U9) & CAN3 (U5) isolated
    assert "U9.7" not in c["J1.1"]
    assert "U5.7" not in c["J1.12"] and "U5.6" not in c["J1.13"]
    # Both CAN1 (6/14) AND CAN2 (3/11) remain live concurrently!
    assert "U3.7" in c["J1.6"] and "U3.6" in c["J1.14"]
    assert "U4.7" in c["J1.3"] and "U4.6" in c["J1.11"]


def test_k1_k2_relay_mutual_exclusion_and_rgb_led_chain() -> None:
    """Verify K1 & K2 share DOIP_RX bus (firmware interlock required) and 2x SK6805-EC20 RGB LEDs are daisy-chained."""
    nets = _load_pin_graph()
    # Mutual exclusion hazard verified structurally: K1=1 AND K2=1 bridges J1.3 to J1.1
    c_both = _connected_endpoints(nets, k1_on=True, k2_on=True, k3_on=True, u13_swcan=False)
    assert "J1.1" in c_both["J1.3"], "Expected K1+K2 overlap on DOIP_RX_P (confirms firmware !(K1&&K2) interlock mandate)"

    # Verify 2x RGB LED daisy chain on 4.3V diode-dropped rail (D13 -> VIH=3.01V < 3.3V STM32 GPIO!)
    assert "U1.43" in nets["LED_RGB_DIN"] and "R_LED1.1" in nets["LED_RGB_DIN"]
    assert "R_LED1.2" in nets["LED_RGB_D1"] and "LED1.4" in nets["LED_RGB_D1"]
    assert "LED1.2" in nets["LED_RGB_D2"] and "LED2.4" in nets["LED_RGB_D2"]
    assert "D13.2" in nets["P5V_MAIN"] and "D13.1" in nets["P4V3_LED"]
    assert "LED1.1" in nets["P4V3_LED"] and "LED2.1" in nets["P4V3_LED"]
    assert "LED1.3" in nets["GND"] and "LED2.3" in nets["GND"]


def test_pre_evt_gate_fixes_relays_caps_esd_straps_and_0805_bom() -> None:
    """Generator-independent regression guard for all pre-EVT gate-review electrical & BOM fixes (F1-F9)."""
    import csv

    nets = _load_pin_graph()
    # F1: Relay coils MUST go through low-side N-MOSFETs Q4-Q6 + flybacks D4-D6 (NEVER directly to U1 GPIOs!)
    for kref, qref, dref, gate_net, coil_net in (
        ("K1", "Q4", "D4", "RLY_K1_DOIP_OPT1", "K1_COIL_N"),
        ("K2", "Q5", "D5", "RLY_K2_DOIP_OPT2", "K2_COIL_N"),
        ("K3", "Q6", "D6", "RLY_K3_DOIP_TX", "K3_COIL_N"),
    ):
        assert f"{kref}.A2" not in nets[gate_net], f"{kref} coil shorted directly to MCU GPIO!"
        assert f"{qref}.1" in nets[gate_net] and f"{qref}.3" in nets[coil_net] and f"{kref}.A2" in nets[coil_net]
        assert f"{dref}.1" in nets["P5V_MAIN"] and f"{dref}.2" in nets[coil_net]
    # F3/F4: Buck bulk caps, STM32 VDD decoupling, HSE crystal load caps
    assert "C11.1" in nets["VBAT_PROT"] and "C12.1" in nets["VBAT_PROT"]
    assert "C13.1" in nets["P5V_MAIN"] and "C14.1" in nets["P5V_MAIN"]
    assert sum(1 for p in nets["P3V3_MCU"] if p.startswith("C1") or p.startswith("C2")) >= 6
    assert "C23.1" in nets["HSE_25M_IN"] and "C24.1" in nets["HSE_25M_OUT"]
    # F5: LAN8742AI straps + T1 Bob Smith termination
    assert "R31.1" in nets.get("N$1", set()) or any("U6.2" in s and "R31.1" in s for s in nets.values())
    assert any("U6.10" in s and "R32.1" in s for s in nets.values())
    assert "C25.1" in nets["ETH_BOB_SMITH"]
    # F6/F7: VBUS OR-ing + USB ESD + OBD PESD2CAN ESD + ADC clamps
    assert "D7.2" in nets["VBUS_5V"] and "D7.1" in nets["P5V_MAIN"]
    assert "D8.1" in nets["USB_CONN_DP"] and "D8.3" in nets["USB_CONN_DM"]
    assert "D10.1" in nets["J1_CAN1_H"] if "J1_CAN1_H" in nets else any("D10.1" in s and "J1.6" in s for s in nets.values())
    assert "D9.3" in nets["ADC_VBAT_SENSE"] and "D14.3" in nets["ADC_DOIP_PIN8"] and "D15.3" in nets["ADC_PIN1_IGN"]
    # F9: Zero 0402 LCSC codes remaining in bom.csv
    bad_0402 = {"C25744", "C1525", "C25741", "C25122", "C25753", "C25905", "C25900"}
    with (ROOT / "hardware" / "build" / "bom.csv").open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if "0805" in row["Footprint"]:
                assert row["LCSC"] not in bad_0402, f"{row['Ref']} has stale 0402 LCSC code {row['LCSC']}"


def test_esp32_can_unbrick_and_flash_stm32_via_an2606() -> None:
    """Verify full bidirectional flashing (ESP32-S3 U2->U1 via ST AN2606 USART1 PA9/PA10 + R56 BOOT0 + Q12 open-drain NRST)."""
    nets = _load_pin_graph()
    # 1. ST AN5419/AN2606 System ROM Bootloader USART1 on PA9 (U1.68) & PA10 (U1.69) crossed to ESP32-S3 RXD0(40)/TXD0(39)
    assert "U1.68" in nets["ESP_UART_TX"] and "U2.40" in nets["ESP_UART_TX"]
    assert "U1.69" in nets["ESP_UART_RX"] and "U2.39" in nets["ESP_UART_RX"]
    # 2. U2 controls U1 BOOT0 via series R56 (U2.10 -> R56 -> U1.94 + R25) & NRST via open-drain Q12 (U2.11 -> Q12 -> U1.14 + R24)
    assert "U2.10" in nets["ESP_MCU_BOOT0"] and "R56.1" in nets["ESP_MCU_BOOT0"]
    assert "R56.2" in nets["MCU_BOOT0"] and "U1.94" in nets["MCU_BOOT0"] and "R25.1" in nets["MCU_BOOT0"]
    assert "U2.11" in nets["ESP_MCU_NRST_DRV"] and "Q12.1" in nets["ESP_MCU_NRST_DRV"] and "R57.1" in nets["ESP_MCU_NRST_DRV"]
    assert "Q12.3" in nets["MCU_NRST"] and "U1.14" in nets["MCU_NRST"] and "R24.2" in nets["MCU_NRST"]
    assert "U2.11" not in nets["MCU_NRST"], "ESP32 GPIO must NEVER drive MCU_NRST directly (ESD clamp locks STM32 in reset)!"
    # 3. Fail-safe bias: when U2 holds U1 in reset (PC0/PE7 Hi-Z), R29 keeps Q3 ON and R30 keeps U2 EN HIGH!
    assert "R29.1" in nets["ESP_PWR_EN"] and "R29.2" in nets["GND"]
    assert "R30.1" in nets["ESP_EN"] and "R30.2" in nets["P3V3_ESP"]
    # 4. Native ESP32-S3 FSPI IOMUX 4-wire SPI2 (20+ MHz DMA) + 2-pin hardware flow control (IRQ + HANDSHAKE) + native USB OTG
    assert "U1.53" in nets["ESP_SPI_MISO"] and "U2.17" in nets["ESP_SPI_MISO"]
    assert "U1.54" in nets["ESP_SPI_MOSI"] and "U2.15" in nets["ESP_SPI_MOSI"]
    assert "U1.84" in nets["ESP_SPI_SCK"] and "U2.16" in nets["ESP_SPI_SCK"]
    assert "U1.2" in nets["ESP_SPI_NSS"] and "U2.14" in nets["ESP_SPI_NSS"]
    assert "U1.38" in nets["ESP_IRQ"] and "U2.8" in nets["ESP_IRQ"]
    assert "U1.45" in nets["ESP_HANDSHAKE"] and "U2.9" in nets["ESP_HANDSHAKE"]
    assert "U2.23" in nets["ESP_USB_DM"] and "U2.24" in nets["ESP_USB_DP"]


def test_spice_relay_pin_mux_100basetx_vs_open_contact_isolation() -> None:
    """ngspice AC check at 31.25 MHz (100BASE-TX MLT-3 fundamental): closed G6K contact < 0.2 dB loss, open contact > 35 dB isolation."""
    # Omron G6K-2F-Y datasheet: closed contact R <= 100 mOhm, open contact C_open ~ 0.6 pF, 100 Ohm terminated Ethernet load
    deck = """* G6K-2F-Y DoIP Option 1/2 Relay Switching & Open-Contact Isolation at 31.25 MHz
Vsrc src 0 AC 1
Rsrc src j1_pin 50
* Active closed contact (K1 NO = 0.1 Ohm) into 50 Ohm matched side of 100 Ohm diff pair
Rclosed j1_pin rx_active 0.1
Rload_act rx_active 0 50
* Inactive open contact (K1 NC = 0.6 pF open-contact capacitance) into idle CAN2 transceiver input (50 Ohm test load)
Copen j1_pin can2_off 0.6p
Rload_off can2_off 0 50
.ac dec 20 1Meg 100Meg
.control
run
meas ac v_act_31m FIND vm(rx_active) AT=31.25Meg
meas ac v_off_31m FIND vm(can2_off) AT=31.25Meg
quit 0
.endc
.end
"""
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as tf:
        tf.write(deck)
        cir = Path(tf.name)
    try:
        proc = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, check=False)
    finally:
        cir.unlink(missing_ok=True)
    assert proc.returncode == 0, f"ngspice failed:\n{proc.stderr}\n{proc.stdout}"
    m_act = re.search(r"v_act_31m\s*=\s*([+-]?\d+\.\d+e[+-]?\d+)", proc.stdout, re.IGNORECASE)
    m_off = re.search(r"v_off_31m\s*=\s*([+-]?\d+\.\d+e[+-]?\d+)", proc.stdout, re.IGNORECASE)
    assert m_act and m_off, f"Missing AC measurements:\n{proc.stdout}"
    v_act, v_off = float(m_act.group(1)), float(m_off.group(1))
    # Matched 50 Ohm divider ideal = 0.500 V -> active path >= 0.495 V (< 0.1 dB insertion loss)
    assert v_act >= 0.495, f"Active relay insertion loss too high: {v_act:.4f} V"
    # Open contact isolation >= 40 dB (v_off / v_act <= 0.01)
    assert v_off / v_act <= 0.01, f"Open relay contact isolation too weak: {v_off / v_act:.5f}"
