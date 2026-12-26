"""Write the flat grey image used to calibrate the corner fix.

usage: make_gray.py [OUTPUT.tif]
"""
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

SIZE = (3000, 2000)
LEVEL = 89  # about 10% linear, which leaves room for brightening
NOISE = 2.0  # so that 8-bit rounding averages out


def main(argv):
    path = (Path(argv[0]) if argv
            else Path(__file__).parent / "calibration" / "planespotter-gray.tif")
    path.parent.mkdir(parents=True, exist_ok=True)
    noise = np.random.default_rng(1).normal(LEVEL, NOISE, SIZE[::-1])
    grey = Image.fromarray(np.clip(np.rint(noise), 0, 255).astype(np.uint8))
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    part = f"{path}.part"  # never leave half an image behind
    grey.convert("RGB").save(part, "TIFF", icc_profile=profile)
    os.replace(part, path)
    print(path.resolve())


if __name__ == "__main__":
    main(sys.argv[1:])
