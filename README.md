# Planespotter

A Lightroom Classic plugin for aircraft photos, with four commands and an export choice:

- **Crop aircraft** finds the aircraft and crops around it, with the fuselage on the horizontal centre line. You choose the ratio (16:9 by default, nine others, or your own), the space left, right, above and below the aircraft, and what to do with several aircraft. It can also straighten tilted photos with Lightroom's Level. Each photo gets a crop note.
- **Fix dark corners** evens out dark corners in clear sky, using the lens profile and the manual Vignetting sliders.
- **Apply Auto color** runs Auto tone and Auto white balance on all selected photos, and AI Denoise on raw photos with a strength chosen from the ISO and your edits. It then chooses Texture, Clarity and Dehaze for each photo from how the aircraft looks. You tick which sliders it may set. Denoise needs Lightroom Classic 15.3 or later.
- **Sort by aircraft type** reads the registrations on the aircraft (for example VN-A888), looks up their types (A359), and files the photo in collections by type and registration, with keywords if you like. A photo whose largest aircraft cannot be read can take its registration from a similar photo taken seconds apart.
- **Planespotter - by aircraft type**, a choice in Lightroom's Export dialog, puts the exported files in folders by type and registration, as the keywords of the sorted photos say.

Edits are ordinary Lightroom settings, so you can change or undo them. Photos that need checking go into a review collection: Crop and Sort make a new one for each run (under "Planespotter - Crop review" and "Registration review"), and Fix dark corners uses "Planespotter - Needs review". Photos are processed on your PC and are not uploaded. If "Search online" is ticked while sorting or exporting, a registration that the local database cannot settle is sent to [adsbdb.com](https://www.adsbdb.com); only that text is sent.

> **Status: early version.** Crop and Fix dark corners pass automated tests, but neither has been confirmed inside Lightroom yet. For Apply Auto color, the Auto and Denoise calls it relies on were tried in Lightroom 15.5.1, but the finished command has not been confirmed yet. The Texture, Clarity and Dehaze step has never been run inside Lightroom, and its thresholds are estimates tuned on synthetic images only. Sort by aircraft type and the export choice have not been confirmed inside Lightroom either, and their matching thresholds were tuned on only about 15 real photos. The similarity default is provisional. Try everything on virtual copies first.

## Requirements

- Windows
- Lightroom Classic 13 or later (not the cloud-based Lightroom)
- Python 3.12
- Internet access during setup, to download packages, five models (about 340 MB) and the aircraft database (9 MB)

A graphics card speeds up aircraft detection. Without a usable one, the plugin runs on the CPU.

## Install

1. Download or clone this repository into a folder you will keep.
2. In PowerShell, go to that folder and run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
3. In Lightroom Classic, open `File > Plug-in Manager`, click `Add`, and choose the `planespotter.lrplugin` folder.

If you move the folder later, run setup and add the plugin again. After an update, click `Reload Plug-in` in the Plug-in Manager (or restart Lightroom).

## Use

1. Select one or more photos.
2. Open `File > Plug-in Extras` and choose a command.
3. Read the summary, then check the review collection.

To export into folders, run Sort by aircraft type on the photos first, with keywords saved. Then choose `File > Export`, set `Export To` to `Planespotter - by aircraft type`, and pick an output folder.

The first run of Fix dark corners asks to do a one-time setup, which adds a grey test image to your catalog. You can remove it afterwards.

See [HOW-TO-USE.md](HOW-TO-USE.md) for review reasons, limits and undo. Its `d:\Coding\Planespotter` paths are examples; use your own folder.

## System design

The plugin has two parts. The **Lua plugin** runs inside Lightroom: it shows the dialogs, exports photos and changes settings. The **Python engine** runs as a separate program: it looks at the exported pictures and calculates the settings. The engine never touches your catalog or originals.

```mermaid
flowchart TB
    subgraph plugin["Lua plugin, inside Lightroom"]
        auto["Apply Auto color"]
        crop["Crop aircraft"]
        corners["Fix dark corners"]
        sort["Sort by aircraft type,<br/>export by aircraft type"]
        common["Common.lua<br/>shared helpers"]
    end

    develop["Lightroom Develop<br/>Auto, AI Denoise"]
    catalog[("Lightroom catalog<br/>develop settings,<br/>collections, keywords,<br/>plugin fields")]
    folder[/"Temporary folder<br/>JPEGs, job.tsv,<br/>result.tsv"/]

    subgraph engine["Python engine, separate program"]
        direction LR
        scripts["One script<br/>per task"] --> shared["Shared<br/>analysis code"] --> model[("Aircraft detector<br/>RF-DETR Small,<br/>and for cropping and<br/>reading an outline<br/>model, GPU or CPU")]
        scripts --> text[("Text models<br/>PP-OCRv5, CPU")]
        scripts --> data[("Aircraft database,<br/>on the PC")]
    end

    web["adsbdb.com<br/>(optional)"]

    auto --> common
    crop --> common
    corners --> common
    sort --> common
    scripts -.->|"registration only"| web
    auto -->|"one photo at a time"| develop
    develop --> catalog
    common <-->|"export photos,<br/>write settings"| catalog
    common <--> folder
    folder <--> engine
```

| Command | Lua files | Engine script | Shared analysis code |
|---|---|---|---|
| Crop aircraft | `CropAircraft.lua`, `Metadata.lua` (crop note) | `main.py` | `detect.py` (finds the aircraft), `fuselage.py` (outlines it and finds the fuselage), `geometry.py` (crop maths), `blank.py` (empty corners after straightening) |
| Fix dark corners | `FixCorners.lua`, `Calibration.lua` (first run) | `fix_corners.py`, `calibrate.py` (first run) | `detect.py`, `geometry.py`, `vignette.py` (sky brightness) |
| Apply Auto color | `AutoColor.lua`, `Denoise.lua`, `Presence.lua` | `presence.py` | `detect.py`, `vignette.py` |
| Sort and export by aircraft type | `SortByType.lua`, `ExportByType.lua`, `Identify.lua`, `Metadata.lua` (what Sort remembers) | `identify.py` | `detect.py`, `fuselage.py` (outline), `ocr.py` (reads the lettering), `registry.py` (aircraft database and matching), `online.py` (adsbdb search) |
| Similar photos (part of Sort) | `Similar.lua` | `similar.py` | `detect.py`, `fuselage.py` (cuts out the aircraft) |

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
| Crop aircraft | If ticked, turns on Level before the export. If the batch fails or is canceled, the old settings are put back. |
| Fix dark corners | Turns on the lens profile, then repeats the batch up to 3 times: measure, adjust, measure again. Unfinished photos get their old settings back. The first run measures Lightroom's vignetting sliders on a grey test image. |
| Apply Auto color | Does Auto and Denoise first, without the engine (see below). The batch then sets Texture, Clarity and Dehaze. |
| Sort by aircraft type | Photos with a registration keyword are not exported for reading; their types are looked up without the models. Sorting then writes collections, keywords and plugin fields. |
| Export | Reads nothing from the pictures. It follows the keywords and moves Lightroom's finished files into folders, with a copy for each registration. |

### Reading the registrations

```mermaid
flowchart LR
    find["Find each aircraft<br/>and its outline"] --> read["Read the text<br/>on it, in tiles"] --> match["Match with the<br/>database"] --> search["Search adsbdb.com<br/>if needed and ticked"]
```

Every aircraft is read, the largest first; further ones under about 400 px long are skipped, because their lettering is not legible. Signs, vehicles and anything else outside an aircraft's outline are not read. Each line of lettering is read several times in slightly different ways, and the readings have to agree. If they disagree on a whole line, a word with a dash on which they do agree still counts. A weak reading also counts if the end of the registration is read clearly elsewhere on the aircraft. A wrong folder is worse than a photo to review, so only a registration found in the database or online is accepted, and doubtful readings go to review. Several registrations on one aircraft count only if every one is sure.

After all photos are read, one whose largest aircraft has no readable registration can take that of a similar photo from the same camera, taken up to the seconds you set before or after it. The largest aircraft of the two photos are compared, cut out from their background, directly or through the frames between them. Photos at most 5 seconds apart need 10 points less similarity than you set (80% with the 90% default). If two registrations fit, the photo stays in review.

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

- Left and right are as you see the photo. The plugin does not detect which end is the nose, so it cannot set the space before the nose and after the tail separately.
- The fuselage height is estimated from the aircraft's outline, and can be a few percent of the crop height off.
- Very small aircraft can be missed, and distant birds can be mistaken for aircraft.
- Fix dark corners needs clear sky in at least two corners. It can mistake a naturally uneven sky for lens darkening.
- Apply Auto color switches to Develop and works on one photo at a time, so leave Lightroom alone while it runs.
- The Denoise strengths are starting values, not Adobe's. Adjust them in the dialog.
- The Texture, Clarity and Dehaze amounts are a starting point, not a proven setting. The sliders act on the whole photo, so a strong Dehaze also deepens the sky.
- The registration must be legible. Head-on, distant and blurred shots go to review.
- Crop frames only the largest of several aircraft. Sort reads every one that is large enough, but a photo that already has a registration keyword is not read again.
- Export needs photos that Sort has dealt with, with keywords saved.
- Two aircraft with the same livery and type, photographed within the seconds you set before or after, can be confused. Shorter times are the best protection.
- The detector only knows aeroplanes, so helicopters and very small aircraft can end up under "No aircraft".
- The aircraft database and adsbdb.com can be missing new aircraft or be out of date. Run setup again to refresh the database.

## Tests

After setup, from the repository folder:

```powershell
planespotter.lrplugin\.venv\Scripts\python.exe -m pytest tests
```

## License

[MIT](LICENSE). The models and the aircraft database are downloaded during setup and are not part of this repository.

- RF-DETR Small and RF-DETR Seg Small by Roboflow (Apache-2.0), from ONNX conversions by [open-noodle](https://huggingface.co/open-noodle/rfdetr-small) and [Younicorn](https://huggingface.co/Younicorn/rf-detr-seg-small-ONNX).
- PP-OCRv5 mobile [text detector](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx) and [English recogniser](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx) by PaddlePaddle (Apache-2.0).
- Aircraft database: [tar1090-db](https://github.com/wiedehopf/tar1090-db) (branch `csv`), based on data from Mictronics. It states no licence, so it is downloaded at setup and not redistributed here.
- DINOv2 Small by Meta (Apache-2.0), from an [ONNX conversion by onnx-community](https://huggingface.co/onnx-community/dinov2-small), which states no licence of its own.
- Online search: [adsbdb.com](https://www.adsbdb.com).
