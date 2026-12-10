from io import BytesIO

import cv2  # type: ignore
import numpy as np


def decode_frame(body, encoding):
    """
    Decode a frame message body into a BGR uint8 array.
    encoding is the message's "encoding" header: "jpeg" from current frame
    extractors; anything else is treated as a legacy raw .npy array.
    """
    if encoding == "jpeg":
        frame = cv2.imdecode(np.frombuffer(body, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("could not decode JPEG frame")
        return frame
    # Frames are plain uint8 arrays; pickle would let any queue publisher run code here.
    return np.load(BytesIO(body), allow_pickle=False)
