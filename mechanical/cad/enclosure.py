#!/usr/bin/env python3
"""Parametric CadQuery 3-Part Wide-Top Exo-Visor Direct-Plug OBD-II Enclosure for SafeBridge VCI Rev A.

Driven strictly from hardware/product/spec.yaml and the OBD2-Shop 110169 (SAE J1962 Type-A)
manufacturer mechanical drawing (obd2-shop.eu/files/plug_pcb_tth_drawing.jpg):
  - Ultra-slim 88.9 x 46.8 x 21.4 mm wide-top trapezoidal profile (wide PIN 1-8 side on TOP,
    never upside down; only 1.8 mm below & 1.6 mm above the 18.0 mm OBD-II connector corpus).
  - 360-degree corpus crevice capture: 1.56 mm enclosure front collar locks directly into the
    connector's 1.70 mm retention groove (34.0 x 14.5 mm floor, 2.60 mm rear flange) — zero gap,
    zero mechanical load on the 16 THT solder pins.
  - 3 separate printable colored solids (zero epoxy, zero purge waste):
      1. bottom_shell.step  — Night Graphite wide-top base chassis (M2.5 counterbores, flush USB-C)
      2. top_shell.step     — Matte White flush optical core (0.45 mm RGB shine-through diffuser,
                              C-spring SW1, sealed 1.0 mm BZ1 diaphragm + Braun dots, blind M2.5 bosses)
      3. orange_visor.step  — Thin 1.05 mm glued Signal Orange (#F05A1A) U-Visor frame flush with
                              White top & rear wall, debossed "SafeBridge VCI" on front brow
                              (pass --unbranded for LEG-7 unbranded commercial EVT prints).
  - Plus reference j1962_plug.step (exact OBD2-Shop 110169 wide-top corpus) and exploded_view.step.
"""

from __future__ import annotations

import argparse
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
    pcb_z = 3.85
    pcb_t = float(pcb["thickness"])  # 1.60 mm
    pcb_top = pcb_z + pcb_t          # 5.45 mm
    j_z_bot = 1.80                   # 0.40 mm above 1.40 mm floor (lower pin arm at 6.30 > 5.45 F.Cu!)
    j_z_top = j_z_bot + 18.00        # 19.80 mm (exact OBD2-Shop 110169 18.0 mm corpus height)
    x_pcb_front = -float(pcb["width"]) / 2.0  # -33.00 mm (66.0 mm PCB)
    x_rear_face = x_pcb_front - 0.20          # -33.20 mm (0.20 mm clear of PCB front edge)
    x_crevice_back = x_rear_face - 2.60       # -35.80 mm (2.60 mm rear retention flange)
    x_front_wall = x_crevice_back - 1.70      # -37.50 mm (1.70 mm 360-deg retention crevice)
    shroud_l = float(enc["j1962_shroud_protrusion"])  # 16.20 mm
    x_rear_wall = float(pcb["width"]) / 2.0 + 2.20    # +35.20 mm (flush w/ J2 USB-C at X = +35.10 mm)
    return {
        "body_l": x_rear_wall - x_front_wall,           # 62.70 mm
        "shroud_l": shroud_l,                           # 16.20 mm
        "body_w": float(enc["width"]),                  # 46.80 mm (wide-top shoulder)
        "body_h": float(enc["height"]),                 # 21.40 mm (flush top)
        "wall": float(enc["wall_thickness"]),           # 2.00 mm
        "floor_t": float(enc.get("floor_thickness", 1.4)),  # 1.40 mm
        "pcb_l": float(pcb["width"]),                   # 56.00 mm (X: -28..+28)
        "pcb_w": float(pcb["height"]),                  # 41.00 mm (Y: -20.5..+20.5)
        "pcb_t": pcb_t,
        "pcb_z": pcb_z,
        "pcb_top": pcb_top,
        "split_z": 11.40,                               # Mid-crevice & cleanly above USB-C (5.08..9.08)
        "boss_x": float(enc["pcb_mounting_pitch_x"]) / 2.0,  # +/- 24.5 mm
        "boss_y": float(enc["pcb_mounting_pitch_y"]) / 2.0,  # +/- 17.0 mm
        "hole_d": float(enc["pcb_mounting_hole_dia"]),  # 2.70 mm
        "usbc_y": -9.0,                                 # Synced 1:1 with J2 at Y_kicad = +9.0
        "clr": 0.25,
        "glue_clr": 0.15,
        "skin_t": 1.05,                                 # Thin glued Signal Orange U-Visor skin
        "x_pcb_front": x_pcb_front,
        "x_rear_face": x_rear_face,
        "x_crevice_back": x_crevice_back,
        "x_front_wall": x_front_wall,
        "x_snout_tip": x_front_wall - shroud_l,         # -48.70 mm
        "x_rear_wall": x_rear_wall,
        "j_z_bot": j_z_bot,
        "j_z_top": j_z_top,
        "j_z_knee": j_z_bot + 11.60,                    # 13.40 mm
        "j_crev_z_bot": j_z_bot + 1.75,                 # 3.55 mm (14.5 mm crevice floor height)
        "j_crev_z_top": j_z_top - 1.75,                 # 18.05 mm
        "y_floor": 20.80,                               # 41.6 mm narrow tapered base
        "y_pcb": 22.70,                                 # 45.4 mm at PCB floor (2.2 mm wall outside 41 mm PCB)
        "y_top": float(enc["width"]) / 2.0,             # 23.40 mm (46.8 mm wide top matching J1962!)
        "cavity_w": 42.00,                              # 42.0 mm inner PCB Y cavity (0.5 mm/side clearance)
    }


def _wide_top_trap_pts(
    y_bot: float, y_top: float, z_bot: float, z_knee: float, z_top: float
) -> list[tuple[float, float]]:
    """Authentic SAE J1962 wide-on-top / narrow-on-bottom trapezoidal YZ profile."""
    return [
        (-y_bot, z_bot),
        (y_bot, z_bot),
        (y_top, z_knee),
        (y_top, z_top),
        (-y_top, z_top),
        (-y_top, z_knee),
    ]


def _crevice_cutout_solid(p: dict[str, float]) -> cq.Workplane:
    """Boolean cutout leaving a 1.56 mm front collar clamped 360-deg inside OBD2-Shop 110169's 1.70 mm groove."""
    crev_bore_pts = _wide_top_trap_pts(
        14.42, 17.12, p["j_crev_z_bot"] - 0.12, p["j_z_knee"] - 0.6, p["j_crev_z_top"] + 0.12
    )
    crev_bore = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_front_wall"] - 2.0)
        .polyline(crev_bore_pts)
        .close()
        .extrude(5.0)
    )
    flange_pkt_pts = _wide_top_trap_pts(
        17.58, 20.85, p["j_z_bot"] - 0.15, p["j_z_knee"], p["j_z_top"] + 0.15
    )
    flange_pkt = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_crevice_back"] - 0.06)
        .polyline(flange_pkt_pts)
        .close()
        .extrude(3.0)
    )
    front_trim = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_front_wall"] - 3.0)
        .polyline(flange_pkt_pts)
        .close()
        .extrude(3.06)
    )
    return crev_bore.union(flange_pkt).union(front_trim)


def _build_master_hull(p: dict[str, float], inset_xy: float = 0.0, inset_top: float = 0.0) -> cq.Workplane:
    """Unified slim wide-top trapezoidal master hull (ruled loft of rounded-corner sections)."""
    x0 = p["x_front_wall"] + inset_xy
    x1 = p["x_rear_wall"] - inset_xy
    cx = (x0 + x1) / 2.0
    lx = x1 - x0
    yf = p["y_floor"] - inset_xy
    yp = p["y_pcb"] - inset_xy
    yt = p["y_top"] - inset_xy
    zt = p["body_h"] - inset_top
    r_xy = max(0.8, 2.6 - inset_xy)

    def _sk(half_y: float) -> cq.Sketch:
        return cq.Sketch().rect(lx, 2.0 * half_y).vertices().fillet(r_xy)

    w_bot = (
        cq.Workplane("XY")
        .workplane(offset=0.0)
        .center(cx, 0.0)
        .placeSketch(_sk(yf), _sk(yp).moved(cq.Location(cq.Vector(0, 0, p["pcb_z"]))))
        .loft(ruled=True)
    )
    w_mid = (
        cq.Workplane("XY")
        .workplane(offset=p["pcb_z"])
        .center(cx, 0.0)
        .placeSketch(_sk(yp), _sk(yt).moved(cq.Location(cq.Vector(0, 0, 13.4 - p["pcb_z"]))))
        .loft(ruled=True)
    )
    w_top = (
        cq.Workplane("XY")
        .workplane(offset=13.4)
        .center(cx, 0.0)
        .placeSketch(_sk(yt))
        .extrude(zt - 13.4)
    )
    return w_bot.union(w_mid).union(w_top).edges(">Z").fillet(1.05).edges("<Z").fillet(0.85)


def _pcb_cavity_box(z0: float, z1: float, p: dict[str, float]) -> cq.Workplane:
    x0 = p["x_pcb_front"] - 0.20
    x1 = p["x_rear_wall"] - p["wall"]
    return (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center((x0 + x1) / 2.0, 0.0)
        .box(x1 - x0, p["cavity_w"], z1 - z0, centered=(True, True, False))
        .edges("|Z")
        .fillet(1.4)
    )


def build_bottom_shell(p: dict[str, float]) -> cq.Workplane:
    """Part 1 (Night Graphite): Wide-top lower chassis, 360-deg J1962 crevice lock, M2.5 bosses, flush USB-C."""
    sz, w, ft = p["split_z"], p["wall"], p["floor_t"]
    bx, by = p["boss_x"], p["boss_y"]

    master = _build_master_hull(p, inset_xy=0.0, inset_top=0.0)
    bot_clip = cq.Workplane("XY").workplane(offset=-1.0).box(150.0, 80.0, sz + 1.0, centered=(True, True, False))
    shell = master.intersect(bot_clip).cut(_pcb_cavity_box(ft, sz + 0.8, p))

    # Perimeter alignment rabbet lip along SPLIT_Z
    x0, x1 = p["x_pcb_front"] - 0.20, p["x_rear_wall"] - w
    cx_cav, len_cav, bw_cav = (x0 + x1) / 2.0, x1 - x0, p["cavity_w"]
    lip_cut = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.2)
        .center(cx_cav, 0.0)
        .box(len_cav + 2.0, bw_cav + 2.0, 1.8, centered=(True, True, False))
    )
    lip_keep = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.2)
        .center(cx_cav, 0.0)
        .box(len_cav, bw_cav, 1.8, centered=(True, True, False))
    )
    shell = shell.cut(lip_cut.cut(lip_keep))

    # 4x rigid cylindrical PCB standoff bosses (Z: floor_t-0.3 .. pcb_z = 3.85 mm) + M2.5 counterbores
    boss_pts = [(-bx, -by), (-bx, by), (bx, -by), (bx, by)]
    bosses = (
        cq.Workplane("XY")
        .workplane(offset=ft - 0.3)
        .pushPoints(boss_pts)
        .circle(2.85)
        .extrude(p["pcb_z"] - (ft - 0.3))
    )
    cbore = cq.Workplane("XY").workplane(offset=-0.1).pushPoints(boss_pts).circle(2.50).extrude(1.25)
    thru_hole = cq.Workplane("XY").workplane(offset=-0.1).pushPoints(boss_pts).circle(1.35).extrude(p["pcb_z"] + 0.5)
    shell = shell.union(bosses).cut(cbore).cut(thru_hole)

    # Exact 360-deg OBD2-Shop 110169 retention crevice capture
    shell = shell.cut(_crevice_cutout_solid(p))

    # Flush rounded stadium/pill USB-C cutout on +X rear wall with 0.65 mm blind-mate lead-in bevel
    usbc_z_mid = p["pcb_top"] + 1.65  # 7.10 mm
    usbc_cut = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_rear_wall"] - w - 1.0)
        .center(p["usbc_y"], usbc_z_mid)
        .slot2D(10.0, 4.0, 0)
        .extrude(w + 3.0)
    )
    funnel = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_rear_wall"] - 0.65)
        .center(p["usbc_y"], usbc_z_mid)
        .slot2D(10.0, 4.0, 0)
        .workplane(offset=0.95)
        .slot2D(11.4, 5.4, 0)
        .loft(ruled=True)
    )
    return shell.cut(usbc_cut).cut(funnel)


def build_top_shell(p: dict[str, float]) -> cq.Workplane:
    """Part 2 (Matte White): Flush Z=21.40 mm optical core (RGB diffuser, SW1 C-spring, BZ1 diaphragm, bosses)."""
    bh, sz, w = p["body_h"], p["split_z"], p["wall"]
    bx, by, clr = p["boss_x"], p["boss_y"], p["clr"]
    recess = p["skin_t"] + p["glue_clr"]  # 1.20 mm step-shelf receiving glued 1.05 mm Signal Orange U-Visor
    shelf_z = bh - recess                 # 20.20 mm

    master = _build_master_hull(p, inset_xy=0.0, inset_top=0.0)
    recessed_master = _build_master_hull(p, inset_xy=recess, inset_top=recess)

    top_clip = cq.Workplane("XY").workplane(offset=sz).box(150.0, 80.0, bh - sz + 2.0, centered=(True, True, False))
    rim_clip = cq.Workplane("XY").workplane(offset=sz).box(150.0, 80.0, 1.15, centered=(True, True, False))
    collar_clip = (
        cq.Workplane("XY")
        .workplane(offset=sz)
        .center((p["x_front_wall"] + p["x_crevice_back"] + 0.2) / 2.0, 0.0)
        .box(2.5, 80.0, shelf_z - sz, centered=(True, True, False))
    )
    # Central Matte White deck rises ALL THE WAY FLUSH to ROOF_Z (21.40 mm) & X_REAR_WALL (+35.20 mm)
    # with crisp 0.15 mm glue/fit clearance inside the Signal Orange U-Visor window (X >= x_front_wall + 12.65, |Y| <= 16.65)!
    x_deck_start = p["x_front_wall"] + 12.65
    center_flush_clip = (
        cq.Workplane("XY")
        .workplane(offset=sz)
        .center((x_deck_start + p["x_rear_wall"] + 2.0) / 2.0, 0.0)
        .box((p["x_rear_wall"] + 2.0) - x_deck_start, 33.30, bh - sz + 2.0, centered=(True, True, False))
    )

    white_body = (
        recessed_master.intersect(top_clip)
        .union(master.intersect(rim_clip))
        .union(master.intersect(collar_clip))
        .union(master.intersect(center_flush_clip))
    )
    shell = white_body.cut(_pcb_cavity_box(sz - 0.5, shelf_z - w + 0.25, p))

    # Descending alignment tongue engaging bottom_shell rabbet along sides & rear
    x0, x1 = p["x_pcb_front"] - 0.20, p["x_rear_wall"] - w
    cx_cav, len_cav, bw_cav = (x0 + x1) / 2.0, x1 - x0, p["cavity_w"]
    tongue_o = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.05)
        .center(cx_cav, 0.0)
        .box(len_cav + 2.0 - 2 * clr, bw_cav + 2.0 - 2 * clr, 1.4, centered=(True, True, False))
    )
    tongue_i = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.15)
        .center(cx_cav, 0.0)
        .box(len_cav, bw_cav, 1.6, centered=(True, True, False))
    )
    front_trim = (
        cq.Workplane("XY")
        .workplane(offset=sz - 1.5)
        .center(p["x_pcb_front"] - 1.0, 0.0)
        .box(4.0, 50.0, 3.0, centered=(True, True, False))
    )
    shell = shell.union(tongue_o.cut(tongue_i).cut(front_trim))

    # 4x descending PCB hold-down clamp bosses with blind M2.5 bores (stops >= 3.4 mm below local roof!)
    boss_pts = [(-bx, -by), (-bx, by), (bx, -by), (bx, by)]
    clamp_bosses = (
        cq.Workplane("XY")
        .workplane(offset=p["pcb_top"])
        .pushPoints(boss_pts)
        .circle(2.45)
        .extrude((shelf_z - w + 0.6) - p["pcb_top"])
    )
    blind_bores = (
        cq.Workplane("XY")
        .workplane(offset=p["pcb_top"] - 0.1)
        .pushPoints(boss_pts)
        .circle(1.05)
        .extrude((shelf_z - w - 1.4) - (p["pcb_top"] - 0.1))
    )
    shell = shell.union(clamp_bosses).cut(blind_bores)

    # Exact 360-deg OBD2-Shop 110169 retention crevice capture
    shell = shell.cut(_crevice_cutout_solid(p))

    # 1. C-shaped living-hinge cantilever button spring tab over SW1 (X=29.4, Y=-0.5, flush on Z=21.40 mm!)
    sw_x, sw_y = p["pcb_l"] / 2.0 - 3.6, -0.5  # +29.4 mm on 66 mm PCB
    btn_root_x = sw_x - 4.5  # L = 4.5 mm -> peak strain for 0.35 mm click = 2.07% <= 2.5% limit
    btn_pad_d, btn_arm_w, btn_slot, btn_thick = 4.4, 2.4, 0.65, 0.80
    tab_top_z = bh - 0.50
    tab_bot_z = tab_top_z - btn_thick
    sw_act_top = p["pcb_top"] + 1.50  # 6.95 mm
    cut_bot_z = shelf_z - w - 2.0

    def _btn_outline(grow: float, z0: float, z1: float) -> cq.Workplane:
        pad = cq.Workplane("XY").workplane(offset=z0).center(sw_x, sw_y).circle(btn_pad_d / 2.0 + grow).extrude(z1 - z0)
        x0_b, x1_b = min(btn_root_x, sw_x), max(btn_root_x, sw_x)
        arm = (
            cq.Workplane("XY")
            .workplane(offset=z0)
            .center((x0_b + x1_b) / 2.0, sw_y)
            .box(x1_b - x0_b, btn_arm_w + 2.0 * grow, z1 - z0, centered=(True, True, False))
        )
        return pad.union(arm)

    c_slot = _btn_outline(btn_slot, cut_bot_z, bh + 1.5).cut(_btn_outline(0.0, cut_bot_z, bh + 1.5))
    root_bridge = (
        cq.Workplane("XY")
        .workplane(offset=cut_bot_z - 0.5)
        .center(btn_root_x - 0.5, sw_y)
        .box(1.2, btn_arm_w + 3.0 * btn_slot, (bh - cut_bot_z) + 3.0, centered=(True, True, False))
    )
    shell = shell.cut(c_slot.cut(root_bridge))
    shell = shell.cut(_btn_outline(0.05, tab_top_z, bh + 1.5))
    shell = shell.cut(_btn_outline(0.05, cut_bot_z, tab_bot_z))

    finger_bump = (
        cq.Workplane("XY")
        .workplane(offset=tab_top_z - 0.05)
        .center(sw_x, sw_y)
        .circle(1.55)
        .extrude(bh - (tab_top_z - 0.05))
        .edges(">Z")
        .fillet(0.28)
    )
    plunger = (
        cq.Workplane("XY")
        .workplane(offset=sw_act_top + 0.25)
        .center(sw_x, sw_y)
        .circle(1.1)
        .extrude((tab_bot_z + 0.05) - (sw_act_top + 0.25))
    )
    shell = shell.union(finger_bump).union(plunger)

    # 2. 2x Matte White Light-Baffle Tubes + 0.45 mm Sealed White Shine-Through Diffuser Skin (ZERO epoxy!)
    led_win_d, baffle_wall, led_skin = 2.4, 0.8, 0.45
    baffle_bot_z = p["pcb_top"] + 0.90 + 0.30  # 6.65 mm
    for lx, ly in ((sw_x, 11.0), (sw_x, 5.5)):
        tube = (
            cq.Workplane("XY")
            .workplane(offset=baffle_bot_z)
            .center(lx, ly)
            .circle(led_win_d / 2.0 + baffle_wall)
            .extrude((bh - 0.15) - baffle_bot_z)
        )
        bore = (
            cq.Workplane("XY")
            .workplane(offset=baffle_bot_z - 0.1)
            .center(lx, ly)
            .circle(led_win_d / 2.0)
            .extrude((bh - led_skin) - (baffle_bot_z - 0.1))
        )
        shell = shell.union(tube).cut(bore)

    # 3. Sealed internal blind 1.0 mm acoustic diaphragm above BZ1 (16.0, -7.5) + Braun 3x3 blind cosmetic dots
    bz_x, bz_y = 16.0, -7.5
    bz_diaphragm = (
        cq.Workplane("XY")
        .workplane(offset=shelf_z - w - 0.3)
        .center(bz_x, bz_y)
        .circle(4.0)
        .extrude((bh - 1.00) - (shelf_z - w - 0.3))
    )
    shell = shell.cut(bz_diaphragm)

    dot_pts = [(bz_x + dx * 2.2, bz_y + dy * 2.2) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    shell = shell.cut(
        cq.Workplane("XY").workplane(offset=bh - 0.25).pushPoints(dot_pts).circle(0.55).extrude(0.45)
    )

    return shell


def build_orange_visor(p: dict[str, float], *, deboss_brand: bool = True) -> cq.Workplane:
    """Part 3 (Signal Orange #F05A1A): Thin 1.05 mm glued U-Visor flush at Z=21.40 mm & X=+30.20 mm."""
    bh, sz, skin_t = p["body_h"], p["split_z"], p["skin_t"]

    master = _build_master_hull(p, inset_xy=0.0, inset_top=0.0)
    visor_inner_cut = _build_master_hull(p, inset_xy=skin_t, inset_top=skin_t)

    visor_zone = (
        cq.Workplane("XY")
        .workplane(offset=sz + 1.30)
        .box(150.0, 80.0, bh - (sz + 1.30) + 2.0, centered=(True, True, False))
    )
    collar_clear = (
        cq.Workplane("XY")
        .workplane(offset=sz)
        .center((p["x_front_wall"] + p["x_crevice_back"] + 0.35) / 2.0, 0.0)
        .box(2.8, 80.0, (bh - skin_t) - sz, centered=(True, True, False))
    )
    # Sharp zero-fillet open center cockpit window (X >= x_front_wall + 12.5, |Y| <= 16.8 -> 0.15 mm clearance around flush White top!)
    x_cockpit_0 = p["x_front_wall"] + 12.50
    x_cockpit_1 = p["x_rear_wall"] + 4.50
    cockpit_open = (
        cq.Workplane("XY")
        .workplane(offset=sz)
        .center((x_cockpit_0 + x_cockpit_1) / 2.0, 0.0)
        .box(x_cockpit_1 - x_cockpit_0, 33.6, bh - sz + 2.0, centered=(True, True, False))
    )
    visor = (
        master.intersect(visor_zone)
        .cut(visor_inner_cut)
        .cut(collar_clear)
        .cut(cockpit_open)
        .cut(_crevice_cutout_solid(p))
    )

    # Debossed "SafeBridge VCI" across the 12.5 mm front Signal Orange top brow (toggleable for LEG-7 EVT builds)
    if deboss_brand:
        visor_brand = (
            cq.Workplane("XY")
            .workplane(offset=bh - 0.35)
            .center(p["x_front_wall"] + 6.70, 0.0)
            .transformed(rotate=(0, 0, 90))
            .text("SafeBridge VCI", fontsize=4.1, distance=0.80, halign="center", valign="center", kind="bold")
        )
        visor = visor.cut(visor_brand)

    # Subtle 0.35 mm tactile finger-grip flutes along both outer Signal Orange side flanks
    for side in (-1.0, 1.0):
        for gx in (-8.0, -2.5, 3.0, 8.5, 14.0):
            visor = visor.cut(
                cq.Workplane("XY")
                .workplane(offset=sz + 2.1)
                .center(gx, side * (p["y_top"] + 0.1))
                .box(1.3, 0.8, 5.4, centered=(True, True, False))
            )

    return visor


def build_pcb_assembly(p: dict[str, float]) -> cq.Workplane:
    pl, pw, pt, pz = p["pcb_l"], p["pcb_w"], p["pcb_t"], p["pcb_z"]
    bx, by, hd = p["boss_x"], p["boss_y"], p["hole_d"]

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

    top_z = p["pcb_top"]
    ui_x = pl / 2.0 - 3.6  # +29.4 mm on 66 mm PCB
    components = [
        (-5.5, -2.5, 14.0, 14.0, 1.60),     # U1 STM32H723VGT6 LQFP-100
        (18.5, 10.2, 15.4, 20.5, 2.40),     # U2 ESP32-S3-MINI-1 (antenna along +Y)
        (-21.8, -9.2, 10.6, 9.4, 5.20),     # K1 Omron G6K-2F-Y
        (-21.8, 0.4, 10.6, 9.4, 5.20),      # K2 Omron G6K-2F-Y
        (-21.8, 10.0, 10.6, 9.4, 5.20),     # K3 Omron G6K-2F-Y
        (-9.5, 13.5, 12.7, 9.4, 5.97),      # T1 Pulse HX1188NLT DoIP Magnetics
        (-19.5, -17.2, 7.2, 6.3, 2.62),     # D1 5.0SMDJ24CA SMC/DO-214AB TVS
        (ui_x, -0.5, 5.1, 5.1, 1.50),       # SW1 XKB TS-1187A tactile switch
        (ui_x, 11.0, 2.0, 2.0, 0.90),       # LED1 SK6805-EC20 RGB
        (ui_x, 5.5, 2.0, 2.0, 0.90),        # LED2 SK6805-EC20 RGB
        (16.0, -7.5, 5.0, 5.0, 1.20),       # BZ1 4 kHz magnetic buzzer
    ]
    for cx, cy, dx, dy, h in components:
        blk = (
            cq.Workplane("XY")
            .workplane(offset=top_z - 0.1)
            .center(cx, cy)
            .box(dx, dy, h + 0.1, centered=(True, True, False))
        )
        pcb = pcb.union(blk)

    # Flush rounded pill USB-C receptacle (J2, TYPE-C-31-M-12: 8.94 x 3.26 mm obround, flush at X=+35.10 mm)
    j2_shroud = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_rear_wall"] - 8.30)
        .center(p["usbc_y"], top_z + 1.63)
        .slot2D(8.94, 3.26, 0)
        .extrude(8.2)
    )
    return pcb.union(j2_shroud)


def build_j1962_plug(p: dict[str, float]) -> cq.Workplane:
    """Exact OBD2-Shop 110169 wide-top SAE J1962 Type-A male corpus (41.3x18.0 mm + 1.70 mm retention crevice)."""
    snout_pts = _wide_top_trap_pts(17.40, 20.65, p["j_z_bot"], p["j_z_knee"], p["j_z_top"])
    snout = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_snout_tip"])
        .polyline(snout_pts)
        .close()
        .extrude(p["shroud_l"])
        .edges("|X")
        .fillet(1.4)
    )
    cav_pts = _wide_top_trap_pts(15.30, 18.55, p["j_z_bot"] + 2.1, p["j_z_knee"], p["j_z_top"] - 2.1)
    cavity = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_snout_tip"] - 0.2)
        .polyline(cav_pts)
        .close()
        .extrude(12.2)
        .edges("|X")
        .fillet(0.8)
    )
    keyway = (
        cq.Workplane("XY")
        .workplane(offset=(p["j_z_bot"] + p["j_z_top"]) / 2.0 - 0.8)
        .center(p["x_snout_tip"] + 6.0, 0.0)
        .box(11.8, 35.0, 1.6, centered=(True, True, False))
    )
    top_latch = (
        cq.Workplane("XY")
        .workplane(offset=p["j_z_top"] - 0.3)
        .center(p["x_snout_tip"] + 9.2, 0.0)
        .box(11.6, 10.0, 1.35, centered=(True, True, False))
        .edges(">Z")
        .chamfer(0.35)
    )
    crev_pts = _wide_top_trap_pts(14.30, 17.00, p["j_crev_z_bot"], p["j_z_knee"] - 0.6, p["j_crev_z_top"])
    crevice_core = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_front_wall"] - 0.1)
        .polyline(crev_pts)
        .close()
        .extrude(1.90)
    )
    rear_flange = (
        cq.Workplane("YZ")
        .workplane(offset=p["x_crevice_back"])
        .polyline(snout_pts)
        .close()
        .extrude(2.60)
        .edges("|X")
        .fillet(1.4)
    )
    return snout.cut(cavity).union(keyway).union(top_latch).union(crevice_core).union(rear_flange)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build SafeBridge VCI 3-part Wide-Top Exo-Visor STEP files.")
    parser.add_argument("--unbranded", action="store_true", help="Omit debossed brand text (LEG-7 EVT compliance)")
    args = parser.parse_args(argv)

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    p = load_params()

    parts = {
        "bottom_shell": build_bottom_shell(p),
        "top_shell": build_top_shell(p),
        "orange_visor": build_orange_visor(p, deboss_brand=not args.unbranded),
        "pcb_assembly": build_pcb_assembly(p),
        "j1962_plug": build_j1962_plug(p),
    }

    for stale in ("pcb_assembly.step", "assembly_full.step"):
        (BUILD_DIR / stale).unlink(missing_ok=True)

    for name in ("bottom_shell", "top_shell", "orange_visor", "j1962_plug"):
        cq.exporters.export(parts[name], str(BUILD_DIR / f"{name}.step"))
    for name in ("bottom_shell", "top_shell", "orange_visor"):
        cq.exporters.export(parts[name], str(BUILD_DIR / f"{name}.stl"), tolerance=0.05, angularTolerance=0.1)

    exploded = cq.Assembly()
    exploded.add(
        parts["bottom_shell"],
        name="bottom_shell",
        loc=cq.Location(cq.Vector(0.0, 0.0, -15.0)),
        color=cq.Color(0.09, 0.10, 0.13, 1.0),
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
        loc=cq.Location(cq.Vector(-18.0, 0.0, 0.0)),
        color=cq.Color(0.14, 0.15, 0.18, 1.0),
    )
    exploded.add(
        parts["top_shell"],
        name="top_shell",
        loc=cq.Location(cq.Vector(0.0, 0.0, 14.0)),
        color=cq.Color(0.94, 0.95, 0.96, 1.0),
    )
    exploded.add(
        parts["orange_visor"],
        name="orange_visor",
        loc=cq.Location(cq.Vector(0.0, 0.0, 30.0)),
        color=cq.Color(0.94, 0.35, 0.10, 1.0),
    )
    exploded.export(str(BUILD_DIR / "exploded_view.step"))
    print(
        "Exported STEP + STL bottom_shell, top_shell, orange_visor + STEP j1962_plug, exploded_view.step -> mechanical/build/"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
