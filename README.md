# Planespotter

A Lightroom Classic plugin for aircraft photos, with three commands:

- **Crop aircraft to 16:9** finds the aircraft and crops around it, with the fuselage on the horizontal centre line and the same space before the nose and after the tail. You choose how much: 0 to 100% of the aircraft's length, 30% by default. It can also straighten tilted photos with Lightroom's Level.
- **Fix dark corners** evens out dark corners in clear sky, using the lens profile and the manual Vignetting sliders.
- **Apply Auto color** runs Auto tone and Auto white balance on all selected photos, and AI Denoise on raw photos with a strength chosen from the ISO and your edits. It then chooses Texture, Clarity and Dehaze for each photo from how the aircraft looks. You tick which sliders it may set. Denoise needs Lightroom Classic 15.3 or later.

Edits are ordinary Lightroom settings, so you can change or undo them. Photos that need checking go into a "Planespotter - Needs review" collection. Photos are processed on your PC and are not uploaded.

> **Status: early version.** Crop and Fix dark corners pass automated tests, but neither has been confirmed inside Lightroom yet. For Apply Auto color, the Auto and Denoise calls it relies on were tried in Lightroom 15.5.1, but the finished command has not been confirmed yet. The Texture, Clarity and Dehaze step has never been run inside Lightroom, and its thresholds are estimates tuned on synthetic images only. Try all three on virtual copies first.

## Requirements

- Windows
- Lightroom Classic 13 or later (not the cloud-based Lightroom)
- Python 3.12
- Internet access during setup, to download packages and two models (about 238 MB)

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

## System design

The plugin has two parts. The **Lua plugin** runs inside Lightroom: it shows the dialogs, exports photos and changes settings. The **Python engine** runs as a separate program: it looks at the exported pictures and calculates the settings. The engine never touches your catalog or originals.

```mermaid
flowchart TB
    subgraph plugin["Lua plugin, inside Lightroom"]
        auto["Apply Auto color"]
        crop["Crop aircraft<br/>to 16:9"]
        corners["Fix dark corners"]
        common["Common.lua<br/>shared helpers"]
    end

    develop["Lightroom Develop<br/>Auto, AI Denoise"]
    catalog[("Lightroom catalog<br/>develop settings,<br/>review collection")]
    folder[/"Temporary folder<br/>JPEGs, job.tsv,<br/>result.tsv"/]

    subgraph engine["Python engine, separate program"]
        direction LR
        scripts["One script<br/>per task"] --> shared["Shared<br/>analysis code"] --> model[("Aircraft detector<br/>RF-DETR Small,<br/>and for cropping an<br/>outline model,<br/>GPU or CPU")]
    end

    auto --> common
    crop --> common
    corners --> common
    auto -->|"one photo at a time"| develop
    develop --> catalog
    common <-->|"export photos,<br/>write settings"| catalog
    common <--> folder
    folder <--> engine
```

| Command | Lua files | Engine script | Shared analysis code |
|---|---|---|---|
| Crop aircraft to 16:9 | `CropAircraft.lua` | `main.py` | `detect.py` (finds the aircraft), `fuselage.py` (outlines it and finds the fuselage), `geometry.py` (crop maths), `blank.py` (empty corners after straightening) |
| Fix dark corners | `FixCorners.lua`, `Calibration.lua` (first run) | `fix_corners.py`, `calibrate.py` (first run) | `detect.py`, `geometry.py`, `vignette.py` (sky brightness) |
| Apply Auto color | `AutoColor.lua`, `Denoise.lua`, `Presence.lua` | `presence.py` | `detect.py`, `vignette.py` |

### One batch

Photos that the engine has to look at are handled in batches of up to 20:

```mermaid
sequenceDiagram
    participant P as Lua plugin
    participant L as Lightroom
    participant E as Python engine

    P->>L: Export the batch
    L-->>P: Temporary JPEGs
    P->>E: Start with job.tsv
    E->>E: Find the aircraft, measure, calculate
    E-->>P: result.tsv
    P->>P: Check that every photo has a valid result
    P->>L: Write the settings
    P->>P: Empty the temporary folder
```

| Command | Around that batch |
|---|---|
| Crop aircraft to 16:9 | If ticked, turns on Level before the export. If the batch fails or is canceled, the old settings are put back. |
| Fix dark corners | Turns on the lens profile, then repeats the batch up to 3 times: measure, adjust, measure again. Unfinished photos get their old settings back. The first run measures Lightroom's vignetting sliders on a grey test image. |
| Apply Auto color | Does Auto and Denoise first, without the engine (see below). The batch then sets Texture, Clarity and Dehaze. |

### Apply Auto color

```mermaid
flowchart TB
    subgraph one["One photo at a time, in Develop"]
        direction LR
        tone["Auto tone"] --> keep["Put unticked<br/>sliders back"] --> wb["Auto white<br/>balance"] --> denoise["AI Denoise<br/>amount from ISO,<br/>edits and crop"]
    end
    subgraph many["In batches, with the engine"]
        direction LR
        export["Export"] --> measure["Find and measure<br/>the aircraft"] --> set["Set Texture,<br/>Clarity, Dehaze"]
    end
    one --> many
```

Every step is optional, and values you already set are kept. Denoise comes after Auto because brightening a photo makes its noise stronger. Texture, Clarity and Dehaze come last, so that they are judged on the improved photo.

## Known limits

- The crop uses the same space on both sides, because the plugin does not detect which end is the nose.
- The fuselage height is estimated from the aircraft's outline, and can be a few percent of the crop height off.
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

[MIT](LICENSE). The models are downloaded during setup and are not part of this repository, both by Roboflow (Apache-2.0): RF-DETR Small, from an [ONNX conversion by open-noodle](https://huggingface.co/open-noodle/rfdetr-small), and RF-DETR Seg Small, from an [ONNX conversion by Younicorn](https://huggingface.co/Younicorn/rf-detr-seg-small-ONNX).
