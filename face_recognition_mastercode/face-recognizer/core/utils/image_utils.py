import cv2  # type: ignore

def draw_annotations(frame, results):
    for res in results:
        if not res.get("bbox"):
            continue  # no_face results (too small, no landmarks, no match) have nothing to draw
        x_center, y_center, w, h = res["bbox"]
        # normalize fields
        status = str((res.get("status") or "unknown")).lower()
        visitor = res.get("visitor") or {}
        name = visitor.get("name") or res.get("aadhar") or "Unknown"

        color = (
            (0, 255, 0) if status == "authorised"
            else (0, 0, 255) if status in ("unauthorised", "spoof")
            else (0, 255, 255)
        )

        label = f"{str(name)} ({status})"

        # Convert from center to corner format
        x1 = int(x_center - w / 2)
        y1 = int(y_center - h / 2)
        x2 = int(x_center + w / 2)
        y2 = int(y_center + h / 2)

        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    return frame
