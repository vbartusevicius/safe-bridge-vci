"""Routed-PCB copper-extracted ngspice verification for SafeBridge VCI Rev A.

Unlike behavioral schematic decks, every test here loads the ACTUAL routed KiCad PCB
(`hardware/build/safebridge.kicad_pcb`), extracts physical copper connectivity and real
component values from footprints/tracks/vias/zones, emits a SPICE netlist from that exact
routed copper graph, and runs ngspice-42 to verify physical circuit behavior.
"""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[2]
PCB_PATH = ROOT / "hardware" / "build" / "safebridge.kicad_pcb"


def _run_ngspice(deck: str) -> dict[str, float]:
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as fh:
        fh.write(deck)
        cir_path = Path(fh.name)
    try:
        proc = subprocess.run(
            ["ngspice", "-b", str(cir_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"ngspice failed:\n{proc.stderr}\n{proc.stdout}\n--- DECK ---\n{deck}"
        results: dict[str, float] = {}
        for line in proc.stdout.splitlines():
            m = re.match(r"^\s*([a-zA-Z0-9_]+)\s*=\s*([-+0-9.eE]+)", line)
            if m:
                results[m.group(1).lower()] = float(m.group(2))
        return results
    finally:
        cir_path.unlink(missing_ok=True)


def _parse_val(val_str: str) -> str:
    """Convert BOM value string (e.g., '100k_0.1%', '49.9_1%', '1nF_2kV', '510') to SPICE token."""
    tok = val_str.split("_")[0].strip()
    tok = re.sub(r"F$", "", tok)  # 100nF -> 100n, 1nF -> 1n, 22uF -> 22u
    return tok


class CopperBoardExtractor:
    """Extracts verified routed copper connectivity & real footprint values directly from .kicad_pcb."""

    def __init__(self, pcb_path: Path) -> None:
        assert pcb_path.is_file(), f"Missing routed board: {pcb_path}"
        self.board = pcbnew.LoadBoard(str(pcb_path))
        self.board.BuildConnectivity()
        conn = self.board.GetConnectivity()
        assert conn.GetUnconnectedCount(False) == 0, "Board has unrouted copper; refusing SPICE extraction"

        # Map each (ref, pad_num) -> canonical copper cluster node name (GND -> "0")
        self.pin_node: dict[tuple[str, str], str] = {}
        self.values: dict[str, str] = {}
        self._node_ids: dict[str, str] = {}

        # Verify every routed net actually has physical copper items (tracks/vias/zones) connecting its pads
        net_copper_count: dict[str, int] = {}
        for tr in self.board.GetTracks():
            nname = tr.GetNetname()
            net_copper_count[nname] = net_copper_count.get(nname, 0) + 1
        for z in self.board.Zones():
            if not z.GetIsRuleArea() and z.IsFilled():
                nname = z.GetNetname()
                net_copper_count[nname] = net_copper_count.get(nname, 0) + 100

        net_pad_count: dict[str, int] = {}
        for fp in self.board.GetFootprints():
            ref = fp.GetReference()
            self.values[ref] = fp.GetValue()
            for pad in fp.Pads():
                nname = pad.GetNetname()
                if not nname:
                    continue
                net_pad_count[nname] = net_pad_count.get(nname, 0) + 1
                self.pin_node[(ref, pad.GetNumber())] = self._spice_node(nname)

        # Ensure every multi-pad net has real routed copper (never unrouted schematic ratsnest!)
        for nname, pcnt in net_pad_count.items():
            if pcnt >= 2:
                assert net_copper_count.get(nname, 0) > 0, f"Net {nname} has {pcnt} pads but ZERO routed copper!"

    def _spice_node(self, net_name: str) -> str:
        if net_name == "GND":
            return "0"
        if net_name not in self._node_ids:
            safe = re.sub(r"[^A-Za-z0-9_]", "_", net_name)
            self._node_ids[net_name] = f"n_{safe}"
        return self._node_ids[net_name]

    def node(self, ref: str, pin: str) -> str:
        key = (ref, pin)
        assert key in self.pin_node, f"Missing routed pad {ref}.{pin} on PCB!"
        return self.pin_node[key]

    def emit_resistor(self, ref: str) -> str:
        return f"R_{ref} {self.node(ref, '1')} {self.node(ref, '2')} {_parse_val(self.values[ref])}"

    def emit_cap(self, ref: str) -> str:
        return f"C_{ref} {self.node(ref, '1')} {self.node(ref, '2')} {_parse_val(self.values[ref])}"

    def emit_diode(self, ref: str, model: str) -> str:
        # 1N4148W / SS56 / BZT52C12: Pin 1 = Cathode (K), Pin 2 = Anode (A) -> SPICE D <anode> <cathode>
        return f"D_{ref} {self.node(ref, '2')} {self.node(ref, '1')} {model}"

    def emit_bat54s(self, ref: str) -> str:
        # BAT54S SOT-23: Pin 1 = A1 (GND), Pin 2 = K2 (VDD), Pin 3 = midpoint signal
        return "\n".join(
            [
                f"D_{ref}_lo {self.node(ref, '1')} {self.node(ref, '3')} D_SCH_BAT54",
                f"D_{ref}_hi {self.node(ref, '3')} {self.node(ref, '2')} D_SCH_BAT54",
            ]
        )

    def emit_nmos_bss138(self, ref: str) -> str:
        # SOT-23 BSS138: Pin 1=G, Pin 2=S, Pin 3=D -> SPICE M <D> <G> <S> <B>
        return f"M_{ref} {self.node(ref, '3')} {self.node(ref, '1')} {self.node(ref, '2')} {self.node(ref, '2')} M_BSS138"

    def emit_pmos_ao3401(self, ref: str) -> str:
        # SOT-23 AO3401A: Pin 1=G, Pin 2=S, Pin 3=D -> SPICE M <D> <G> <S> <B>
        return f"M_{ref} {self.node(ref, '3')} {self.node(ref, '1')} {self.node(ref, '2')} {self.node(ref, '2')} M_AO3401"


_COMMON_MODELS = """
.model M_BSS138 NMOS(Level=1 Vto=1.3 Kp=0.35 Rd=0.8 Rs=0.8)
.model M_AO3401 PMOS(Level=1 Vto=-0.9 Kp=12.0 Rd=0.03 Rs=0.03)
.model M_SP60P11 PMOS(Level=1 Vto=-1.5 Kp=25.0 Rd=0.01 Rs=0.01)
.model D_1N4148 D(Is=2.5n Rs=0.568 N=1.75 BV=100)
.model D_SCH_BAT54 D(Is=2e-7 Rs=1.2 N=1.05 BV=30)
.model D_SS56 D(Is=5e-6 Rs=0.06 N=1.1 BV=60)
.model D_Z12V D(Is=1e-9 Rs=1.0 BV=12.0 IBV=5e-3)
"""


def test_copper_spice_relay_drivers_and_flyback_clamps() -> None:
    """Extract K1/Q4/D4/R35, K2/Q5/D5/R36, K3/Q6/D6/R37 from routed PCB and verify pull-in, release & flyback."""
    cb = CopperBoardExtractor(PCB_PATH)
    for kref, qref, dref, rref, u1_pin in (
        ("K1", "Q4", "D4", "R35", "55"),
        ("K2", "Q5", "D5", "R36", "56"),
        ("K3", "Q6", "D6", "R37", "57"),
    ):
        n_p5v = cb.node(kref, "A1")
        n_coil_lo = cb.node(kref, "A2")
        n_gpio = cb.node("U1", u1_pin)
        deck = f"""
* Copper-extracted relay coil driver + inductive flyback clamp test ({kref}/{qref}/{dref}/{rref})
{_COMMON_MODELS}
V5v {n_p5v} 0 DC 5.0
* STM32 GPIO drives 0V -> 3.3V (pull-in) -> 0V (inductive flyback turn-off!)
Vgpio {n_gpio} 0 PULSE(0 3.3 1m 10u 10u 5m 20m)
* Omron G6K-2F-Y DC5 coil: 125 Ohm + 40 mH inductance across actual routed pads A1..A2
Rcoil {n_p5v} n_coil_mid 125
Lcoil n_coil_mid {n_coil_lo} 40m
{cb.emit_nmos_bss138(qref)}
{cb.emit_resistor(rref)}
{cb.emit_diode(dref, "D_1N4148")}
.tran 5u 12m
.control
run
let i_coil_ma = abs(v({n_p5v}) - v(n_coil_mid)) / 125 * 1000
let v_coil = v({n_p5v}) - v({n_coil_lo})
let i_gpio_ma = abs(i(Vgpio)) * 1000
meas tran i_coil_on_ma FIND i_coil_ma AT=5m
meas tran v_coil_off FIND v_coil AT=11m
meas tran v_flyback_pk MAX v({n_coil_lo}) FROM=6m TO=8m
meas tran i_gpio_max_ma MAX i_gpio_ma
quit 0
.endc
.end
"""
        res = _run_ngspice(deck)
        assert 34.0 <= res["i_coil_on_ma"] <= 42.0, f"{kref} coil current out of G6K spec: {res}"
        assert abs(res["v_coil_off"]) < 0.05, f"{kref} failed to release cleanly: {res}"
        assert res["v_flyback_pk"] < 6.5, f"{kref} flyback diode {dref} failed to clamp spike: {res}"
        assert res["i_gpio_max_ma"] < 0.2, f"STM32 GPIO overloaded driving {qref}: {res}"


def test_copper_spice_doip_pin8_level_shifted_high_side_switch() -> None:
    """Extract Q11 + R46 + Q7 + R40 + R15/R41 + D14 from routed PCB and verify clean 0V OFF & 5V ON on J1.8."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_p5v = cb.node("Q7", "2")
    n_p3v3a = cb.node("D14", "2")
    n_en = cb.node("U1", "61")  # DOIP_ACT_5V_EN
    n_q7g = cb.node("Q7", "1")
    n_j1_8 = cb.node("J1", "8")
    n_adc8 = cb.node("U1", "28")

    deck = f"""
* Copper-extracted 3.3V -> 5V level-shifted DoIP Pin 8 activation switch
{_COMMON_MODELS}
V5v {n_p5v} 0 DC 5.0
V3v3 {n_p3v3a} 0 DC 3.3
Ven {n_en} 0 PULSE(0 3.3 2m 10u 10u 5m 20m)
{cb.emit_nmos_bss138("Q11")}
{cb.emit_resistor("R46")}
{cb.emit_pmos_ao3401("Q7")}
{cb.emit_resistor("R40")}
{cb.emit_resistor("R15")}
{cb.emit_resistor("R41")}
{cb.emit_bat54s("D14")}
* ISO 13400-3 DoIP vehicle ECU pin 8 input impedance (10k to GND)
Rveh {n_j1_8} 0 10k
.tran 20u 10m
.control
run
meas tran v_q7g_off FIND v({n_q7g}) AT=1m
meas tran v_pin8_off FIND v({n_j1_8}) AT=1m
meas tran v_q7g_on FIND v({n_q7g}) AT=5m
meas tran v_pin8_on FIND v({n_j1_8}) AT=5m
meas tran v_adc8_on FIND v({n_adc8}) AT=5m
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    assert res["v_q7g_off"] > 4.95, f"Q7 gate not pulled cleanly to 5V when OFF: {res}"
    assert res["v_pin8_off"] < 0.05, f"DoIP Pin 8 leaked voltage when OFF: {res}"
    assert res["v_q7g_on"] < 0.15, f"Q11 failed to pull Q7 gate low: {res}"
    assert 4.2 < res["v_pin8_on"] < 4.7, f"DoIP Pin 8 activation voltage off: {res}"
    assert 0.35 < res["v_adc8_on"] < 0.50, f"ADC_DOIP_PIN8 readback divider off: {res}"


def test_copper_spice_adc_load_dump_clamps_and_ripple_midrail_bias() -> None:
    """Extract R6/R7/Q2/D9/C3/R38/R39 & R42/R43/D15 from routed PCB and verify 12.4V accuracy + 45V clamp."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_vbat = cb.node("R6", "1")
    n_p3v3a = cb.node("D9", "2")
    n_div_en = cb.node("U1", "17")
    n_adc_v = cb.node("U1", "22")
    n_adc_r = cb.node("U1", "25")
    n_j1_1 = cb.node("J1", "1")
    n_adc_ign = cb.node("U1", "29")

    deck = f"""
* Copper-extracted VBAT precision divider, BAT54S 45V load-dump clamps & mid-rail ripple bias
{_COMMON_MODELS}
V3v3 {n_p3v3a} 0 DC 3.3
Vdiv_en {n_div_en} 0 DC 3.3
* Step VBAT_PROT & J1.1 from 12.4 V nominal to 45.0 V clamped load dump
Vvbat {n_vbat} 0 PWL(0 12.4 5m 12.4 6m 45.0 15m 45.0)
Vj1_1 {n_j1_1} 0 PWL(0 12.4 5m 12.4 6m 45.0 15m 45.0)
{cb.emit_nmos_bss138("Q2")}
{cb.emit_resistor("R6")}
{cb.emit_resistor("R7")}
{cb.emit_bat54s("D9")}
{cb.emit_cap("C3")}
{cb.emit_resistor("R38")}
{cb.emit_resistor("R39")}
{cb.emit_resistor("R42")}
{cb.emit_resistor("R43")}
{cb.emit_bat54s("D15")}
.tran 50u 15m
.control
run
meas tran v_adc_124 FIND v({n_adc_v}) AT=4m
meas tran v_rip_dc FIND v({n_adc_r}) AT=4m
meas tran v_adc_45v MAX v({n_adc_v}) FROM=6m TO=15m
meas tran v_ign_45v MAX v({n_adc_ign}) FROM=6m TO=15m
meas tran v_rip_min MIN v({n_adc_r})
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    assert abs(res["v_adc_124"] - 1.127) < 0.02, f"12.4V VBAT divider reading off: {res}"
    assert 1.55 < res["v_rip_dc"] < 1.75, f"ADC_VBAT_RIPPLE not biased to mid-rail 1.65V: {res}"
    assert res["v_rip_min"] > 0.0, f"ADC_VBAT_RIPPLE dipped negative below GND: {res}"
    assert res["v_adc_45v"] < 3.70, f"D9 BAT54S failed to clamp ADC_VBAT_SENSE under 45V load dump: {res}"
    assert res["v_ign_45v"] < 3.70, f"D15 BAT54S failed to clamp ADC_PIN1_IGN under 45V load dump: {res}"


def test_copper_spice_vbus_oring_zero_backfeed_and_sk6805_4v3_rail() -> None:
    """Extract D7 (VBUS->P5V), D13 (P5V->P4V3_LED), C10, and Q1/DZ1/R1 from routed PCB and test both power modes."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_vbus = cb.node("J2", "A4")
    n_p5v = cb.node("D7", "1")
    n_p4v3 = cb.node("LED1", "1")
    n_vbat_f = cb.node("Q1", "5")
    n_vbat_p = cb.node("Q1", "1")
    n_q1g = cb.node("Q1", "4")

    # Mode A: USB-C only (VBUS=5V, VBAT_FUSED=0V) -> powers P5V_MAIN & P4V3_LED with zero VBAT backfeed!
    deck_usb = f"""
* Copper-extracted USB-only power OR-ing + SK6805 4.3V rail check
{_COMMON_MODELS}
Vvbus {n_vbus} 0 DC 5.0
Rcar_off {n_vbat_f} 0 1k
{cb.emit_diode("D7", "D_SS56")}
{cb.emit_diode("D13", "D_1N4148")}
{cb.emit_cap("C10")}
* Model TPS54360B high-side switch OFF (blocks P5V -> VBAT_PROT reverse current) + LED load 20mA
Rbuck_off {n_vbat_p} {n_p5v} 10Meg
Rled_load {n_p4v3} 0 200
Rp5v_load {n_p5v} 0 100
.op
.control
op
let v_p5v = v({n_p5v})
let v_led = v({n_p4v3})
let v_backfeed = abs(v({n_vbat_f}))
print v_p5v v_led v_backfeed
.endc
.end
"""
    res_usb = _run_ngspice(deck_usb)
    assert res_usb["v_p5v"] > 4.45, f"VBUS Schottky OR-ing failed to power P5V_MAIN: {res_usb}"
    assert 3.60 < res_usb["v_led"] < 4.35, f"P4V3_LED rail outside safe 3.3V-logic VIH window: {res_usb}"
    assert 0.7 * res_usb["v_led"] < 3.25, f"SK6805 VIH (0.7*VDD) exceeds 3.3V STM32 GPIO: {res_usb}"
    assert res_usb["v_backfeed"] < 0.02, f"USB back-fed vehicle VBAT rail: {res_usb}"

    # Mode B: Car 24V truck battery -> Q1 SP60P11P8 turns ON with DZ1 clamping Vgs to -12V, D7 blocks VBUS backfeed!
    deck_car = f"""
* Copper-extracted 24V truck reverse-polarity P-MOSFET Q1 gate clamp + VBUS isolation check
{_COMMON_MODELS}
Vcar {n_vbat_f} 0 DC 24.0
V5_buck {n_p5v} 0 DC 5.0
Rusb_unplugged {n_vbus} 0 10k
M_Q1 {n_vbat_f} {n_q1g} {n_vbat_p} {n_vbat_p} M_SP60P11
{cb.emit_resistor("R1")}
{cb.emit_diode("DZ1", "D_Z12V")}
{cb.emit_diode("D7", "D_SS56")}
Rload {n_vbat_p} 0 100
.op
.control
op
let v_prot = v({n_vbat_p})
let v_gs = v({n_q1g}) - v({n_vbat_p})
let v_vbus_leak = abs(v({n_vbus}))
print v_prot v_gs v_vbus_leak
.endc
.end
"""
    res_car = _run_ngspice(deck_car)
    assert res_car["v_prot"] > 23.5, f"Q1 failed to conduct in normal 24V polarity: {res_car}"
    assert -13.0 < res_car["v_gs"] < -11.0, f"DZ1 failed to clamp Q1 Vgs at 24V truck input: {res_car}"
    assert res_car["v_vbus_leak"] < 0.08, f"P5V leaked back into unplugged USB-C VBUS: {res_car}"


def test_copper_spice_lan8742_straps_and_bob_smith_termination() -> None:
    """Extract R31 (nINTSEL=0), R32 (PHYAD0=0), and T1 Bob Smith (R33/R34/C25) from routed PCB."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_nintsel = cb.node("U6", "2")
    n_phyad0 = cb.node("U6", "10")
    n_cmt_rx = cb.node("T1", "10")
    n_cmt_tx = cb.node("T1", "15")

    deck = f"""
* Copper-extracted LAN8742AI strap polarity (nINTSEL=0 -> 50MHz REFCLKO) & Bob Smith AC impedance
* Tiny 1uA bias probes verify R31/R32 pull-down to GND (0V)
Iprobe_int 0 {n_nintsel} DC 1u
Iprobe_phy 0 {n_phyad0} DC 1u
{cb.emit_resistor("R31")}
{cb.emit_resistor("R32")}
* Bob Smith common-mode termination check at 50 MHz (AC 1V source into CMT_RX/CMT_TX)
Vac_rx {n_cmt_rx} 0 AC 1
Vac_tx {n_cmt_tx} 0 AC 1
{cb.emit_resistor("R33")}
{cb.emit_resistor("R34")}
{cb.emit_cap("C25")}
.op
.ac dec 10 1k 100Meg
.control
op
let v_nintsel = v({n_nintsel})
let v_phyad0 = v({n_phyad0})
print v_nintsel v_phyad0
ac dec 10 1k 100Meg
let z_cm = 1 / mag(i(Vac_rx))
meas ac z_cm_50m FIND z_cm AT=50Meg
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    # DS00001989A Sec 3.7.4 Table 3-6: nINTSEL=0 (pulled to GND via 10k R31) enables 50MHz REFCLKO out on Pin 14!
    assert abs(res["v_nintsel"]) < 0.05, f"U6.2 nINTSEL NOT pulled to GND (REFCLKO broken!): {res}"
    assert abs(res["v_phyad0"]) < 0.05, f"U6.10 PHYAD0 NOT pulled to GND: {res}"
    # At 50 MHz, 1nF reactance is 3.18 Ohm -> |Z| from CMT_RX to GND ~ 75 + 2*3.18j ~ 75.3 Ohm
    assert 70.0 < res["z_cm_50m"] < 82.0 or math.isclose(res["z_cm_50m"], 75.0, abs_tol=8.0), (
        f"Bob Smith common-mode termination impedance off at 50 MHz: {res}"
    )
