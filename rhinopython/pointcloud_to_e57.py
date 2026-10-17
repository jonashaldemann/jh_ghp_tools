#! python 3
# r: numpy
# r: pye57
import inspect

import rhinoscriptsyntax as rs
import numpy as np
import pye57


def get_pointcloud():
    pointcloud_id = rs.GetObject(
        message="Waehle eine Punktwolke aus", filter=2, preselect=True
    )
    return pointcloud_id


def get_save_path():
    file_path = rs.SaveFileName("Speichern als", filter="E57 Files (*.e57)|*.e57||")
    return file_path


def pointcloud_to_arrays(pointcloud):
    count = pointcloud.Count
    has_colors = pointcloud.ContainsColors

    x = np.empty(count, dtype=np.float64)
    y = np.empty(count, dtype=np.float64)
    z = np.empty(count, dtype=np.float64)
    if has_colors:
        red = np.empty(count, dtype=np.uint8)
        green = np.empty(count, dtype=np.uint8)
        blue = np.empty(count, dtype=np.uint8)

    for i, item in enumerate(pointcloud):
        location = item.Location
        x[i] = location.X
        y[i] = location.Y
        z[i] = location.Z
        if has_colors:
            color = item.Color
            red[i] = color.R
            green[i] = color.G
            blue[i] = color.B

    data = {"cartesianX": x, "cartesianY": y, "cartesianZ": z}
    if has_colors:
        data["colorRed"] = red
        data["colorGreen"] = green
        data["colorBlue"] = blue

    return data, has_colors, count


pointcloud_id = get_pointcloud()
if pointcloud_id:
    pointcloud = rs.coercegeometry(pointcloud_id)
    data, has_colors, count = pointcloud_to_arrays(pointcloud)

    file_path = get_save_path()
    if file_path:
        e57 = pye57.E57(file_path, mode="w")

        # Je nach installierter pye57-Version heisst das Flag fuer Farbfelder
        # unterschiedlich (oder es wird automatisch aus den Dict-Keys erkannt).
        write_kwargs = {}
        params = inspect.signature(e57.write_scan_raw).parameters
        if has_colors:
            if "colors" in params:
                write_kwargs["colors"] = True
            elif "color" in params:
                write_kwargs["color"] = True

        e57.write_scan_raw(data, **write_kwargs)
        e57.close()

        print("{} Punkte exportiert nach {}".format(count, file_path))
