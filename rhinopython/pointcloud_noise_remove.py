#! python 2/3
# -*- coding: utf-8 -*-
"""
Gelaende-Punktwolke fuer den Archicad-Import bereinigen (mit RGB).

Schritt 1: Ausreisser entfernen (auch Gruppen von 2-3 Punkten)
    Referenzhoehe = Median der Punkte in einem RING um den Punkt
    (zwischen Innenradius und Aussenradius im Grundriss). Die direkten
    Nachbarn innerhalb des Innenradius zaehlen nicht mit.
Schritt 2: Rasterung
    Pro Rasterzelle ein Punkt: XY = Schwerpunkt, Z = Median,
    Farbe = mittlere RGB-Farbe der Zelle.
"""
import rhinoscriptsyntax as rs
import scriptcontext as sc
import Rhino.Geometry as rg
import System.Drawing

INNER_RADIUS = 1.0       # m, Nachbarn naeher als das werden ignoriert
OUTER_RADIUS = 3.0       # m, Aussenradius des Rings
TOLERANCE = 0.10         # m, zulaessige Abweichung vom Ring-Median
MIN_NEIGHBORS = 6        # weniger Ringpunkte -> Punkt wird nicht beurteilt
MAX_ITERATIONS = 10
GRID_SIZE = 1.0          # m, 0 = keine Rasterung


def median(values):
    s = sorted(values)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def find_outliers(points, r_in, r_out, tol, upward_only):
    flat = [rg.Point3d(p.X, p.Y, 0.0) for p in points]
    neighbor_lists = rg.RTree.Point3dClosestPoints(flat, flat, r_out)
    r_in2 = r_in * r_in
    outliers = []
    for i, neighbors in enumerate(neighbor_lists):
        pi = points[i]
        z = []
        for j in neighbors:
            dx = points[j].X - pi.X
            dy = points[j].Y - pi.Y
            if dx * dx + dy * dy > r_in2:
                z.append(points[j].Z)
        if len(z) < MIN_NEIGHBORS:
            continue
        dev = pi.Z - median(z)
        if dev > tol or (not upward_only and -dev > tol):
            outliers.append(i)
    return outliers


def remove_outliers(points, colors, r_in, r_out, tol, upward_only):
    removed_total = 0
    for it in range(MAX_ITERATIONS):
        outliers = set(find_outliers(points, r_in, r_out, tol, upward_only))
        if not outliers:
            break
        removed_total += len(outliers)
        keep = [i for i in range(len(points)) if i not in outliers]
        points = [points[i] for i in keep]
        if colors:
            colors = [colors[i] for i in keep]
        print("Durchgang {}: {} Ausreisser entfernt".format(it + 1, len(outliers)))
    return points, colors, removed_total


def grid_resample(points, colors, cell):
    min_x = min(p.X for p in points)
    min_y = min(p.Y for p in points)
    cells = {}
    for i, p in enumerate(points):
        key = (int((p.X - min_x) // cell), int((p.Y - min_y) // cell))
        cells.setdefault(key, []).append(i)

    new_points, new_colors = [], []
    for idx in cells.values():
        n = float(len(idx))
        x = sum(points[i].X for i in idx) / n
        y = sum(points[i].Y for i in idx) / n
        z = median([points[i].Z for i in idx])
        new_points.append(rg.Point3d(x, y, z))
        if colors:
            r = int(round(sum(colors[i].R for i in idx) / n))
            g = int(round(sum(colors[i].G for i in idx) / n))
            b = int(round(sum(colors[i].B for i in idx) / n))
            new_colors.append(System.Drawing.Color.FromArgb(r, g, b))
    return new_points, new_colors


def main():
    pc_id = rs.GetObject("Waehle eine Punktwolke aus", filter=2, preselect=True)
    if not pc_id:
        return
    pointcloud = rs.coercegeometry(pc_id)
    points = [item.Location for item in pointcloud]
    colors = [item.Color for item in pointcloud] if pointcloud.ContainsColors else None
    n_start = len(points)
    if not colors:
        print("Hinweis: Punktwolke enthaelt keine Farben.")

    removed = 0
    do_filter = rs.GetString("Ausreisser entfernen?", "Ja", ["Ja", "Nein"])
    if do_filter is None:
        return
    if do_filter == "Ja":
        r_in = rs.GetReal("Innenradius [m] (direkte Nachbarn ignorieren)", INNER_RADIUS, 0.0)
        if r_in is None:
            return
        r_out = rs.GetReal("Aussenradius [m]", OUTER_RADIUS, r_in + 0.01)
        if r_out is None:
            return
        tol = rs.GetReal("Toleranz Z [m]", TOLERANCE, 0.0)
        if tol is None:
            return
        mode = rs.GetString("Richtung", "Beide", ["NurNachOben", "Beide"])
        if mode is None:
            return
        points, colors, removed = remove_outliers(
            points, colors, r_in, r_out, tol, mode == "NurNachOben"
        )

    cell = rs.GetReal("Rasterweite [m] (0 = keine Rasterung)", GRID_SIZE, 0.0)
    if cell is None:
        return
    if cell > 0:
        points, colors = grid_resample(points, colors, cell)

    new_pc = rg.PointCloud()
    if colors:
        for p, c in zip(points, colors):
            new_pc.Add(p, c)
    else:
        new_pc.AddRange(points)

    new_id = sc.doc.Objects.AddPointCloud(new_pc)
    rs.ObjectLayer(new_id, rs.ObjectLayer(pc_id))
    rs.HideObject(pc_id)
    rs.SelectObject(new_id)
    sc.doc.Views.Redraw()

    print("Start: {} Punkte | Ausreisser entfernt: {} | Resultat: {} Punkte{} "
          "(Original ausgeblendet)".format(
              n_start, removed, len(points), " mit RGB" if colors else ""))


main()