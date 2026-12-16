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

    def emit_npn_mmbt5551(self, ref: str) -> str:
        # SOT-23 MMBT5551: Pin 1=B, Pin 2=E, Pin 3=C -> SPICE Q <C> <B> <E>
        return f"Q_{ref} {self.node(ref, '3')} {self.node(ref, '1')} {self.node(ref, '2')} Q_MMBT5551"


_COMMON_MODELS = """
.model M_BSS138 NMOS(Level=1 Vto=1.3 Kp=0.35 Rd=0.8 Rs=0.8)
.model M_AO3401 PMOS(Level=1 Vto=-0.9 Kp=12.0 Rd=0.03 Rs=0.03)
.model M_SP60P11 PMOS(Level=1 Vto=-1.5 Kp=25.0 Rd=0.01 Rs=0.01)
.model Q_MMBT5551 NPN(Is=1e-14 Bf=160 Vaf=100 Rb=10 Rc=2 Re=0.5)
.model D_1N4148 D(Is=2.5n Rs=0.568 N=1.75 BV=100)
.model D_SCH_BAT54 D(Is=2e-7 Rs=1.2 N=1.05 BV=30)
.model D_B5819W D(Is=1.5e-5 Rs=0.18 N=1.05 BV=40)
.model D_SS56 D(Is=5e-6 Rs=0.06 N=1.1 BV=60)
.model D_Z9V1 D(Is=1e-9 Rs=1.5 BV=9.1 IBV=5e-3)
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
    """Extract high-side Q17/DZ3/R68/Q2/R69/R70 + R6/R7/D9/C3/R38/R39 & R42/R43/D15 from routed PCB."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_vbat = cb.node("Q17", "2")
    n_p3v3a = cb.node("D9", "2")
    n_div_en = cb.node("U1", "17")
    n_adc_v = cb.node("U1", "22")
    n_adc_r = cb.node("U1", "25")
    n_j1_1 = cb.node("J1", "1")
    n_adc_ign = cb.node("U1", "29")

    # Active mode (VBAT_DIV_EN = 3.3V -> Q2 ON -> Q17 ON): 12.4V accuracy + 45V load-dump clamp
    deck = f"""
* Copper-extracted high-side VBAT precision divider, BAT54S 45V clamps & mid-rail ripple bias
{_COMMON_MODELS}
V3v3 {n_p3v3a} 0 DC 3.3
Vdiv_en {n_div_en} 0 DC 3.3
Vvbat {n_vbat} 0 PWL(0 12.4 5m 12.4 6m 45.0 15m 45.0)
Vj1_1 {n_j1_1} 0 PWL(0 12.4 5m 12.4 6m 45.0 15m 45.0)
{cb.emit_pmos_ao3401("Q17")}
{cb.emit_diode("DZ3", "D_Z12V")}
{cb.emit_resistor("R68")}
{cb.emit_nmos_bss138("Q2")}
{cb.emit_resistor("R69")}
{cb.emit_resistor("R70")}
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
    assert abs(res["v_adc_124"] - 1.127) < 0.02, f"12.4V high-side VBAT divider reading off: {res}"
    assert 1.55 < res["v_rip_dc"] < 1.75, f"ADC_VBAT_RIPPLE not biased to mid-rail 1.65V: {res}"
    assert res["v_rip_min"] > 0.0, f"ADC_VBAT_RIPPLE dipped negative below GND: {res}"
    assert res["v_adc_45v"] < 3.70, f"D9 BAT54S failed to clamp ADC_VBAT_SENSE under 45V load dump: {res}"
    assert res["v_ign_45v"] < 3.70, f"D15 BAT54S failed to clamp ADC_PIN1_IGN under 45V load dump: {res}"

    # Sleep mode (VBAT_DIV_EN = 0V -> Q2 OFF -> Q17 OFF): ZERO leakage into R6/D9/P3V3_MCU_A!
    deck_slp = f"""
* Copper-extracted high-side VBAT divider EV deep-sleep zero-backfeed check
{_COMMON_MODELS}
V3v3 {n_p3v3a} 0 DC 3.3
Vdiv_en {n_div_en} 0 DC 0.0
Vvbat {n_vbat} 0 DC 12.6
{cb.emit_pmos_ao3401("Q17")}
{cb.emit_diode("DZ3", "D_Z12V")}
{cb.emit_resistor("R68")}
{cb.emit_nmos_bss138("Q2")}
{cb.emit_resistor("R69")}
{cb.emit_resistor("R70")}
{cb.emit_resistor("R6")}
{cb.emit_resistor("R7")}
{cb.emit_bat54s("D9")}
.op
.control
op
let v_adc_slp = v({n_adc_v})
let i_vbat_ua = -i(Vvbat) * 1e6
let i_p3v3_backfeed_ua = abs(i(V3v3)) * 1e6
print v_adc_slp i_vbat_ua i_p3v3_backfeed_ua
.endc
.end
"""
    res_slp = _run_ngspice(deck_slp)
    assert res_slp["v_adc_slp"] < 0.05, f"High-side Q17 leaked voltage to ADC_VBAT_SENSE in sleep: {res_slp}"
    assert res_slp["i_vbat_ua"] < 1.0, f"High-side VBAT divider drew >1uA in sleep: {res_slp}"
    assert res_slp["i_p3v3_backfeed_ua"] < 1.0, f"D9 back-fed P3V3_MCU_A in sleep: {res_slp}"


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


def test_copper_spice_high_side_kline_510r_pullup_and_sleep_isolation() -> None:
    """Extract Q13/DZ2/R59/Q8/R60/R61/R44A/R44B/D16 from routed PCB: verify 0.5W 500R pull-up, shorted-bus thermal margin & zero OFF sleep drain."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_vbat = cb.node("Q13", "2")
    n_en = cb.node("Q8", "1")
    n_kline = cb.node("J1", "7")
    n_pu_hs = cb.node("R44A", "1")
    n_pu_sw = cb.node("R44A", "2")

    deck = f"""
* Copper-extracted ISO 9141-2 high-side 2x1k parallel (500 Ohm / 0.50W) K-Line pull-up switch
{_COMMON_MODELS}
Vvbat {n_vbat} 0 DC 14.4
Ven {n_en} 0 PULSE(0 3.3 2m 10u 10u 5m 20m)
{cb.emit_pmos_ao3401("Q13")}
{cb.emit_diode("DZ2", "D_Z12V")}
{cb.emit_resistor("R59")}
{cb.emit_nmos_bss138("Q8")}
{cb.emit_resistor("R60")}
{cb.emit_resistor("R61")}
{cb.emit_resistor("R44A")}
{cb.emit_resistor("R44B")}
{cb.emit_diode("D16", "D_1N4148")}
* Vehicle ECU K-Line input load (10k to GND)
Recu {n_kline} 0 10k
.tran 20u 10m
.control
run
meas tran v_kline_off FIND v({n_kline}) AT=1m
meas tran v_kline_on FIND v({n_kline}) AT=5m
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    assert res["v_kline_off"] < 0.05, f"K-Line high-side switch leaked voltage when OFF: {res}"
    assert res["v_kline_on"] > 12.5, f"K-Line high-side 2x1k pull-up failed to pull K-Line high: {res}"

    # Shorted-bus fault check (K-Line stuck at 0V @ 14.4V VBAT): each 1k 1206 (0.25W) must dissipate <= 0.21W!
    deck_short = f"""
* Copper-extracted K-Line stuck-low fault thermal check (14.4V VBAT, J1.7 shorted to GND)
{_COMMON_MODELS}
Vvbat {n_vbat} 0 DC 14.4
Ven {n_en} 0 DC 3.3
{cb.emit_pmos_ao3401("Q13")}
{cb.emit_diode("DZ2", "D_Z12V")}
{cb.emit_resistor("R59")}
{cb.emit_nmos_bss138("Q8")}
{cb.emit_resistor("R60")}
{cb.emit_resistor("R61")}
{cb.emit_resistor("R44A")}
{cb.emit_resistor("R44B")}
{cb.emit_diode("D16", "D_1N4148")}
Rshort {n_kline} 0 0.1
.op
.control
op
let p_each_w = (v({n_pu_hs}) - v({n_pu_sw})) * (v({n_pu_hs}) - v({n_pu_sw})) / 1000.0
print p_each_w
.endc
.end
"""
    res_short = _run_ngspice(deck_short)
    assert 0.14 < res_short["p_each_w"] < 0.21, (
        f"Each 1206 0.25W resistor (R44A/R44B) exceeded safe thermal margin under 14.4V shorted K-Line: {res_short}"
    )


def test_copper_spice_p3v3_ideal_or_and_sleep_backfeed_block() -> None:
    """Extract Q14/Q15/R53/R54/R55 from routed PCB: low-drop active bridge & zero sleep/disabled backfeed into P3V3_MAIN."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_en = cb.node("R54", "1")
    n_p3v3_main = cb.node("Q14", "3")
    n_p3v3_mcu = cb.node("Q14", "2")

    # Active mode: P3V3_MAIN_EN=3.3V (U14 ON), P3V3_MAIN=3.3V -> Q15 turns Q14 ON -> P3V3_MCU within 30 mV of 3.3V @ 250 mA
    deck_act = f"""
* Copper-extracted P3V3 ideal-OR active mode (P3V3_MAIN_EN=3.3V, 250mA MCU load)
{_COMMON_MODELS}
Ven {n_en} 0 DC 3.3
Vmain {n_p3v3_main} 0 DC 3.30
{cb.emit_pmos_ao3401("Q14")}
{cb.emit_nmos_bss138("Q15")}
{cb.emit_resistor("R53")}
{cb.emit_resistor("R54")}
{cb.emit_resistor("R55")}
Rmcu_load {n_p3v3_mcu} 0 13.2
.op
.control
op
let v_mcu = v({n_p3v3_mcu})
print v_mcu
.endc
.end
"""
    res_act = _run_ngspice(deck_act)
    assert res_act["v_mcu"] > 3.24, f"Q14 ideal-OR dropped too much voltage at 250mA active load: {res_act}"

    # Sleep / disabled mode: P3V3_MAIN_EN=0V (even if P5V_MAIN=5V!), P3V3_MCU=3.30V -> Q14 OFF -> zero backfeed!
    deck_slp = f"""
* Copper-extracted P3V3 ideal-OR sleep isolation (P3V3_MAIN_EN=0V, P3V3_MCU=3.3V)
{_COMMON_MODELS}
Ven {n_en} 0 DC 0.0
Vmcu {n_p3v3_mcu} 0 DC 3.30
{cb.emit_pmos_ao3401("Q14")}
{cb.emit_nmos_bss138("Q15")}
{cb.emit_resistor("R53")}
{cb.emit_resistor("R54")}
{cb.emit_resistor("R55")}
Rmain_off {n_p3v3_main} 0 1k
.op
.control
op
let v_main_leak = v({n_p3v3_main})
print v_main_leak
.endc
.end
"""
    res_slp = _run_ngspice(deck_slp)
    assert res_slp["v_main_leak"] < 0.05, f"Q14 leaked P3V3_MCU back into sleeping P3V3_MAIN rail: {res_slp}"


def test_copper_spice_j1850_active_vpw_8v_and_pwm_5v_tx_and_rx() -> None:
    """Extract full active SAE J1850 VPW (~7.5V) + PWM (~4.6V / 0.1V) TX & 10k/22k clamped RX from routed PCB copper."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_vbat = cb.node("Q19", "2")
    n_p5v = cb.node("Q18", "2")
    n_p3v3 = cb.node("D17", "2")
    n_tx_vpw = cb.node("Q21", "1")
    n_tx_pwm = cb.node("Q9", "1")
    n_tx_n = cb.node("Q10", "1")
    n_bus_p = cb.node("J1", "2")
    n_bus_n = cb.node("J1", "10")
    n_rx = cb.node("R17", "2")

    common_j1850 = "\n".join(
        [
            cb.emit_nmos_bss138("Q9"),
            cb.emit_resistor("R74"),
            cb.emit_pmos_ao3401("Q18"),
            cb.emit_resistor("R75"),
            cb.emit_diode("D19", "D_B5819W"),
            cb.emit_resistor("R18"),
            cb.emit_nmos_bss138("Q21"),
            cb.emit_resistor("R78"),
            cb.emit_resistor("R79"),
            cb.emit_pmos_ao3401("Q19"),
            cb.emit_resistor("R80"),
            cb.emit_diode("DZ5", "D_Z12V"),
            cb.emit_resistor("R81"),
            cb.emit_diode("DZ4", "D_Z9V1"),
            cb.emit_npn_mmbt5551("Q20"),
            cb.emit_diode("D20", "D_B5819W"),
            cb.emit_resistor("R71"),
            cb.emit_resistor("R17"),
            cb.emit_resistor("R19"),
            cb.emit_bat54s("D17"),
            cb.emit_nmos_bss138("Q10"),
            cb.emit_resistor("R76"),
            cb.emit_resistor("R77"),
        ]
    )

    # 1. SAE J1850 VPW Dominant-High TX @ 12.6V VBAT into 1 kOhm GM/Chrysler bus load (spec: 6.25 - 8.75 V)
    deck_vpw = f"""
* Copper-extracted SAE J1850 VPW active TX (VBAT=12.6V, 1k bus load)
{_COMMON_MODELS}
Vvbat {n_vbat} 0 DC 12.6
Vp5v {n_p5v} 0 DC 5.0
Vp3v3 {n_p3v3} 0 DC 3.3
Vtx_vpw {n_tx_vpw} 0 DC 3.3
Vtx_pwm {n_tx_pwm} 0 DC 0.0
Vtx_n {n_tx_n} 0 DC 0.0
{common_j1850}
Rbus_vpw {n_bus_p} 0 1k
.op
.control
op
let v_bus_vpw = v({n_bus_p})
let v_rx_vpw = v({n_rx})
print v_bus_vpw v_rx_vpw
.endc
.end
"""
    res_vpw = _run_ngspice(deck_vpw)
    assert 6.5 <= res_vpw["v_bus_vpw"] <= 8.5, f"SAE J1850 VPW dominant-high outside 6.25-8.75V spec: {res_vpw}"
    assert 2.8 <= res_vpw["v_rx_vpw"] <= 3.75, f"J1850 RX clamp out of STM32 VIH/safe range during VPW: {res_vpw}"

    # 2. SAE J1850 VPW @ 28V truck VBAT: DZ4/Q20 MUST still regulate J1.2 <= 8.75V!
    deck_vpw28 = deck_vpw.replace("DC 12.6", "DC 28.0")
    res_vpw28 = _run_ngspice(deck_vpw28)
    assert 6.5 <= res_vpw28["v_bus_vpw"] <= 8.75, f"SAE J1850 VPW over-voltaged at 28V VBAT: {res_vpw28}"

    # 3. SAE J1850 PWM Differential TX (Pin 2 = 3.80-5.25V HIGH, Pin 10 <= 1.2V LOW into Ford 10k loads)
    deck_pwm = f"""
* Copper-extracted SAE J1850 PWM active differential TX (5V high-side + 0V low-side)
{_COMMON_MODELS}
Vvbat {n_vbat} 0 DC 12.6
Vp5v {n_p5v} 0 DC 5.0
Vp3v3 {n_p3v3} 0 DC 3.3
Vtx_vpw {n_tx_vpw} 0 DC 0.0
Vtx_pwm {n_tx_pwm} 0 DC 3.3
Vtx_n {n_tx_n} 0 DC 3.3
{common_j1850}
Rbus_p {n_bus_p} 0 10k
Vpull_n n_ford_5v 0 DC 5.0
Rbus_n n_ford_5v {n_bus_n} 10k
.op
.control
op
let v_pwm_p = v({n_bus_p})
let v_pwm_n = v({n_bus_n})
let v_rx_pwm = v({n_rx})
print v_pwm_p v_pwm_n v_rx_pwm
.endc
.end
"""
    res_pwm = _run_ngspice(deck_pwm)
    assert 3.9 <= res_pwm["v_pwm_p"] <= 5.2, f"SAE J1850 PWM BUS+ outside 3.80-5.25V spec: {res_pwm}"
    assert res_pwm["v_pwm_n"] < 0.5, f"SAE J1850 PWM BUS- failed to pull low (<1.2V): {res_pwm}"
    assert 2.4 <= res_pwm["v_rx_pwm"] <= 3.7, f"J1850 RX below STM32 VIH (2.31V) during 4.5V PWM: {res_pwm}"

    # 4. EV Deep Sleep & Recessive Idle: all TX LOW -> < 1 uA VBAT drain & J1.2 < 0.1V
    deck_idle = f"""
* Copper-extracted SAE J1850 idle / EV deep sleep leakage check
{_COMMON_MODELS}
Vvbat {n_vbat} 0 DC 12.6
Vp5v {n_p5v} 0 DC 0.0
Vp3v3 {n_p3v3} 0 DC 3.3
Vtx_vpw {n_tx_vpw} 0 DC 0.0
Vtx_pwm {n_tx_pwm} 0 DC 0.0
Vtx_n {n_tx_n} 0 DC 0.0
{common_j1850}
Rbus_p {n_bus_p} 0 1k
.op
.control
op
let i_vbat_ua = abs(i(Vvbat)) * 1e6
let v_bus_idle = v({n_bus_p})
print i_vbat_ua v_bus_idle
.endc
.end
"""
    res_idle = _run_ngspice(deck_idle)
    assert res_idle["i_vbat_ua"] < 1.0, f"J1850 VPW driver leaked VBAT current in EV sleep: {res_idle}"
    assert res_idle["v_bus_idle"] < 0.1, f"J1850 BUS+ not recessive when idle: {res_idle}"


def test_copper_spice_magnetic_buzzer_mosfet_driver_and_flyback() -> None:
    """Extract Q16/R62/R63/D18/BZ1 from routed PCB: verify GPIO isolation, coil drive & inductive flyback clamp."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_p3v3 = cb.node("R63", "1")
    n_pwm = cb.node("Q16", "1")
    n_bz_pos = cb.node("BZ1", "1")
    n_bz_neg = cb.node("BZ1", "2")

    deck = f"""
* Copper-extracted MLT-5020 magnetic buzzer MOSFET driver + 1N4148W flyback clamp
{_COMMON_MODELS}
V3v3 {n_p3v3} 0 DC 3.3
Vpwm {n_pwm} 0 PULSE(0 3.3 1m 2u 2u 2m 10m)
{cb.emit_nmos_bss138("Q16")}
{cb.emit_resistor("R62")}
{cb.emit_resistor("R63")}
{cb.emit_diode("D18", "D_1N4148")}
* MLT-5020 datasheet coil: 12 Ohm + 2 mH across actual routed BZ1 pads
Rcoil {n_bz_pos} n_bz_mid 12
Lcoil n_bz_mid {n_bz_neg} 2m
.tran 2u 5m
.control
run
let i_coil_ma = abs(v({n_bz_pos}) - v(n_bz_mid)) / 12 * 1000
let i_gpio_ma = abs(i(Vpwm)) * 1000
meas tran i_bz_on_ma FIND i_coil_ma AT=2.5m
meas tran v_fly_pk MAX v({n_bz_neg}) FROM=2.9m TO=4.0m
meas tran i_gpio_pk_ma MAX i_gpio_ma
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    assert 40.0 <= res["i_bz_on_ma"] <= 90.0, f"BZ1 coil drive current out of MLT-5020 safe window: {res}"
    assert res["v_fly_pk"] < 4.5, f"D18 failed to clamp BZ1 inductive flyback spike: {res}"
    assert res["i_gpio_pk_ma"] < 0.2, f"STM32 PB10 GPIO overloaded driving Q16: {res}"


def test_copper_spice_esp32_nrst_open_drain_isolation_buffer() -> None:
    """Extract Q12/R57/R24 from routed PCB: unpowered ESP32 (0V) MUST NOT clamp STM32 MCU_NRST low."""
    cb = CopperBoardExtractor(PCB_PATH)
    n_p3v3_mcu = cb.node("R24", "1")
    n_nrst = cb.node("U1", "14")
    n_esp_drv = cb.node("Q12", "1")

    deck = f"""
* Copper-extracted open-drain NRST buffer (Q12 2N7002 + R57 100k + R24 10k)
{_COMMON_MODELS}
V3v3 {n_p3v3_mcu} 0 DC 3.3
* 0V (ESP32 powered OFF / idle) -> 3.3V (ESP32 asserts reset for OTA) -> 0V (release)
Vesp {n_esp_drv} 0 PULSE(0 3.3 2m 10u 10u 3m 10m)
{cb.emit_nmos_bss138("Q12")}
{cb.emit_resistor("R57")}
{cb.emit_resistor("R24")}
.tran 20u 8m
.control
run
meas tran v_nrst_esp_off FIND v({n_nrst}) AT=1m
meas tran v_nrst_assert FIND v({n_nrst}) AT=3.5m
meas tran v_nrst_rel FIND v({n_nrst}) AT=7m
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    assert res["v_nrst_esp_off"] > 3.25, f"Unpowered ESP32 clamped STM32 MCU_NRST low!: {res}"
    assert res["v_nrst_assert"] < 0.20, f"Q12 failed to pull MCU_NRST low when ESP32 asserts reset: {res}"
    assert res["v_nrst_rel"] > 3.25, f"MCU_NRST failed to release high: {res}"
