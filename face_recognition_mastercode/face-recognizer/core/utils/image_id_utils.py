def parse_imageid(image_id):
    parts = image_id.rsplit("_", 4)
    if len(parts) != 5:
        raise ValueError(f"Unexpected image_id format: {image_id}")
    project_name, camera_tower, camera_floor, camera_position, ts_str = parts
    return {
        "project_name": project_name,
        "camera_tower": camera_tower,
        "camera_floor": camera_floor,
        "camera_position": camera_position,
        "timestamp": float(ts_str),
    }


def frame_meta(headers, image_id):
    """
    Camera and organization info for one frame.
    Schema-2 frames carry it in message headers; older frames only encode it in image_id
    (PROJECT_TOWER_FLOOR_POSITION_ts) and have no organization, so they match every org.
    """
    if headers.get("schema") == 2:
        return {
            "project_name":    headers.get("project"),
            "camera_key":      headers.get("camera_key"),
            "camera_id":       headers.get("camera_id") or None,
            "organization_id": headers.get("organization_id") or None,
            "direction":       headers.get("direction") or "NONE",
            "camera_floor":    headers.get("floor") or "N/A",
            "timestamp":       float(headers["ts"]),
            # 0 = the camera's face recognition is switched off: detect only, no events
            "recognition":     str(headers.get("recognition", 1)) not in ("0", "false"),
        }
    info = parse_imageid(image_id)
    return {
        "project_name":    info["project_name"],
        "camera_key":      image_id.rsplit("_", 1)[0],
        "camera_id":       None,
        "organization_id": None,
        "direction":       "CHECK_IN" if info["camera_position"].lower() == "entry" else "CHECK_OUT",
        "camera_floor":    info["camera_floor"],
        "timestamp":       info["timestamp"],
        "recognition":     True,
    }
