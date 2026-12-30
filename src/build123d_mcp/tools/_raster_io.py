"""OpenCV 图像编解码，路径由 Python 处理，以兼容 Windows 中文文件名。"""

from pathlib import Path


def read_gray(path):
    import cv2
    import numpy as np

    data = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if data.size else None


def write_image(path, pixels):
    import cv2

    ok, data = cv2.imencode(Path(path).suffix, pixels)
    if not ok:
        raise OSError(f"Image encoding failed: {path}")
    data.tofile(path)
