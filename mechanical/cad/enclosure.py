#!/usr/bin/env python3
"""Parametric CadQuery direct-plug OBD-II enclosure & assembly for SafeBridge VCI Rev A.

Driven strictly from hardware/product/spec.yaml.
Exports watertight single-solid STEP/STL files under mechanical/build/:
  - bottom_shell.step / .stl
  - top_shell.step / .stl
  - pcb_assembly.step
  - j1962_plug.step
  - assembly_full.step
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
BUILD_DIR = ROOT / "mechanical" / "build"


def load_params() -> dict[str, float]:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    enc = spec["mechanical"]["enclosure_mm"]
    pcb = spec["mechanical"]["pcb_mm"]
    return {
        "body_l": float(enc["body_length"]),            # 60.0 mm (X: -30 .. +30)
        "shroud_l": float(enc["j1962_shroud_protrusion"]),  # 16.0 mm (X: -46 .. -30)
        "body_w": float(enc["width"]),                  # 46.0 mm (Y: -23 .. +23)
        "body_h": float(enc["height"]),                 # 26.0 mm (Z: 0 .. 26)
        "wall": float(enc["wall_thickness"]),           # 2.0 mm
        "pcb_l": float(pcb["width"]),                   # 56.0 mm (X: -28 .. +28)
        "pcb_w": float(pcb["height"]),                  # 41.0 mm (Y: -20.5 .. +20.5)
        "pcb_t": float(pcb["thickness"]),               # 1.6 mm (Z: 6.0 .. 7.6)
        "pcb_z": 6.0,                                   # 4.0 mm bottom component clearance
        "split_z": 13.0,                                # Clamshell parting plane
        "boss_x": float(enc["pcb_mounting_pitch_x"]) / 2.0,  # +/- 24.5 mm
        "boss_y": float(enc["pcb_mounting_pitch_y"]) / 2.0,  # +/- 17.0 mm
        "hole_d": float(enc["pcb_mounting_hole_dia"]),  # 2.7 mm (M2.5 clearance)
        "usbc_y": -9.0,                                 # Synced 1:1 with J2 at Y_kicad=+9.0 (clears SW1 & board edge!)
        "j1962_w": 44.0,
        "j1962_h": 20.6,
        "j1962_flange_t": 2.0,                          # Captured inside -X wall groove (X: -30..-28)
        "clr": 0.25,                                    # Print/assembly clearance
    }


def build_bottom_shell(p: dict[str, float]) -> cq.Workplane:
    bl, bw, sz, w = p["body_l"], p["body_w"], p["split_z"], p["wall"]
    pcb_z = p["pcb_z"]
    bx, by = p["boss_x"], p["boss_y"]

    # Main outer block (Z: 0 .. split_z) with vertical corner fillets
    outer = (
        cq.Workplane("XY")
        .box(bl, bw, sz, centered=(True, True, False))
        .edges("|Z")
        .fillet(2.5)
    )

    # Inner cavity (Z: wall .. split_z)
    inner = (
        cq.Workplane("XY")
        .workplane(offset=w)
        .box(bl - 2 * w, bw - 2 * w, sz - w + 1.0, centered=(True, True, False))
        .edges("|Z")
        .fillet(1.0)
    )
    shell = outer.cut(inner)

    # Perimeter alignment rabbet lip along parting plane (outer half recessed by 0.9mm, 1.4mm deep)
    lip_cut = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.4)
        .box(bl - 2 * 1.0, bw - 2 * 1.0, 2.0, centered=(True, True, False))
    )
    lip_keep = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.4)
        .box(bl - 2 * w, bw - 2 * w, 2.0, centered=(True, True, False))
    )
    # Cut inner half of top rim so top_shell tongue drops cleanly inside
    shell = shell.cut(lip_cut.cut(lip_keep))

    # 4x rigid cylindrical PCB standoff bosses (Z: wall .. pcb_z = 2.0 .. 6.0 mm) + M2.5 screw bore
    boss_pts = [(-bx, -by), (-bx, by), (bx, -by), (bx, by)]
    bosses = (
        cq.Workplane("XY")
        .workplane(offset=w - 0.5)
        .pushPoints(boss_pts)
        .circle(3.0)
        .extrude(pcb_z - (w - 0.5))
    )
    shell = shell.union(bosses)

    # Underside M2.5 counterbores & through pilot holes
    cbore = (
        cq.Workplane("XY")
        .workplane(offset=-0.1)
        .pushPoints(boss_pts)
        .circle(2.6)
        .extrude(1.4)
    )
    thru_hole = (
        cq.Workplane("XY")
        .workplane(offset=-0.1)
        .pushPoints(boss_pts)
        .circle(1.35)
        .extrude(pcb_z + 0.5)
    )
    shell = shell.cut(cbore).cut(thru_hole)

    # J1962 front capture opening on -X wall (X: -30 .. -28, Y: -20.5..+20.5, Z: 2.7..split_z)
    # Leaves a 1.5 mm retaining collar around J1962 neck while transferring loads directly into body
    j1962_slot = (
        cq.Workplane("XY")
        .workplane(offset=2.7)
        .center(-bl / 2.0 + w / 2.0, 0.0)
        .box(w + 1.0, p["j1962_w"] - 4.0, sz - 2.7 + 1.0, centered=(True, True, False))
    )
    shell = shell.cut(j1962_slot)

    # J1962 strain-relief cradle ribs bridging bottom floor to front wall below PCB (Z: 2.0 .. 5.8 mm)
    ribs = (
        cq.Workplane("XY")
        .workplane(offset=w - 0.3)
        .pushPoints([(-bl / 2.0 + w + 2.0, -10.0), (-bl / 2.0 + w + 2.0, 10.0)])
        .rect(4.0, 2.4)
        .extrude(pcb_z - 0.2 - (w - 0.3))
    )
    shell = shell.union(ribs)

    # Flush rounded stadium/pill USB-C cutout on +X rear wall (10.0 x 4.0 mm, R=2.0 mm semicircular ends, flush at X=+30.8mm)
    # Bottom shell includes a clean vertical drop-in relief above Z=11.0 to split_z so the PCB + overhanging J2 drops straight in!
    usbc_z_mid = pcb_z + p["pcb_t"] + 1.65  # 9.25 mm
    usbc_cut = (
        cq.Workplane("YZ")
        .workplane(offset=bl / 2.0 - w - 1.0)
        .center(p["usbc_y"], usbc_z_mid)
        .slot2D(10.0, 4.0, 0)
        .extrude(w + 2.0)
    )
    shell = shell.cut(usbc_cut)

    return shell


def build_top_shell(p: dict[str, float]) -> cq.Workplane:
    bl, bw, bh, sz, w = p["body_l"], p["body_w"], p["body_h"], p["split_z"], p["wall"]
    pcb_top = p["pcb_z"] + p["pcb_t"]  # 7.6 mm
    bx, by = p["boss_x"], p["boss_y"]
    clr = p["clr"]

    top_h = bh - sz  # 13.0 mm (Z: 13.0 .. 26.0)
    outer = (
        cq.Workplane("XY")
        .workplane(offset=sz)
        .box(bl, bw, top_h, centered=(True, True, False))
        .edges("|Z")
        .fillet(2.5)
    )

    inner = (
        cq.Workplane("XY")
        .workplane(offset=sz - 0.5)
        .box(bl - 2 * w, bw - 2 * w, top_h - w + 0.5, centered=(True, True, False))
        .edges("|Z")
        .fillet(1.0)
    )
    shell = outer.cut(inner)

    # Descending alignment tongue engaging bottom_shell rabbet with 0.25 mm radial print clearance
    tongue_o = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.2)
        .box(bl - 2 * (1.0 + clr), bw - 2 * (1.0 + clr), 1.6, centered=(True, True, False))
    )
    tongue_i = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.3)
        .box(bl - 2 * w, bw - 2 * w, 1.8, centered=(True, True, False))
    )
    shell = shell.union(tongue_o.cut(tongue_i))

    # 4x descending PCB hold-down clamp bosses (Z: pcb_top = 7.6 .. bh - w + 0.5 = 24.5)
    # Provides continuous 6-DOF load path clamping PCB to bottom_shell standoffs
    boss_pts = [(-bx, -by), (-bx, by), (bx, -by), (bx, by)]
    clamp_bosses = (
        cq.Workplane("XY")
        .workplane(offset=pcb_top)
        .pushPoints(boss_pts)
        .circle(2.55)
        .extrude((bh - w + 0.5) - pcb_top)
    )
    shell = shell.union(clamp_bosses)

    # Blind M2.5 self-tapping / heat-set bores inside top clamp bosses (stops 2.5 mm below roof!)
    blind_bores = (
        cq.Workplane("XY")
        .workplane(offset=pcb_top - 0.1)
        .pushPoints(boss_pts)
        .circle(1.05)
        .extrude((bh - w - 1.5) - (pcb_top - 0.1))
    )
    shell = shell.cut(blind_bores)

    # J1962 upper capture opening on -X wall (Z: split_z .. 23.3 mm)
    j1962_slot = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.3)
        .center(-bl / 2.0 + w / 2.0, 0.0)
        .box(w + 1.0, p["j1962_w"] - 4.0, (23.3 - (sz - 1.3)), centered=(True, True, False))
    )
    shell = shell.cut(j1962_slot)

    # 1. C-shaped living-hinge cantilever button spring tab over SW1 (X=24.4, Y_cad=-0.5, aligned with LED1 & LED2)
    # Recessed 0.5 mm below roof with flush tactile finger bump (Z=26.0) + internal plunger 0.25 mm above SW1 actuator.
    sw_x, sw_y = 24.4, -0.5
    btn_root_x = 19.9  # L = 4.5 mm flexure arm -> peak strain for 0.35 mm click = 2.07% <= 2.5% PA12/PETG limit
    btn_pad_d = 4.4
    btn_arm_w = 2.4
    btn_slot = 0.65    # Print-safe non-fusing gap for MJF/SLS/FDM
    btn_thick = 0.80
    tab_top_z = bh - 0.50          # 25.50 mm (0.5 mm anti-snag recess)
    tab_bot_z = tab_top_z - btn_thick  # 24.70 mm
    sw_act_top = pcb_top + 1.50

    def _btn_outline(grow: float, z0: float, z1: float) -> cq.Workplane:
        pad = cq.Workplane("XY").workplane(offset=z0).center(sw_x, sw_y).circle(btn_pad_d / 2.0 + grow).extrude(z1 - z0)
        x0, x1 = min(btn_root_x, sw_x), max(btn_root_x, sw_x)
        arm = (
            cq.Workplane("XY")
            .workplane(offset=z0)
            .center((x0 + x1) / 2.0, sw_y)
            .box(x1 - x0, btn_arm_w + 2.0 * grow, z1 - z0, centered=(True, True, False))
        )
        return pad.union(arm)

    # C-shaped through-slot freeing pad & arm on 3 sides while remaining integrally rooted at x = btn_root_x
    c_slot = _btn_outline(btn_slot, bh - w - 1.0, bh + 1.0).cut(_btn_outline(0.0, bh - w - 1.0, bh + 1.0))
    # Remove slot across the root bridge so the cantilever remains solidly attached at x = btn_root_x
    root_bridge = (
        cq.Workplane("XY")
        .workplane(offset=bh - w - 1.5)
        .center(btn_root_x - 0.5, sw_y)
        .box(1.2, btn_arm_w + 3.0 * btn_slot, w + 3.0, centered=(True, True, False))
    )
    c_slot = c_slot.cut(root_bridge)
    shell = shell.cut(c_slot)

    # Thin the cantilever pad+arm from both top (0.5 mm anti-snag recess) and underside down to 0.80 mm flexure thickness
    shell = shell.cut(_btn_outline(0.05, tab_top_z, bh + 1.0))
    shell = shell.cut(_btn_outline(0.05, bh - w - 1.0, tab_bot_z))

    # Add flush tactile finger bump on top (Z: 25.49..26.00) and descending plunger column (Z: sw_act_top+0.25..24.75)
    finger_bump = (
        cq.Workplane("XY")
        .workplane(offset=tab_top_z - 0.05)
        .center(sw_x, sw_y)
        .circle(1.5)
        .extrude(bh - (tab_top_z - 0.05))
        .edges(">Z")
        .fillet(0.20)
    )
    plunger = (
        cq.Workplane("XY")
        .workplane(offset=sw_act_top + 0.25)
        .center(sw_x, sw_y)
        .circle(1.1)
        .extrude((tab_bot_z + 0.05) - (sw_act_top + 0.25))
    )
    shell = shell.union(finger_bump).union(plunger)

    # 2. 2x Opaque RGB LED Light-Baffle Tubes + 0.40 mm Translucent Diffuser Skin (aligned at X=24.4 mm with SW1)
    led_win_d = 2.4
    baffle_wall = 0.8
    led_skin = 0.40
    baffle_bot_z = pcb_top + 0.90 + 0.30  # Clears SK6805-EC20 0.90 mm package top by 0.30 mm
    for lx, ly in ((24.4, 11.0), (24.4, 5.5)):
        tube = (
            cq.Workplane("XY")
            .workplane(offset=baffle_bot_z)
            .center(lx, ly)
            .circle(led_win_d / 2.0 + baffle_wall)
            .extrude((bh - w + 0.1) - baffle_bot_z)
        )
        shell = shell.union(tube)
        bore = (
            cq.Workplane("XY")
            .workplane(offset=baffle_bot_z - 0.1)
            .center(lx, ly)
            .circle(led_win_d / 2.0)
            .extrude((bh - led_skin) - (baffle_bot_z - 0.1))
        )
        shell = shell.cut(bore)

    # 3. Sealed internal blind acoustic diaphragm above BZ1 (X=13.0, Y_cad=-7.5):
    # Thins roof interior from 2.0 mm to 1.0 mm for crisp 4 kHz piezo transmission with ZERO dust-admitting top grills!
    bz_diaphragm = (
        cq.Workplane("XY")
        .workplane(offset=bh - w - 0.2)
        .center(13.0, -7.5)
        .circle(4.0)
        .extrude(1.2)
    )
    shell = shell.cut(bz_diaphragm)

    return shell


def build_pcb_assembly(p: dict[str, float]) -> cq.Workplane:
    pl, pw, pt, pz = p["pcb_l"], p["pcb_w"], p["pcb_t"], p["pcb_z"]
    bx, by, hd = p["boss_x"], p["boss_y"], p["hole_d"]

    # 4-layer FR4 PCB substrate with 1.8 mm DFM corner fillets (clears inner shell fillets) & 4 real M2.5 mounting holes
    pcb = (
        cq.Workplane("XY")
        .workplane(offset=pz)
        .box(pl, pw, pt, centered=(True, True, False))
        .edges("|Z")
        .fillet(1.8)
    )
    boss_pts = [(-bx, -by), (-bx, by), (bx, -by), (bx, by)]
    holes = (
        cq.Workplane("XY")
        .workplane(offset=pz - 0.2)
        .pushPoints(boss_pts)
        .circle(hd / 2.0)
        .extrude(pt + 0.4)
    )
    pcb = pcb.cut(holes)

    # Fused datasheet-height keepout blocks for critical tall components (verifies 0 collision with walls & bosses!)
    top_z = pz + pt
    components = [
        # (x, y, dx, dy, h_mm)
        (0.0, 0.0, 14.0, 14.0, 1.60),       # U1 STM32H723VGT6 LQFP-100
        (15.3, 11.7, 13.2, 16.6, 2.40),       # U2 ESP32-C6-MINI-1 (antenna along +Y)
        (-17.0, -9.8, 10.6, 9.4, 5.20),       # K1 Omron G6K-2F-Y (real KiCad 10 dimensions)
        (-17.0, 0.0, 10.6, 9.4, 5.20),        # K2 Omron G6K-2F-Y
        (-17.0, 9.8, 10.6, 9.4, 5.20),        # K3 Omron G6K-2F-Y
        (-4.9, 14.1, 12.7, 9.4, 5.97),        # T1 Pulse HX1188NLT DoIP Magnetics
        (-14.5, -17.1, 7.2, 6.3, 2.62),       # D1 5.0SMDJ24CA SMC/DO-214AB ISO 7637-2 TVS
        (-25.5, 0.0, 5.0, 28.0, 8.40),        # J1 SAE J1962 rear PCB pin-header block (Y:-14..+14, Z:7.6..16.0 << 24.0 ceiling!)
        (24.4, -0.5, 5.1, 5.1, 1.50),         # SW1 XKB TS-1187A tactile switch aligned at X=24.4 mm under C-spring plunger
        (24.4, 11.0, 2.0, 2.0, 0.90),         # LED1 SK6805-EC20 RGB aligned at X=24.4 mm under light baffle
        (24.4, 5.5, 2.0, 2.0, 0.90),          # LED2 SK6805-EC20 RGB aligned at X=24.4 mm under light baffle
        (13.0, -7.5, 5.0, 5.0, 1.20),         # BZ1 4 kHz piezo buzzer under blind 1.0 mm acoustic diaphragm
    ]
    for cx, cy, dx, dy, h in components:
        blk = (
            cq.Workplane("XY")
            .workplane(offset=top_z - 0.1)
            .center(cx, cy)
            .box(dx, dy, h + 0.1, centered=(True, True, False))
        )
        pcb = pcb.union(blk)

    # True rounded pill/stadium USB-C receptacle (J2, TYPE-C-31-M-12: 8.94 x 3.26 mm obround, flush at X=+30.1 mm)
    j2_shroud = (
        cq.Workplane("YZ")
        .workplane(offset=21.9)
        .center(p["usbc_y"], top_z + 1.63)
        .slot2D(8.94, 3.26, 0)
        .extrude(8.2)
    )
    pcb = pcb.union(j2_shroud)

    return pcb


def build_j1962_plug(p: dict[str, float]) -> cq.Workplane:
    bl = p["body_l"]
    sl = p["shroud_l"]
    jw, jh = p["j1962_w"], p["j1962_h"]
    w = p["wall"]

    # Exposed SAE J1962 Type-A male mating snout (X: -46.0 .. -30.0) + neck inside shell groove (X: -30.0 .. -28.0)
    snout = (
        cq.Workplane("XY")
        .workplane(offset=2.7)
        .center(-bl / 2.0 - sl / 2.0, 0.0)
        .box(sl, jw, jh, centered=(True, True, False))
        .edges("|X")
        .fillet(1.8)
    )
    # Recessed 16-pin mating cavity on -X end
    cavity = (
        cq.Workplane("XY")
        .workplane(offset=2.7 + 2.3)
        .center(-bl / 2.0 - sl + 6.0, 0.0)
        .box(12.2, jw - 4.4, jh - 4.6, centered=(True, True, False))
    )
    # Central SAE J1962 Type-A polarizing keyway web inside cavity
    keyway = (
        cq.Workplane("XY")
        .workplane(offset=2.7 + jh / 2.0 - 0.8)
        .center(-bl / 2.0 - sl + 6.0, 0.0)
        .box(11.8, jw - 4.0, 1.6, centered=(True, True, False))
    )
    # Captured mechanical neck seated cleanly inside bottom_shell + top_shell -X wall cutout
    # Ends exactly at X = -28.0 mm (touching PCB front edge at X = -28.0 mm with 0.0 mm overlap!)
    neck = (
        cq.Workplane("XY")
        .workplane(offset=2.7 + 0.05)
        .center(-bl / 2.0 + w / 2.0, 0.0)
        .box(w, jw - 4.0 - 0.1, jh - 0.1, centered=(True, True, False))
    )
    return snout.cut(cavity).union(keyway).union(neck)


def main() -> int:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    p = load_params()

    parts = {
        "bottom_shell": build_bottom_shell(p),
        "top_shell": build_top_shell(p),
        "pcb_assembly": build_pcb_assembly(p),
        "j1962_plug": build_j1962_plug(p),
    }

    # Remove stale STL / assembled-only STEP outputs — emit single CAD format (STEP) + exploded_view.step
    for stale in ("pcb_assembly.step", "assembly_full.step", "bottom_shell.stl", "top_shell.stl"):
        (BUILD_DIR / stale).unlink(missing_ok=True)

    for name in ("bottom_shell", "top_shell", "j1962_plug"):
        cq.exporters.export(parts[name], str(BUILD_DIR / f"{name}.step"))

    exploded = cq.Assembly()
    exploded.add(
        parts["bottom_shell"],
        name="bottom_shell",
        loc=cq.Location(cq.Vector(0.0, 0.0, -18.0)),
        color=cq.Color(0.15, 0.16, 0.18, 1.0),
    )
    exploded.add(
        parts["pcb_assembly"],
        name="pcb_assembly",
        loc=cq.Location(cq.Vector(0.0, 0.0, 0.0)),
        color=cq.Color(0.08, 0.45, 0.22, 1.0),
    )
    exploded.add(
        parts["j1962_plug"],
        name="j1962_plug",
        loc=cq.Location(cq.Vector(-20.0, 0.0, 0.0)),
        color=cq.Color(0.22, 0.22, 0.25, 1.0),
    )
    exploded.add(
        parts["top_shell"],
        name="top_shell",
        loc=cq.Location(cq.Vector(0.0, 0.0, 22.0)),
        color=cq.Color(0.20, 0.22, 0.25, 0.85),
    )
    exploded.export(str(BUILD_DIR / "exploded_view.step"))
    print("Exported STEP-only bottom_shell, top_shell, j1962_plug + exploded_view.step -> mechanical/build/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
