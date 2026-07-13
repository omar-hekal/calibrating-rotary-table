"""
calibrate_rotary.py
====================
Rotary table calibration — circle fit tool.

HOW TO USE
----------
1. Touch peak P1 at 4 different table positions in T1 mode.
2. Read $POS_ACT.X, $POS_ACT.Y, $POS_ACT.Z from the SmartPad each time.
3. Fill in the values below under MEASUREMENTS.
4. Run:  python calibrate_rotary.py
5. Copy the 3 output values (Cx, Cy, Cz) into PROG_Production.src,
   or set AUTO_PATCH = True to have the script do it automatically.
"""

import math
import numpy as np
import sys
from datetime import datetime
import os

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
    log_path  = f"calibration_{timestamp}.log"
    log_file  = open(log_path, "w", encoding="utf-8")
    sys.stdout = _Tee(sys.__stdout__, log_file)
    print(f"  Log file: {log_path}")
    print(f"  Run date: {datetime.now().strftime('%Y-%m-%d  %H:%M:%S')}")
    print()
    return log_path, log_file

# ================================================================
# ▼▼▼  FILL IN YOUR MEASUREMENTS HERE  ▼▼▼
#
# Each row is one touch of peak P1:  (X, Y, Z)  in mm
#
# Minimum 3 rows. 4 is recommended. More = better accuracy.
# Spread table positions roughly evenly (0°, 90°, 180°, 270°).
# ================================================================

# TODO: UPDATE THESE VALUES WITH YOUR MEASUREMENTS
MEASUREMENTS = [
    (  727.28,   219.44,   437.93),   # TODO M1 — table at ~  0°   <- replace with your values 
    (  824.10,   181.97,   436.06),   # TODO M2 — table at ~ 90°   <- replace with your values
    ( 857.21,   275.67,   434.53),   # TODO M3 — table at ~180°   <- replace with your values
    (  762.78,  309.96,   433.94),   # TODO M4 — table at ~270°   <- replace with your values
]

SHOW_PLOT = True   # set False if matplotlib is not installed

# ================================================================
# Configuration — only change if your plate design changed
# ================================================================

# P1 position in plate frame (from engineering drawing)
P1_X = 50.0   # mm from plate centre
P1_Y = 50.0   # mm from plate centre

# Expected radius of the arc P1 traces as table rotates
EXPECTED_RADIUS_MM = math.hypot(P1_X, P1_Y)   # = 35.36 mm

# Sanity check thresholds
Z_TILT_WARN_MM   = 0.5    # max allowed Z spread across measurements
RADIUS_WARN_PCT  = 10.0   # max allowed radius error vs expected  (percentage)
RESIDUAL_WARN_MM = 0.3    # max allowed distance of any point from fitted circle


# ================================================================
# Circle fit — least squares (Kasa method)
# ================================================================

def fit_circle(points_xy):
    """
    Algebraic least-squares circle fit.
    points_xy : list of (x, y) — minimum 3 points
    Returns   : (cx, cy, radius, residuals_per_point)
    """
    xs = np.array([p[0] for p in points_xy])
    ys = np.array([p[1] for p in points_xy])

    A = np.column_stack([2 * xs, 2 * ys, np.ones(len(xs))])
    b = xs ** 2 + ys ** 2

    result, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy, c = result

    radius = math.sqrt(c + cx ** 2 + cy ** 2)
    residuals = [
        abs(math.hypot(x - cx, y - cy) - radius)
        for x, y in points_xy
    ]
    return cx, cy, radius, residuals


# ================================================================
# Sanity checks
# ================================================================

def run_sanity_checks(points, cx, cy, cz, radius, residuals):
    all_ok = True
    print("\n-- Sanity checks -----------------------------------------")

    # 1. Z spread
    zs = [p[2] for p in points]
    z_spread = max(zs) - min(zs)
    if z_spread > Z_TILT_WARN_MM:
        print(f"  [WARN]  Z spread = {z_spread:.3f} mm  (limit {Z_TILT_WARN_MM} mm)")
        print(f"          Table may be tilted -- fix mechanically and re-calibrate.")
        all_ok = False
    else:
        print(f"  [OK]    Z spread = {z_spread:.3f} mm  -- table is level")

    # 2. Fitted radius vs expected
    radius_err_pct = abs(radius - EXPECTED_RADIUS_MM) / EXPECTED_RADIUS_MM * 100
    if radius_err_pct > RADIUS_WARN_PCT:
        print(f"  [WARN]  Fitted radius = {radius:.3f} mm  "
              f"(expected ~{EXPECTED_RADIUS_MM:.2f} mm, error {radius_err_pct:.1f}%)")
        print(f"          Check TCP calibration and that you touched the same peak each time.")
        all_ok = False
    else:
        print(f"  [OK]    Fitted radius = {radius:.3f} mm  "
              f"(expected ~{EXPECTED_RADIUS_MM:.2f} mm, error {radius_err_pct:.1f}%)")

    # 3. Per-point residuals
    worst = max(residuals)
    if worst > RESIDUAL_WARN_MM:
        print(f"  [WARN]  Worst point residual = {worst:.3f} mm  (limit {RESIDUAL_WARN_MM} mm)")
        print(f"          One measurement may be inaccurate -- consider re-touching that position.")
        all_ok = False
    else:
        print(f"  [OK]    Worst point residual = {worst:.3f} mm  -- fit is consistent")

    if all_ok:
        print("\n  All checks passed. Results are reliable.")
    else:
        print("\n  Some checks failed -- review warnings before using in production.")

    return all_ok


# ================================================================
# KRL output
# ================================================================

def print_krl_output(cx, cy, cz):
    print("\n" + "=" * 62)
    print("  COPY THESE THREE LINES INTO PROG_Production.src")
    print("  (replace the three DECL REAL lines marked with VVV)")
    print("=" * 62)
    print(f"  DECL REAL   Cx = {cx:>10.4f}   ; rotation axis X [mm]")
    print(f"  DECL REAL   Cy = {cy:>10.4f}   ; rotation axis Y [mm]")
    print(f"  DECL REAL   Cz = {cz:>10.4f}   ; plate surface Z [mm]")
    print("=" * 62)


# ================================================================
# Plot
# ================================================================

def plot_result(points_xy, cx, cy, radius):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\n  (matplotlib not installed -- skipping plot)")
        return

    fig, ax = plt.subplots(figsize=(6, 6))

    xs = [p[0] for p in points_xy]
    ys = [p[1] for p in points_xy]
    ax.scatter(xs, ys, color="steelblue", zorder=5, s=70, label="Measured P1 positions")
    for i, (x, y) in enumerate(zip(xs, ys)):
        ax.annotate(f"  M{i + 1}", (x, y), fontsize=9, color="steelblue", va="center")

    theta = np.linspace(0, 2 * math.pi, 360)
    ax.plot(
        cx + radius * np.cos(theta),
        cy + radius * np.sin(theta),
        color="coral", linewidth=1.2, linestyle="--",
        label=f"Fitted circle  R = {radius:.2f} mm",
    )
    ax.scatter([cx], [cy], color="coral", marker="+", s=250, zorder=6,
               label=f"Rotation axis  ({cx:.2f}, {cy:.2f})")

    ax.set_aspect("equal")
    ax.grid(True, linewidth=0.4, alpha=0.5)
    ax.set_xlabel("X world [mm]")
    ax.set_ylabel("Y world [mm]")
    ax.set_title("Rotary table calibration -- circle fit")
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig("calibration_result.png", dpi=150)
    print("\n  Plot saved: calibration_result.png")
    plt.show()


# ================================================================
# Main
# ================================================================

def main():
    log_path, log_file = _start_log()

    print("=" * 62)
    print("  Rotary table calibration -- circle fit")
    print("=" * 62)

    for i, (x, y, z) in enumerate(MEASUREMENTS):
        print(f"    M{i + 1}:  X = {x:>10.4f}   Y = {y:>10.4f}   Z = {z:>10.4f}")

    xy = [(p[0], p[1]) for p in MEASUREMENTS]
    cx, cy, radius, residuals = fit_circle(xy)
    cz = sum(p[2] for p in MEASUREMENTS) / len(MEASUREMENTS)

    print("\n-- Fitted results ----------------------------------------")
    print(f"  Cx     = {cx:.4f} mm")
    print(f"  Cy     = {cy:.4f} mm")
    print(f"  Cz     = {cz:.4f} mm  (average of all Z readings)")
    print(f"  Radius = {radius:.4f} mm")
    print("\n  Per-point residuals:")
    for i, r in enumerate(residuals):
        flag = "  [WARN]" if r > RESIDUAL_WARN_MM else "  [OK]  "
        print(f"{flag}  M{i + 1}: {r:.4f} mm")

    run_sanity_checks(MEASUREMENTS, cx, cy, cz, radius, residuals)
    print_krl_output(cx, cy, cz)


    if SHOW_PLOT:
        plot_result(xy, cx, cy, radius)

    # Close log
    print(f"\n  Log saved: {log_path}")
    sys.stdout = sys.__stdout__
    log_file.close()


if __name__ == "__main__":
    main()
