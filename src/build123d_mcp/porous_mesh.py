"""按 Z 层采样隐式场，最后一次提取等值面。不开辟三个三维坐标数组。"""

import math

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import (
    vtkFeatureEdges,
    vtkFlyingEdges3D,
    vtkPolyDataConnectivityFilter,
)
from vtkmodules.vtkIOGeometry import vtkSTLReader, vtkSTLWriter


def _health(poly):
    if poly.GetNumberOfPolys() == 0:
        raise ValueError("empty mesh")
    edges = vtkFeatureEdges()
    edges.SetInputData(poly)
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.BoundaryEdgesOn()
    edges.NonManifoldEdgesOn()
    edges.Update()
    if edges.GetOutput().GetNumberOfCells():
        raise ValueError("open or non-manifold mesh edges")
    conn = vtkPolyDataConnectivityFilter()
    conn.SetInputData(poly)
    conn.SetExtractionModeToAllRegions()
    conn.Update()
    if conn.GetNumberOfExtractedRegions() != 1:
        raise ValueError("disconnected mesh")


def write_porous(path, kind, cells=2, period=8, resolution=24, fraction=0.23):
    if kind not in ("honeycomb", "lattice", "gyroid"):
        raise ValueError("unknown porous geometry")
    if (
        type(cells) is not int
        or type(resolution) is not int
        or not 1 <= cells <= 12
        or not 16 <= resolution <= 64
    ):
        raise ValueError("require cells 1..12 and resolution 16..64")
    if (
        type(period) not in (int, float)
        or not 1 <= period <= 50
        or type(fraction) not in (int, float)
        or not 0.15 <= fraction <= 0.4
    ):
        raise ValueError("require period 1..50 mm and fraction 0.15..0.4")
    n = cells * resolution + 2
    if n**3 > 3_000_000 or resolution * fraction < 3.5:
        raise ValueError("voxel budget exceeded or feature undersampled")
    v = (np.arange(n) - 0.5) / resolution
    x, y = np.meshgrid(v, v)
    xy_clip = np.minimum.reduce((x, y, cells - x, cells - y))
    if kind == "honeycomb":
        fields = []
        for parity in (0, 1):
            dx = (x - parity / 2 + 0.5) % 1 - 0.5
            dy = (y - parity * math.sqrt(3) / 2 + math.sqrt(3) / 2) % math.sqrt(3) - math.sqrt(
                3
            ) / 2
            fields.append(np.maximum(abs(dx), abs(dx) / 2 + math.sqrt(3) * abs(dy) / 2))
        xy = np.minimum(*fields) - 0.5 + fraction / 2
    elif kind == "lattice":
        dx, dy = (x + 0.5) % 1 - 0.5, (y + 0.5) % 1 - 0.5
    else:
        sx, cx = np.sin(2 * np.pi * x), np.cos(2 * np.pi * x)
        sy, cy = np.sin(2 * np.pi * y), np.cos(2 * np.pi * y)
    volume = np.empty((n, n, n), dtype=np.float32)
    for i, z in enumerate(v):
        if kind == "lattice":
            dz = (z + 0.5) % 1 - 0.5
            field = fraction / 2 - np.sqrt(
                np.minimum.reduce((dx * dx + dy * dy, dx * dx + dz * dz, dy * dy + dz * dz))
            )
        elif kind == "gyroid":
            field = fraction - abs(
                sx * cy + sy * np.cos(2 * np.pi * z) + np.sin(2 * np.pi * z) * cx
            )
        else:
            field = xy
        volume[i] = np.minimum(np.minimum(field, xy_clip), min(z, cells - z))
    image = vtkImageData()
    h = period / resolution
    image.SetDimensions(n, n, n)
    image.SetOrigin(-h / 2, -h / 2, -h / 2)
    image.SetSpacing(h, h, h)
    image.GetPointData().SetScalars(numpy_to_vtk(volume.ravel(), deep=False))
    contour = vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, 1e-6)
    contour.Update()
    poly = contour.GetOutput()
    _health(poly)
    writer = vtkSTLWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(poly)
    writer.SetFileTypeToBinary()
    if not writer.Write():
        raise ValueError("STL export failed")
    reader = vtkSTLReader()
    reader.SetFileName(str(path))
    reader.Update()
    _health(reader.GetOutput())
    return {
        "voxels": n**3,
        "field_bytes": volume.nbytes,
        "triangles": poly.GetNumberOfPolys(),
        "spacing_mm": h,
        "bounds_mm": reader.GetOutput().GetBounds(),
    }
