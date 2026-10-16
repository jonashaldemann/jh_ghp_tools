import rhinoscriptsyntax as rs


def get_pointcloud():
    pointcloud_id = rs.GetObject(
        message="Waehle eine Punktwolke aus", filter=2, preselect=True
    )
    return pointcloud_id


def get_save_path():
    file_path = rs.SaveFileName(
        "Speichern als", filter="Text Files (*.txt)|*.txt||"
    )
    return file_path


def export_points_to_txt(points, file_path):
    with open(file_path, "w") as file:
        for point in points:
            file.write("{},{},{}\n".format(point.X, point.Y, point.Z))


pointcloud_id = get_pointcloud()
if pointcloud_id:
    points = rs.PointCloudPoints(pointcloud_id)
    if points:
        file_path = get_save_path()
        if file_path:
            export_points_to_txt(points, file_path)
            print("{} Punkte exportiert nach {}".format(len(points), file_path))
    else:
        print("Keine Punkte in der ausgewaehlten Punktwolke gefunden.")
