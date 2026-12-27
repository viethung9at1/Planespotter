# Planespotter

A Lightroom Classic plugin for aircraft photos, with three commands:

- **Crop aircraft to 16:9** finds the aircraft and crops around it, leaving the same space before the nose and after the tail. You choose how much: 0 to 100% of the aircraft's length, 30% by default. It can also straighten tilted photos with Lightroom's Level.
- **Fix dark corners** evens out dark corners in clear sky, using the lens profile and the manual Vignetting sliders.
- **Apply Auto color** runs Auto tone and Auto white balance on all selected photos, and AI Denoise on raw photos with a strength chosen from the ISO and your edits. It then chooses Texture, Clarity and Dehaze for each photo from how the aircraft looks. You tick which sliders it may set. Denoise needs Lightroom Classic 15.3 or later.

Edits are ordinary Lightroom settings, so you can change or undo them. Photos that need checking go into a "Planespotter - Needs review" collection. Photos are processed on your PC and are not uploaded.

> **Status: early version.** Crop and Fix dark corners pass automated tests, but neither has been confirmed inside Lightroom yet. For Apply Auto color, the Auto and Denoise calls it relies on were tried in Lightroom 15.5.1, but the finished command has not been confirmed yet. The Texture, Clarity and Dehaze step has never been run inside Lightroom, and its thresholds are estimates tuned on synthetic images only. Try all three on virtual copies first.

## Requirements

- Windows
- Lightroom Classic 13 or later (not the cloud-based Lightroom)
- Python 3.12
- Internet access during setup, to download packages and the detector (about 114 MB)

A graphics card speeds up aircraft detection. Without a usable one, the plugin runs on the CPU.

## Install

1. Download or clone this repository into a folder you will keep.
2. In PowerShell, go to that folder and run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
3. In Lightroom Classic, open `File > Plug-in Manager`, click `Add`, and choose the `planespotter.lrplugin` folder.

If you move the folder later, run setup and add the plugin again.

## Use

1. Select one or more photos.
2. Open `File > Plug-in Extras` and choose a command.
3. Read the summary, then check the review collection.

The first run of Fix dark corners asks to do a one-time setup, which adds a grey test image to your catalog. You can remove it afterwards.

See [HOW-TO-USE.md](HOW-TO-USE.md) for review reasons, limits and undo. Its `d:\Coding\Planespotter` paths are examples; use your own folder.

## Known limits

- The crop uses the same space on both sides, because the plugin does not detect which end is the nose.
- Very small aircraft can be missed, and distant birds can be mistaken for aircraft.
- Fix dark corners needs clear sky in at least two corners. It can mistake a naturally uneven sky for lens darkening.
- Apply Auto color switches to Develop and works on one photo at a time, so leave Lightroom alone while it runs.
- The Denoise strengths are starting values, not Adobe's. Adjust them in the dialog.
- The Texture, Clarity and Dehaze amounts are a starting point, not a proven setting. The sliders act on the whole photo, so a strong Dehaze also deepens the sky.

## Tests

After setup, from the repository folder:

```powershell
planespotter.lrplugin\.venv\Scripts\python.exe -m pytest tests
```

## License

[MIT](LICENSE). The detector is downloaded during setup and is not part of this repository: RF-DETR Small by Roboflow (Apache-2.0), from an [ONNX conversion by open-noodle](https://huggingface.co/open-noodle/rfdetr-small).
