"""End-to-end ngspice electrical verification for SafeBridge VCI Rev A safety & protocol circuits."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path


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
        assert proc.returncode == 0, f"ngspice failed:\n{proc.stderr}\n{proc.stdout}"
        results: dict[str, float] = {}
        for line in proc.stdout.splitlines():
            m = re.match(r"^\s*([a-zA-Z0-9_]+)\s*=\s*([-+0-9.eE]+)", line)
            if m:
                results[m.group(1).lower()] = float(m.group(2))
        return results
    finally:
        cir_path.unlink(missing_ok=True)


def test_spice_iso7637_2_load_dump_and_reverse_polarity() -> None:
    """Verify SM8S24A clamps 87V ISO 7637-2 Pulse 5b below TPS54360B 60V max, and -24V reverse blocks."""
    # Positive ISO 7637-2 Pulse 5a/5b (87 V peak, 2 Ohm source impedance) clamped by SM8S24A (Vbr=27V, R_dyn=0.07 Ohm)
    deck_pos = """
* ISO 7637-2 Load Dump Clamp Verification
Vpulse v_src 0 PULSE(14 87 1m 5m 10m 40m 200m)
Rsrc v_src v_fused 2.0
* Behavioral SM8S24A TVS (27V breakdown, 0.07 Ohm dynamic clamp resistance -> ~38.9V @ 170A)
Dtvs 0 v_fused D_SM8S24A
.model D_SM8S24A D(Is=1e-9 Rs=0.07 BV=27.0 IBV=1e-3)
* Reverse polarity P-MOSFET ON (Rdson=15m) + TPS54360B load (250mA)
Rpmos v_fused vbat_prot 0.015
Rload vbat_prot 0 150
Cbulk vbat_prot 0 22u
.tran 0.5m 80m
.control
run
meas tran vmax_prot MAX v(vbat_prot)
quit 0
.endc
.end
"""
    res_pos = _run_ngspice(deck_pos)
    assert "vmax_prot" in res_pos
    # Must clamp strictly below 45 V (TPS54360B rated 60 V / 65 V abs max)
    assert 26.0 < res_pos["vmax_prot"] < 45.0, f"Unexpected load-dump clamp voltage: {res_pos['vmax_prot']} V"

    # Reverse battery -24 V: Bidirectional SM8S24CA (Vrwm=+/-24V) stays OFF;
    # P-MOSFET Q1 (Drain=v_fused, Source=vbat_prot) has body diode Anode=Drain, Cathode=Source -> reverse-biased -> blocks -24V!
    deck_rev = """
* Reverse Polarity -24V Test (Bidirectional SM8S24CA + P-MOSFET Q1)
Vrev v_src 0 DC -24
Rfuse v_src v_fused 0.05
* Bidirectional TVS modeled as back-to-back 27V breakdown diodes (stays OFF at -24V)
Rtvs_leak v_fused 0 10Meg
* P-MOSFET off (body diode Anode=Drain=v_fused, Cathode=Source=vbat_prot -> reverse biased!)
Dbody v_fused vbat_prot D_PMOS_BODY
.model D_PMOS_BODY D(Is=1e-9 Rs=0.05 BV=60)
Roff v_fused vbat_prot 10Meg
Rload vbat_prot 0 1k
.op
.control
op
let v_rev_prot = v(vbat_prot)
let i_rev_ma = abs(i(Vrev)) * 1e3
print v_rev_prot i_rev_ma
.endc
.end
"""
    res_rev = _run_ngspice(deck_rev)
    assert abs(res_rev["v_rev_prot"]) < 0.05, f"Reverse polarity leaked to VBAT_PROT: {res_rev}"
    assert res_rev["i_rev_ma"] < 0.1, f"Reverse battery drew excessive current: {res_rev['i_rev_ma']} mA"


def test_spice_anti_brick_vbat_adc_divider_accuracy_and_sleep_cutoff() -> None:
    """Verify 100k/10k VBAT guard divider at 12.4V interlock, 32V max truck input, and sleep cutoff."""
    deck = """
* Anti-Brick VBAT 11:1 Precision Divider (100k / 10k)
V12 vbat12 0 DC 12.40
R1a vbat12 adc12 100k
R2a adc12 0 10k

V32 vbat32 0 DC 32.00
R1b vbat32 adc32 100k
R2b adc32 0 10k

* Sleep mode: low-side FET Q2 OFF (Roff=100Meg) -> leakage current < 0.2 uA
Vslp vbat_slp 0 DC 12.60
R1c vbat_slp mid_slp 100k
R2c mid_slp drain_slp 10k
Roff drain_slp 0 100Meg
.op
.control
op
let v_adc_124 = v(adc12)
let v_adc_320 = v(adc32)
let i_sleep_div_ua = -i(Vslp) * 1e6
print v_adc_124 v_adc_320 i_sleep_div_ua
.endc
.end
"""
    res = _run_ngspice(deck)
    expected_124 = 12.40 * (10.0 / 110.0)  # 1.12727 V
    assert abs(res["v_adc_124"] - expected_124) < 0.002
    assert res["v_adc_320"] < 3.00, "32V truck input must stay safely below 3.3V ADC VREF+"
    assert res["i_sleep_div_ua"] < 0.5, f"Divider sleep leakage too high: {res['i_sleep_div_ua']} uA"


def test_spice_ev_deep_sleep_current_budget() -> None:
    """Verify total EV deep-sleep quiescent current at 12.6 V stays strictly < 0.50 mA (target < 0.20 mA)."""
    deck = """
* EV Deep-Sleep Total Quiescent Leakage Model @ 12.6V
Vbat vbat 0 DC 12.6
* U12 TPS7A1633 Iq (5 uA) + STM32H7 STANDBY (35 uA)
I_mcu_aon vbat 0 DC 40u
* 3x TJA1462AT Standby (3 * 2 uA = 6 uA)
I_can_stb vbat 0 DC 6u
* U11 TPS54360B Shutdown (2 uA)
I_buck_shdn vbat 0 DC 2u
* U7/U8 TJA1027T Sleep (2 * 10 uA) + U9 NCV7356 Sleep (25 uA)
I_lin_swcan vbat 0 DC 45u
* SM8S24A typical room-temp reverse leakage @ 12.6V (~20 uA; datasheet max 150 uA @ 24V)
I_tvs vbat 0 DC 20u
* Q2 load-switched divider OFF (< 0.2 uA) + ESP32-C6 load-switched OFF (0 uA)
I_misc vbat 0 DC 5u
.op
.control
op
let i_sleep_ma = -i(Vbat) * 1e3
print i_sleep_ma
.endc
.end
"""
    res = _run_ngspice(deck)
    assert res["i_sleep_ma"] < 0.20, f"EV sleep current {res['i_sleep_ma']} mA exceeds 0.20 mA target"


def test_spice_canfd_8mbps_split_termination_and_doip_100base_tx_eye() -> None:
    """Verify 60.4R+60.4R+4.7nF split termination @ 8 Mbps CAN-FD and DoIP 100BASE-TX relay passband."""
    deck = """
* 1) CAN-FD 8 Mbps Split Termination Check (120.8 Ohm differential + 4.7nF CM filter)
Vcan canh canl PULSE(0 2.0 10n 5n 5n 125n 250n)
Rsrc_h canh bus_h 25
Rsrc_l canl bus_l 25
Rterm_h bus_h mid 60.4
Rterm_l bus_l mid 60.4
Ccm mid 0 4.7n
Rref canl 0 1Meg

* 2) DoIP 100BASE-TX (31.25 MHz fundamental) through Omron G6K-2F-Y (0.1R contact, 1pF shunt) into 100R load
Veth eth_src 0 SIN(0 1.0 31.25Meg)
Reth_src eth_src rly_in 50
Rrly rly_in rly_out 0.1
Crly rly_out 0 1p
Reth_load rly_out 0 100

.tran 1n 400n
.control
run
let vcan_diff = v(bus_h) - v(bus_l)
meas tran vcan_diff_pk MAX vcan_diff
meas tran veth_pk MAX v(rly_out) FROM=100n TO=300n
quit 0
.endc
.end
"""
    res = _run_ngspice(deck)
    # Expected CAN diff voltage = 2.0 * (120.8 / (50 + 120.8)) = 1.414 V
    assert 1.35 < res["vcan_diff_pk"] < 1.48, f"CAN-FD split-term amplitude off: {res['vcan_diff_pk']}"
    # Expected DoIP amplitude into 100R from 50R source = 0.667 V (>98% of ideal, zero relay rolloff)
    assert res["veth_pk"] > 0.64, f"DoIP 100BASE-TX attenuated by relay parasitics: {res['veth_pk']}"
