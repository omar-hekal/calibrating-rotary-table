"""
calibrate_orientation.py
=========================
Plate orientation calibration tool.

Solves the unknown rotational offset of the calibration plate
on the rotary table. Because the plate sits on a radial step
(not keyed), it can land at any angle when remounted.

HOW TO USE
----------
1. Run calibrate_rotary.py first to get Cx, Cy, Cz.
2. Set table to 0° via PLC.
3. Touch P1 tip with TCP -> read $POS_ACT -> fill P1_MEAS below.
4. Touch P2 tip with TCP -> read $POS_ACT -> fill P2_MEAS below.
5. Fill in Cx, Cy, Cz from calibrate_rotary.py output.
6. Run:  python calibrate_orientation.py
7. Copy PLATE_OFFSET into PROG_Production.src.

RUN THIS: Every time the plate is remounted on the table.
"""

import math
import numpy as np
import sys
import os
from datetime import datetime


# ================================================================
# Tee: write every print() to both console and log file
# ================================================================

class _Tee:
    def __init__(self, *streams):
        self._streams = streams
    def write(self, data):
        for s in self._streams:
            s.write(data)
            s.flush()
    def flush(self):
        for s in self._streams:
            s.flush()

def _start_log():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path  = f"orientation_{timestamp}.log"
    log_file  = open(log_path, "w", encoding="utf-8")
    sys.stdout = _Tee(sys.__stdout__, log_file)
    print(f"  Log file: {log_path}")
    print(f"  Run date: {datetime.now().strftime('%Y-%m-%d  %H:%M:%S')}")
    print()
    return log_path, log_file


# ================================================================
# ▼▼▼  FILL IN YOUR VALUES HERE  ▼▼▼
# ================================================================

# TODO: UPDATE THESE VALUES WITH YOUR MEASUREMENTS AND ROTARY CALIBRATION RESULTS
# From calibrate_rotary.py output — rotation axis in world frame
Cx =  793.0213   # TODO mm  <- replace
Cy =  245.7622    # TODO mm  <- replace
Cz =  342.12    # TODO mm  <- replace

# Table at 0°: touch P1 tip, read $POS_ACT
P1_MEAS = (727.28, 219.44,437.93)   # TODO (X, Y, Z) mm  <- replace

# Table at 0°: touch P2 tip, read $POS_ACT
P2_MEAS = (777.92,282.67,422.78)   # TODO (X, Y, Z) mm  <- replace

SHOW_PLOT       = True    # set False if matplotlib is not installed


# ================================================================
# Configuration — only change if your plate design changed
# ================================================================

# Peak positions in plate frame (from engineering drawing)
PEAKS = {
    "P1": {"x": 50.0, "y": 50.0, "z":  91.5},
    "P2": {"x":  30.0, "y": -30.0, "z":  78.5},
    "P3": {"x": -60.0, "y":   -10.0, "z":  71.5},
    "P4": {"x":   0.0, "y":  30.0, "z":  58.5},
    "P5": {"x":  0.0, "y":  -70.0, "z":  48.0},
}

# Sanity thresholds
OFFSET_AGREE_WARN_DEG = 1.0   # warn if P1 and P2 give different offsets
RADIUS_WARN_PCT       = 10.0  # warn if measured distance from axis differs from design


# ================================================================
# Core math
# ================================================================

def angle_of_vector(vx, vy):
    """Angle of a 2D vector in degrees, range -180..+180."""
    return math.degrees(math.atan2(vy, vx))


def compute_offset(cx, cy, px_design, py_design, px_meas, py_meas):
    """
    Returns the plate angular offset in degrees.

    Logic:
      - Design angle: direction of the peak in the plate frame at offset=0
      - Measured angle: direction of the peak as seen from the rotation axis
      - Offset = measured - design
    """
    vx = px_meas - cx
    vy = py_meas - cy

    theta_design = angle_of_vector(px_design, py_design)
    theta_meas   = angle_of_vector(vx, vy)

    offset = theta_meas - theta_design

    # Normalise to -180..+180
    while offset >  180.0: offset -= 360.0
    while offset < -180.0: offset += 360.0

    return offset


def rotate_peak(px, py, pz, cx, cy, cz, theta_deg):
    """Apply plate offset to one peak -> world XYZ at table angle 0."""
    c = math.cos(math.radians(theta_deg))
    s = math.sin(math.radians(theta_deg))
    wx = cx + px * c - py * s
    wy = cy + px * s + py * c
    wz = cz + pz
    return wx, wy, wz


# ================================================================
# Sanity checks
# ================================================================

def run_sanity_checks(offset_p1, offset_p2):
    all_ok = True
    print("\n-- Sanity checks -----------------------------------------")

    # P1 and P2 should agree on the offset
    diff = abs(offset_p1 - offset_p2)
    if diff > OFFSET_AGREE_WARN_DEG:
        print(f"  [WARN]  P1 and P2 offsets differ by {diff:.3f}°  "
              f"(limit {OFFSET_AGREE_WARN_DEG}°)")
        print(f"          One touch may be inaccurate. Using average.")
        all_ok = False
    else:
        print(f"  [OK]    P1 and P2 agree within {diff:.4f}°")

    # Measured radius from axis for each peak
    for name, meas in [("P1", P1_MEAS), ("P2", P2_MEAS)]:
        p = PEAKS[name]
        design_r  = math.hypot(p["x"], p["y"])
        measured_r = math.hypot(meas[0] - Cx, meas[1] - Cy)
        err_pct = abs(measured_r - design_r) / design_r * 100
        if err_pct > RADIUS_WARN_PCT:
            print(f"  [WARN]  {name} measured radius = {measured_r:.3f} mm  "
                  f"(expected {design_r:.3f} mm, error {err_pct:.1f}%)")
            print(f"          Check TCP calibration or Cx/Cy values.")
            all_ok = False
        else:
            print(f"  [OK]    {name} measured radius = {measured_r:.3f} mm  "
                  f"(expected {design_r:.3f} mm, error {err_pct:.1f}%)")

    if all_ok:
        print("\n  All checks passed. Results are reliable.")
    else:
        print("\n  Some checks failed -- review warnings before using in production.")

    return all_ok


# ================================================================
# KRL output
# ================================================================

def print_krl_output(theta_offset):
    print("\n" + "=" * 62)
    print("  COPY THIS LINE INTO PROG_Production.src")
    print("  (replace the PLATE_OFFSET DECL REAL line)")
    print("=" * 62)
    print(f"  DECL REAL   PLATE_OFFSET = {theta_offset:>10.4f}   ; plate angular offset [deg]")
    print("=" * 62)
    print("""
  In PROG_Production.src, add PLATE_OFFSET to the table
  angle before computing the peak transform:

    rCosT = COS(rTableAngle + PLATE_OFFSET)
    rSinT = SIN(rTableAngle + PLATE_OFFSET)
""")



# ================================================================
# Plot
# ================================================================

def plot_result(theta_offset, world_peaks):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\n  (matplotlib not installed -- skipping plot)")
        return

    fig, ax = plt.subplots(figsize=(6, 6))

    colors = {"P1": "steelblue", "P2": "coral",
              "P3": "gray",      "P4": "gray", "P5": "gray"}

    for name, (wx, wy, wz) in world_peaks.items():
        c = colors.get(name, "gray")
        marker = "D" if name in ("P1", "P2") else "o"
        ax.scatter([wx], [wy], color=c, s=80, zorder=5, marker=marker)
        ax.annotate(f"  {name}", (wx, wy), fontsize=9, color=c, va="center")

    # Draw plate outline (circle of max peak radius from centre)
    max_r = max(math.hypot(p["x"], p["y"]) for p in PEAKS.values()) * 1.3
    theta_arr = np.linspace(0, 2 * math.pi, 360)
    ax.plot(Cx + max_r * np.cos(theta_arr),
            Cy + max_r * np.sin(theta_arr),
            color="lightgray", linewidth=0.8, linestyle="--")

    # Rotation axis
    ax.scatter([Cx], [Cy], color="black", marker="+", s=200, zorder=6,
               label=f"Rotation axis ({Cx:.2f}, {Cy:.2f})")

    # Touched peaks
    ax.scatter([P1_MEAS[0]], [P1_MEAS[1]], color="steelblue",
               marker="x", s=100, zorder=6, label="P1 touched")
    ax.scatter([P2_MEAS[0]], [P2_MEAS[1]], color="coral",
               marker="x", s=100, zorder=6, label="P2 touched")

    ax.set_aspect("equal")
    ax.grid(True, linewidth=0.4, alpha=0.5)
    ax.set_xlabel("X world [mm]")
    ax.set_ylabel("Y world [mm]")
    ax.set_title(f"Plate orientation  (θ_offset = {theta_offset:.4f}°)")
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig("orientation_result.png", dpi=150)
    print("\n  Plot saved: orientation_result.png")
    plt.show()


# ================================================================
# Main
# ================================================================

def main():
    log_path, log_file = _start_log()

    print("=" * 62)
    print("  Plate orientation calibration")
    print("=" * 62)

    print(f"\n  Rotation axis (from calibrate_rotary.py):")
    print(f"    Cx = {Cx:.4f} mm")
    print(f"    Cy = {Cy:.4f} mm")
    print(f"    Cz = {Cz:.4f} mm")

    print(f"\n  Touched peaks (table at 0°):")
    print(f"    P1: X = {P1_MEAS[0]:.4f}   Y = {P1_MEAS[1]:.4f}   Z = {P1_MEAS[2]:.4f}")
    print(f"    P2: X = {P2_MEAS[0]:.4f}   Y = {P2_MEAS[1]:.4f}   Z = {P2_MEAS[2]:.4f}")

    # Compute offset from each peak independently
    offset_p1 = compute_offset(Cx, Cy,
                               PEAKS["P1"]["x"], PEAKS["P1"]["y"],
                               P1_MEAS[0], P1_MEAS[1])
    offset_p2 = compute_offset(Cx, Cy,
                               PEAKS["P2"]["x"], PEAKS["P2"]["y"],
                               P2_MEAS[0], P2_MEAS[1])

    print(f"\n-- Offset per peak ---------------------------------------")
    print(f"  θ_offset from P1 = {offset_p1:.4f}°")
    print(f"  θ_offset from P2 = {offset_p2:.4f}°")

    run_sanity_checks(offset_p1, offset_p2)

    theta_offset = (offset_p1 + offset_p2) / 2.0
    print(f"\n  Final PLATE_OFFSET = {theta_offset:.4f}°  (average of P1 and P2)")

    # Compute corrected world positions for all 5 peaks
    print("\n-- Corrected peak world positions (table at 0°) ----------")
    print(f"  {'Peak':<6} {'X_world':>10} {'Y_world':>10} {'Z_world':>10}")
    print(f"  {'-'*6} {'-'*10} {'-'*10} {'-'*10}")
    world_peaks = {}
    for name, p in PEAKS.items():
        wx, wy, wz = rotate_peak(p["x"], p["y"], p["z"],
                                 Cx, Cy, Cz, theta_offset)
        world_peaks[name] = (wx, wy, wz)
        print(f"  {name:<6} {wx:>10.4f} {wy:>10.4f} {wz:>10.4f}")

    print_krl_output(theta_offset)


    if SHOW_PLOT:
        plot_result(theta_offset, world_peaks)

    print(f"\n  Log saved: {log_path}")
    sys.stdout = sys.__stdout__
    log_file.close()


if __name__ == "__main__":
    main()
