"""Aircraft detector: RF-DETR Small (COCO) through ONNX Runtime.

Model is also used by fuselage.py for the outline."""
import ctypes
import sys
import uuid
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

MODEL = Path(__file__).parent / "models" / "rfdetr-small.onnx"
SIZE = 512
AIRPLANE = 5        # COCO category id; the model has 91 class slots
MIN_SCORE = 0.30    # below this a box is ignored
SURE_SCORE = 0.60   # below this a result is flagged, and tiles are scanned
TINY = 0.015        # boxes under this fraction of the long edge must be sure
                    # (distant birds score 0.45-0.56 at under 1% of the width)
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def nvidia_adapter():
    """(index, name) of the best DirectML adapter: NVIDIA first, then most memory.

    DirectML's device_id is the DXGI EnumAdapters order.
    """
    class Desc(ctypes.Structure):  # DXGI_ADAPTER_DESC1
        _fields_ = [("name", ctypes.c_wchar * 128), ("vendor", ctypes.c_uint),
                    ("device", ctypes.c_uint), ("subsys", ctypes.c_uint),
                    ("revision", ctypes.c_uint), ("video_memory", ctypes.c_size_t),
                    ("system_memory", ctypes.c_size_t), ("shared_memory", ctypes.c_size_t),
                    ("luid", ctypes.c_int64), ("flags", ctypes.c_uint)]

    def method(obj, index, *argtypes):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])

    iid = (ctypes.c_byte * 16).from_buffer_copy(
        uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)  # IDXGIFactory1
    factory = ctypes.c_void_p()
    if ctypes.WinDLL("dxgi").CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)):
        return 0, "default adapter"
    found = []
    index = 0
    while True:
        adapter = ctypes.c_void_p()
        enum = method(factory, 12, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))  # EnumAdapters1
        if enum(factory, index, ctypes.byref(adapter)):
            break
        desc = Desc()
        method(adapter, 10, ctypes.POINTER(Desc))(adapter, ctypes.byref(desc))  # GetDesc1
        if not desc.flags & 2:  # skip software adapters
            found.append((desc.vendor == 0x10DE, desc.video_memory, -index, desc.name))
        method(adapter, 2)(adapter)  # Release
        index += 1
    method(factory, 2)(factory)
    if not found:
        return 0, "default adapter"
    best = max(found)
    return -best[2], best[3]


def area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def overlap(a, b):
    """(intersection over union, intersection over the smaller box)."""
    inter = area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    if not inter:
        return 0.0, 0.0
    return inter / (area(a) + area(b) - inter), inter / min(area(a), area(b))


def merge(found):
    """Combine duplicates of (score, box): best score, and the larger box when
    one lies inside the other."""
    kept = []
    for score, box in sorted(found, reverse=True):
        for i, (s, k) in enumerate(kept):
            iou, inside = overlap(box, k)
            if iou > 0.5 or inside > 0.7:
                if inside > 0.7 and iou <= 0.5 and area(box) > area(k):
                    kept[i] = (s, box)
                break
        else:
            kept.append((score, box))
    return kept


def tile_starts(length, tile):
    if length <= tile:
        return [0]
    count = int(np.ceil((length - tile) / (tile * 0.75))) + 1
    return [round(i * (length - tile) / (count - 1)) for i in range(count)]


class Model:
    """An RF-DETR model with a square input, on the GPU if it works, else the CPU."""

    def __init__(self, path, size, outputs, gpu=True):
        self.model = str(path)
        self.size = size
        self.outputs = outputs
        self.session = None
        if gpu and "DmlExecutionProvider" in ort.get_available_providers():
            try:
                index, name = nvidia_adapter()
                options = ort.SessionOptions()
                options.enable_mem_pattern = False  # required by DirectML
                options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                self.session = ort.InferenceSession(
                    self.model, options,
                    providers=[("DmlExecutionProvider", {"device_id": index}),
                               "CPUExecutionProvider"])
                self.device = f"GPU (DirectML, adapter {index}: {name})"
                self._infer(np.zeros((1, 3, size, size), np.float32))
            except Exception as error:
                print(f"GPU failed, using CPU: {error}", file=sys.stderr)
                self.session = None
        if self.session is None:
            self._use_cpu()

    def _use_cpu(self):
        self.session = ort.InferenceSession(self.model, providers=["CPUExecutionProvider"])
        self.device = "CPU"

    def _infer(self, tensor):
        return self.session.run(self.outputs, {self.session.get_inputs()[0].name: tensor})

    def run(self, image, region):
        """The model's outputs for a region of an RGB image."""
        small = image.resize((self.size, self.size), Image.BILINEAR, box=region)
        tensor = ((np.asarray(small, np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)[None]
        try:
            return self._infer(tensor)
        except Exception as error:
            if self.device == "CPU":
                raise
            print(f"GPU failed while running, using CPU: {error}", file=sys.stderr)
            self._use_cpu()
            return self._infer(tensor)


def airplanes(logits):
    """(queries that see an aircraft, the aircraft score of every query)."""
    scores = 1 / (1 + np.exp(-logits))
    airplane = scores[:, AIRPLANE]
    # must be the model's first choice, so that a likelier bird is not taken
    return (airplane >= MIN_SCORE) & (airplane >= scores.max(axis=1)), airplane


class Detector(Model):
    def __init__(self, gpu=True, model=MODEL):
        super().__init__(model, SIZE, ["dets", "labels"], gpu)

    def _run(self, image, region):
        """(score, box) for the aircraft seen in a region of the image."""
        left, top, right, bottom = region
        dets, logits = self.run(image, region)
        keep, airplane = airplanes(logits[0])
        w, h = right - left, bottom - top
        found = []
        for (cx, cy, bw, bh), score in zip(dets[0][keep], airplane[keep]):
            box = (left + max(0.0, cx - bw / 2) * w, top + max(0.0, cy - bh / 2) * h,
                   left + min(1.0, cx + bw / 2) * w, top + min(1.0, cy + bh / 2) * h)
            found.append((float(score), tuple(float(v) for v in box)))
        return found

    def _scan_tiles(self, image):
        """Look at overlapping pieces of the image at higher zoom."""
        width, height = image.size
        found = []
        for divisor in (2, 4):
            tile = max(width, height) // divisor
            for top in tile_starts(height, tile):
                for left in tile_starts(width, tile):
                    right, bottom = min(width, left + tile), min(height, top + tile)
                    for score, box in self._run(image, (left, top, right, bottom)):
                        # a box on an inner tile border is only part of something
                        if ((left > 0 and box[0] <= left + 2)
                                or (top > 0 and box[1] <= top + 2)
                                or (right < width and box[2] >= right - 2)
                                or (bottom < height and box[3] >= bottom - 2)):
                            continue
                        found.append((score, box))
        return found

    def _tighten(self, image, box):
        """Run again zoomed on the box for more exact nose and tail edges."""
        width, height = image.size
        half = max(box[2] - box[0], box[3] - box[1], 40) * 0.75
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        region = (max(0, int(cx - half)), max(0, int(cy - half)),
                  min(width, int(cx + half + 1)), min(height, int(cy + half + 1)))
        matches = [(overlap(b, box)[0], b) for _, b in self._run(image, region)]
        best = max(matches, default=(0, box))
        return best[1] if best[0] > 0.5 else box

    def detect(self, image):
        """List of (score, box in px), largest aircraft first."""
        image = image.convert("RGB")
        found = merge(self._run(image, (0, 0) + image.size))
        if not any(score >= SURE_SCORE for score, _ in found):
            found = merge(found + self._scan_tiles(image))
        tiny = TINY * max(image.size)
        found = [(s, b) for s, b in found
                 if s >= SURE_SCORE or max(b[2] - b[0], b[3] - b[1]) >= tiny]
        # sure detections outrank unsure ones, whatever their size
        sure = [f for f in found if f[0] >= SURE_SCORE]
        found = sorted(sure or found, key=lambda f: area(f[1]), reverse=True)
        if found:
            found[0] = (found[0][0], self._tighten(image, found[0][1]))
        return found
