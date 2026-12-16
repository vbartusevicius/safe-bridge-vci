"""Generator-independent verification gate: pinout, chirality, polarity, and BOM integrity."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
SUMMARY_PATH = ROOT / "hardware" / "build" / "net_summary.json"


def _load_spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def _load_summary() -> dict:
    assert SUMMARY_PATH.is_file(), "Run hardware/eda/gen_circuits.py first inside Docker eda"
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


def test_stm32h723_lqfp100_has_all_100_unique_pins_and_no_conflicts() -> None:
    spec = _load_spec()
    pins = spec["derived"]["mcu_pins"]
    assert set(int(k) for k in pins.keys()) == set(range(1, 101)), "Must define all 100 LQFP pins"

    # Non-power signal nets must not accidentally collide on two different GPIO pins
    power_or_gnd = {"GND", "P3V3_MCU", "P3V3_MCU_A", "P3V3_MAIN", "P3V3_AON"}
    seen_nets: dict[str, int] = {}
    for pnum, info in pins.items():
        net = info["net"]
        if net in power_or_gnd:
            continue
        assert net not in seen_nets, f"Duplicate signal net '{net}' on pins {seen_nets[net]} and {pnum}"
        seen_nets[net] = int(pnum)

    # Verify DS13313 critical peripheral assignments (zero RMII vs FDCAN vs SPI4 vs USB collisions)
    assert pins[23]["port"] == "PA1" and pins[23]["net"] == "ETH_REF_CLK"
    assert pins[51]["port"] == "PB12" and pins[51]["net"] == "ETH_TXD0"
    assert pins[52]["port"] == "PB13" and pins[52]["net"] == "ETH_TXD1"
    assert pins[81]["port"] == "PD0" and pins[81]["net"] == "FDCAN1_RX"
    assert pins[82]["port"] == "PD1" and pins[82]["net"] == "FDCAN1_TX"
    assert pins[91]["port"] == "PB5" and pins[91]["net"] == "FDCAN2_RX"
    assert pins[92]["port"] == "PB6" and pins[92]["net"] == "FDCAN2_TX"
    assert pins[59]["port"] == "PD12" and pins[59]["net"] == "FDCAN3_RX"
    assert pins[60]["port"] == "PD13" and pins[60]["net"] == "FDCAN3_TX"
    assert pins[70]["port"] == "PA11" and pins[70]["net"] == "USB_FS_DM"
    assert pins[71]["port"] == "PA12" and pins[71]["net"] == "USB_FS_DP"
    # Snapshot Vault on SPI4 (PE2/PE4/PE5/PE6) must NOT overlap FDCAN3 (PD12/PD13)
    assert pins[1]["net"] == "FLASH_SCK" and pins[4]["net"] == "FLASH_MISO" and pins[5]["net"] == "FLASH_MOSI"


def test_mcu_power_domain_coherence_for_ev_sleep() -> None:
    """All STM32H7 VDD/VBAT pins must sit on always-coherent P3V3_MCU (no VDDA > VDD latch-up)."""
    spec = _load_spec()
    pins = spec["derived"]["mcu_pins"]
    for pnum in (6, 11, 27, 50, 75, 100):
        assert pins[pnum]["net"] == "P3V3_MCU", f"Pin {pnum} must be on P3V3_MCU"
    for pnum in (20, 21):
        assert pins[pnum]["net"] == "P3V3_MCU_A", f"Analog power pin {pnum} must be ferrite-filtered P3V3_MCU_A"


def test_critical_bom_has_mpn_lcsc_dual_source_and_height() -> None:
    spec = _load_spec()
    max_h_top = spec["mechanical"]["pcb_mm"]["max_component_height_top_mm"]
    for ref, item in spec["critical_bom"].items():
        assert item["mpn"], f"{ref} missing MPN"
        assert item["manufacturer"], f"{ref} missing manufacturer"
        assert item["lcsc"], f"{ref} missing LCSC code"
        assert item["dual_source"], f"{ref} missing dual-source SKU"
        assert float(item["height_mm"]) > 0.0, f"{ref} missing real datasheet height"
        if ref != "J1":  # J1962 connector protrudes into vehicle DLC shroud by design
            assert float(item["height_mm"]) <= max_h_top, f"{ref} height {item['height_mm']} exceeds {max_h_top} mm"


def test_netlist_polarity_chirality_and_protocol_wiring() -> None:
    summary = _load_summary()
    nets = summary["nets"]

    # J1962 standard ground & VBAT pins
    assert "J1.4" in nets["GND"] and "J1.5" in nets["GND"]
    assert "J1.16" in nets["VBAT_RAW"]

    # ISO 7637-2 TVS D1 polarity: Cathode (1) on VBAT_FUSED, Anode (2) on GND
    assert "D1.1" in nets["VBAT_FUSED"] and "D1.2" in nets["GND"]

    # Reverse-polarity -60V P-MOSFET Q1 (SP60P11P8 SOP-8L: Drain 5-8 on VBAT_FUSED, Source 1-3 on VBAT_PROT)
    assert "Q1.5" in nets["VBAT_FUSED"] and "Q1.1" in nets["VBAT_PROT"]

    # CAN-FD SIC Ch1 (U3: TJA1462AT SO8 Pin 7=CANH -> J1.6, Pin 6=CANL -> J1.14)
    can1_h_net = next(k for k, v in nets.items() if "J1.6" in v)
    can1_l_net = next(k for k, v in nets.items() if "J1.14" in v)
    assert "U3.7" in nets[can1_h_net], "TJA1462AT Pin 7 (CANH) must connect to J1962 Pin 6"
    assert "U3.6" in nets[can1_l_net], "TJA1462AT Pin 6 (CANL) must connect to J1962 Pin 14"

    # K-Line (U7 TJA1027T Pin 6=LIN -> J1.7) & L-Line (U8 Pin 6 -> J1.15)
    kline_net = next(k for k, v in nets.items() if "J1.7" in v)
    lline_net = next(k for k, v in nets.items() if "J1.15" in v)
    assert "U7.6" in nets[kline_net] and "U8.6" in nets[lline_net]

    # DoIP Option 1 (K1 NO 14/24 -> J1.3/11), Option 2 (K2 NO 14/24 -> J1.1/9), TX (K3 NO 14/24 -> J1.12/13)
    assert "K1.14" in nets["DOIP_RX_P"] and "K1.24" in nets["DOIP_RX_N"]
    assert "K2.14" in nets["DOIP_RX_P"] and "K2.24" in nets["DOIP_RX_N"]
    assert "K3.14" in nets["DOIP_TX_P"] and "K3.24" in nets["DOIP_TX_N"]
    assert "T1.11" in nets["DOIP_RX_P"] and "T1.9" in nets["DOIP_RX_N"]
    assert "T1.16" in nets["DOIP_TX_P"] and "T1.14" in nets["DOIP_TX_N"]

    # Snapshot Vault W25Q128JVSIQ 16MB Basic SOIC-8-208mil (U10 Pin 8=VCC, Pin 4=GND, Pin 6=CLK, Pin 1=NCS)
    assert "U10.8" in nets["P3V3_MAIN"] and "U10.4" in nets["GND"]
    assert "U10.6" in nets["FLASH_SCK"] and "U10.1" in nets["FLASH_NCS"]

    # FDCAN3 Dual SPDT switch U13 (TS3A24157) must route BOTH RX and TX
    assert "U13.3" in nets["FDCAN3_RX"] and "U13.9" in nets["FDCAN3_TX"]
    assert "U13.5" in nets["CAN3_MUX_RX"] and "U13.7" in nets["CAN3_MUX_TX"]
    assert "U13.2" in nets["SWCAN_RX"] and "U13.10" in nets["SWCAN_TX"]

    # Real 16-pad USB-C (TYPE-C-31-M-12) 5.1k CC pull-downs + U15 FSUSB42MUX 2:1 USB switch (SEL=0 -> U2 ESP32-S3, SEL=1 -> U1 STM32)
    assert "R20.2" in nets["GND"] and "R21.2" in nets["GND"]
    assert "J2.A6" in nets["USB_CONN_DP"] and "J2.B6" in nets["USB_CONN_DP"]
    assert "J2.A7" in nets["USB_CONN_DM"] and "J2.B7" in nets["USB_CONN_DM"]
    assert "U15.3" in nets["USB_CONN_DP"] and "U15.4" in nets["USB_CONN_DM"]
    assert "U15.7" in nets["ESP_USB_DP"] and "U15.6" in nets["ESP_USB_DM"]
    assert "U2.24" in nets["ESP_USB_DP"] and "U2.23" in nets["ESP_USB_DM"]
    assert "U15.9" in nets["USB_FS_DP"] and "U15.8" in nets["USB_FS_DM"]
    assert "U15.2" in nets["USB_MUX_SEL"] and "R47.1" in nets["USB_MUX_SEL"] and "R47.2" in nets["GND"]

    # ESP32-S3 native SPI2 (FSPI) IOMUX + 2-pin hardware handshake + open-drain NRST buffer (Q12)
    assert "U2.14" in nets["ESP_SPI_NSS"] and "U2.15" in nets["ESP_SPI_MOSI"]
    assert "U2.16" in nets["ESP_SPI_SCK"] and "U2.17" in nets["ESP_SPI_MISO"]
    assert "U2.8" in nets["ESP_IRQ"] and "U2.9" in nets["ESP_HANDSHAKE"]
    assert "Q12.3" in nets["MCU_NRST"] and "U2.20" not in nets["MCU_NRST"], "ESP32 must NOT wire directly to MCU_NRST!"

    # J3 Tag-Connect TC2030 SWD debug access (SWDIO, SWCLK, SWO, NRST, VTREF, GND)
    assert "J3.2" in nets["SWDIO"] and "U1.72" in nets["SWDIO"]
    assert "J3.4" in nets["SWCLK"] and "U1.76" in nets["SWCLK"]
    assert "J3.6" in nets["SWO"] and "U1.89" in nets["SWO"]
    assert "J3.3" in nets["MCU_NRST"] and "J3.1" in nets["P3V3_MCU"] and "J3.5" in nets["GND"]

    # Open-drain RX pull-ups (R64 KLINE_RX, R65 LLINE_RX, R66 SWCAN_RX) & Q11 gate pull-down (R67)
    assert "R64.2" in nets["KLINE_RX"] and "R64.1" in nets["P3V3_MCU"]
    assert "R65.2" in nets["LLINE_RX"] and "R65.1" in nets["P3V3_MCU"]
    assert "R66.2" in nets["SWCAN_RX"] and "R66.1" in nets["P3V3_MCU"]
    assert "R67.1" in nets["DOIP_ACT_5V_EN"] and "R67.2" in nets["GND"]

    # High-side VBAT divider (Q17), high-side K-Line 2x1k=500R/0.5W (Q13/R44A/R44B), P3V3 ideal-OR (Q14/Q15 gated by P3V3_MAIN_EN), BZ1 driver (Q16/D18), and active J1850 VPW/PWM TX (Q18-Q21)
    assert "Q17.2" in nets["VBAT_PROT"] and "Q13.2" in nets["VBAT_PROT"] and "Q19.2" in nets["VBAT_PROT"]
    assert "R44A.1" in nets["KLINE_PU_HS"] and "R44B.1" in nets["KLINE_PU_HS"]
    assert "Q14.2" in nets["P3V3_MCU"] and "Q14.3" in nets["P3V3_MAIN"] and "R54.1" in nets["P3V3_MAIN_EN"]
    assert "Q18.2" in nets["P5V_MAIN"] and "Q21.1" in nets["J1850_TX_VPW"] and "FEPS_18V_EN" not in nets
    assert "Q16.1" in nets["BUZZER_PWM"] and "BZ1.1" not in nets["BUZZER_PWM"] and "BZ1.2" not in nets["BUZZER_PWM"]
    assert "D18.1" in nets["BZ1_POS"] and "D18.2" in nets["BZ1_NEG"]
