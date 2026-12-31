# Planespotter

A Lightroom Classic plugin for aircraft photos, with four commands and an export choice:

- **Crop aircraft** finds the aircraft and crops around it, with the fuselage on the horizontal centre line. You choose the ratio (16:9 by default, nine others, or your own), the space left, right, above and below the aircraft, and what to do with several aircraft. It can also straighten tilted photos with Lightroom's Level. Each photo gets a crop note.
- **Fix dark corners** evens out dark corners in clear sky, using the lens profile and the manual Vignetting sliders.
- **Apply Auto color** runs Auto tone and Auto white balance on all selected photos, and AI Denoise on raw photos with a strength chosen from the ISO and your edits. It then chooses Texture, Clarity and Dehaze for each photo from how the aircraft looks. You tick which sliders it may set. Denoise needs Lightroom Classic 15.3 or later.
- **Sort by aircraft type** reads the registrations on the aircraft (for example VN-A888), looks up their types (A359), and files the photo in collections by type and registration, with keywords if you like. A photo whose largest aircraft cannot be read can take its registration from a similar photo taken seconds apart. A sort note on the photo says what is left to check.
- **Planespotter - by aircraft type**, a choice in Lightroom's Export dialog, puts the exported files in folders by type and registration, as the keywords of the sorted photos say.

Edits are ordinary Lightroom settings, so you can change or undo them. Each command notes on a photo why it needs checking ("Crop note", "Corner note", "Color note", "Sort note") and puts it in a review collection of its own, a new one for each run, under "Planespotter - Crop review", "Planespotter - Corner review", "Planespotter - Color review" or "Registration review". Photos are processed on your PC and are not uploaded. If "Search online" is ticked while sorting or exporting, a registration that the local database cannot settle is sent to [adsbdb.com](https://www.adsbdb.com); only that text is sent.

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
3. Read the summary, then check the review collection. The reason is in the command's note on each photo.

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
        scripts["One script<br/>per task"] --> shared["Shared<br/>analysis code"] --> model[("Aircraft detector,<br/>outline and similarity<br/>models, GPU or CPU")]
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

| Function | Lua files | Engine script | Shared analysis code |
|---|---|---|---|
| [Crop aircraft](#crop-aircraft) | `CropAircraft.lua`, `Metadata.lua` (crop note) | `main.py` | `detect.py` (finds the aircraft), `fuselage.py` (outlines it and finds the fuselage), `geometry.py` (crop maths), `blank.py` (empty corners after straightening) |
| [Fix dark corners](#fix-dark-corners) | `FixCorners.lua`, `Calibration.lua` (first run), `Metadata.lua` (corner note) | `fix_corners.py`; `make_gray.py` and `calibrate.py` (first run) | `detect.py`, `geometry.py`, `vignette.py` (sky brightness) |
| [Apply Auto color](#apply-auto-color) | `AutoColor.lua`, `Denoise.lua`, `Presence.lua`, `Metadata.lua` (color note) | `presence.py` | `detect.py`, `vignette.py` |
| [Sort by aircraft type](#sort-by-aircraft-type) | `SortByType.lua`, `Identify.lua`, `Metadata.lua` (sort note, what Sort remembers) | `identify.py` | `detect.py`, `fuselage.py` (outline), `ocr.py` (reads the lettering), `registry.py` (aircraft database and matching), `online.py` (adsbdb search) |
| [Similar photos](#similar-photos) (part of Sort) | `Similar.lua` | `similar.py` | `detect.py`, `fuselage.py` (cuts out the aircraft) |
| [Export by aircraft type](#export-by-aircraft-type) | `ExportByType.lua`, `Identify.lua` | `identify.py` (only to look up types) | `registry.py`, `online.py` |

`Info.lua` registers the four commands, the export choice and the plugin's metadata fields with Lightroom.

### How the two parts talk

The plugin writes `job.tsv`, one line per photo, starts a script, and reads `result.tsv`. Both files are UTF-8, tab separated, with `.` as the decimal mark. The columns are listed at the top of each script.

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

Photos are handled in batches of up to 20 (comparing similar photos uses larger groups). The same rules apply to every function:

- A photo that cannot be analysed gets a result that says so; it does not stop the batch.
- A missing or unreadable result stops the run before that batch is written.
- The engine writes its result to a `.part` file and renames it, so a half-written result is never read.
- Videos and missing originals are left out and counted in the summary (the export does not offer videos).
- Engine output goes to `planespotter.log` in the temp folder.
- The models run on the GPU through DirectML, and fall back to the CPU if that fails. The text models always run on the CPU.

### Finding the aircraft

Every script that looks for aircraft uses `detect.py` (RF-DETR Small):

1. Look at the whole picture. A box counts from a score of 0.30, if "airplane" is the model's first choice.
2. If no box is sure (0.60 or more), also look at overlapping tiles, at higher zoom.
3. Join duplicate boxes, and drop unsure boxes smaller than 1.5% of the long edge (often birds).
4. Order by size, sure boxes outranking unsure ones. The first is the **main aircraft**; look at it again, zoomed in, for more exact nose and tail edges.

### Crop aircraft

```mermaid
flowchart LR
    level["Turn on Level<br/>(if ticked)"] --> export["Export<br/>3000 px"] --> find["Find the aircraft<br/>and its fuselage"] --> plan["Plan the crop"] --> write["Write crop, note<br/>and review list"]
```

- **Straightening.** Level is turned on only for photos with no crop angle and no Transform of their own. Photos with a Transform are exported uncropped, so that `blank.py` can find the empty white wedges and keep the crop out of them. A turn of more than 3 degrees is flagged.
- **Fuselage.** `fuselage.py` outlines the aircraft (RF-DETR Seg Small), removes the parts clearly thinner than the thickest (wings, fin, gear), and takes the centre of the largest piece left. Without an outline, the middle of the box is used.
- **Planning** (`geometry.py`, no image or Lightroom code):
  1. Turn the box into the displayed, straightened photo, allowing for orientation and crop angle.
  2. The wanted width is the larger of: the aircraft with your Left and Right space, and the width needed for your Up and Down space around a centred fuselage.
  3. Take the widest crop up to that width that keeps the fuselage on the centre line, the aircraft inside the crop, and the crop inside the photo.
  4. If no size can do that, give up centring and keep the whole aircraft. If even that fails, leave the photo unchanged.
- **Writing.** Crop settings, the crop note and the review collection are one Undo step per batch. After an error or Cancel, straightened photos that were not cropped get their old settings back.

Another aircraft at least half as long as the main one counts as "several aircraft"; your choice in the dialog decides what happens.

### Fix dark corners

**One-time setup.** How Lightroom's Vignetting sliders change brightness is measured, not assumed. `make_gray.py` writes a flat grey image; the plugin adds it to the catalog and exports it 28 times with different settings; `calibrate.py` turns these into a table of brightness by distance from the centre, saved as `engine/vignette_response.json`. Two of the exports are cropped, to check that the sliders follow the uncropped frame. If that check fails, only uncropped photos are corrected.

**Each photo:**

```mermaid
flowchart LR
    profile["Turn on the<br/>lens profile"] --> export["Export<br/>1500 px"] --> sky["Sample the<br/>clear sky"] --> fit["Fit Amount<br/>and Midpoint"] --> apply["Apply"]
    apply -->|"not even yet,<br/>up to 3 measurements"| export
```

- A photo with a post-crop vignette or a negative Vignetting Amount is taken to be a deliberate look, and is not changed.
- **Sky sampling** (`vignette.py`). The picture is divided into small blocks. Clipped, textured and aircraft blocks are dropped, and the largest connected area of similar brightness is taken as sky. It must cover at least 5% of the picture and reach two corners.
- **Fit.** The sky is modelled as a smooth gradient plus lens darkening around the centre of the uncropped frame. Outliers such as cloud are given less weight. The fit gives slider values directly, preferring Midpoint 50 and the smaller correction.
- **Feedback.** Each new measurement shows how strongly this photo really reacts, and the next setting allows for that. The photo is finished when the corners are within 0.07 EV of even. Otherwise the best measured setting is kept, or the original if nothing was better.
- **Doubt.** The fit is repeated allowing the sky itself to curve. If little darkening then remains, the photo is flagged "sky may be naturally uneven".

`state.json`, next to the job file, keeps the aircraft boxes, the sky blocks and earlier measurements between passes. After an error or Cancel, unfinished photos get their original lens settings back.

After each batch, a finished photo gets its corner note (emptied if there is nothing to check), and those to check go into this run's collection in "Planespotter - Corner review".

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

**In Develop.** Lightroom's Auto and Denoise only act on the open photo, so the plugin:

- decides from the settings what each photo needs, and does not open a photo that needs nothing;
- after selecting a photo, waits until Develop has really loaded it, and checks again before each action;
- waits after each action until the settings change (Auto) or the Denoise step appears;
- goes back to your module and selection at the end.

A second run is refused while one is going on (a mark left by a crash expires after 10 minutes).

**Review.** Only problems are flagged, such as Auto having no effect or no sure aircraft; values of yours that are kept are not. At the end of the run, also after an error, each photo with a problem gets a color note and goes into this run's collection in "Planespotter - Color review", as one Undo step.

**Denoise amount.** `Denoise.lua` picks the amount for the ISO range of the *effective ISO*: ISO × 2^(Exposure + Shadows above 0 ÷ 100) × crop factor (1 ÷ area kept, at most 4).

**Texture, Clarity and Dehaze.** `presence.py` measures the aircraft in a 3000 px export. Each measurement is scaled to a share from 0 to 1, and multiplied by the highest amount you allow. A photo without a sure aircraft is left alone.

| Measurement | Share goes from 0 to 1 over | Used for |
|---|---|---|
| Darkest parts of the aircraft (haze) | 25 to 80 (8-bit) | Dehaze = haze |
| Contrast on the aircraft | 90 to 200 (8-bit) | Clarity, more when low: 0.3 + 0.7 × (1 - contrast) |
| Grain in smooth areas beside it (noise) | 1.5 to 5.0 (8-bit); 0.5 if unknown | Texture × (1 - noise); Clarity × (1 - 0.5 × noise) |
| Aircraft length (size) | 300 to 1000 px | Texture × size |

Clarity is also multiplied by (1 - 0.5 × haze) when Dehaze is in use, because the two add up.

### Sort by aircraft type

```mermaid
flowchart TB
    photos["Selected photos"] --> has{"Has a registration<br/>keyword?"}
    has -->|"yes"| lookup["Look up the type"]
    has -->|"no"| read["Export, find each aircraft,<br/>read its lettering,<br/>match with the database"]
    lookup --> file["Collections, keywords,<br/>plugin fields"]
    read --> file
    file --> similar["After all batches:<br/>similar photos"]
```

**Keywords come first.** A registration keyword is trusted: the photo is not read again, and no models are loaded to look up its type. This is also how you correct a photo.

**Reading** (`identify.py`, `ocr.py`), from a 6000 px export:

- Every aircraft is read, the main one first; further ones under 400 px long are skipped, and so are further ones without an outline.
- Only text that lies on an aircraft's outline is read, so signs and vehicles are not.
- Each line of lettering is read several times in slightly different ways, and 6 of 7 readings must agree. If they disagree on a whole line, a word with a dash on which they do agree still counts.

**Matching** (`registry.py`). A wrong folder is worse than a photo to review, so only a registration found in the database or online is accepted:

| Reading | Needs a score of |
|---|---|
| Exact match in the database | 0.65 |
| Exact match that has a look-alike there (0/O, 1/I, 8/B and so on) | 0.90 |
| Not in the database, searched online | 0.90 |

A weak reading also counts if at least 3 variants agree on it and the end of the registration is read clearly elsewhere on the aircraft. Several registrations on one aircraft count only if every one is sure.

**Online search** (`online.py`, if ticked). Only the registration is sent. Requests are at most one a second, stop for the batch after 3 failures or a rate limit, and answers are cached in `engine/models/online.sqlite` ("unknown" for 30 days).

**Filing** (`SortByType.lua`):

| Written | Contents |
|---|---|
| Collections in "Planespotter - Aircraft types" | A set per type with a collection per registration, "No aircraft", a review collection per run, and "Registration from similar photos" |
| Keywords (if ticked) | Under "Aircraft registration" and "Aircraft type" |
| Plugin fields on the photo | `sortNote` ("Sort note" in the Metadata panel: what is left to check, else empty), and hidden: `sortResult` (review or none), `mainRegistration` (on the largest aircraft), `mainUnread` (something is left to check) |

A later run moves a photo to its new collections and replaces its sort note; only a partly read photo whose keywords you have not changed keeps the note, as it keeps its place in review. A keyword that you typed is never removed while something on the photo is unresolved.

### Similar photos

After all photos are read, one whose largest aircraft has no readable registration ("no registration found" or "registration unclear") can take that of a similar photo.

1. Candidates are photos from the same camera, taken up to the seconds you set before or after a photo whose main registration is known. A photo that got its registration this way does not pass it on until you confirm it.
2. `similar.py` cuts the main aircraft out of its background and turns it into a DINOv2 feature; similarity is the cosine between two features.
3. A photo is linked to the source directly, or through a chain of similar frames. Photos at most 5 seconds apart need 10 points less similarity than you set (80% with the 90% default).
4. If two registrations fit, the photo stays in review as "similar to several registrations".

### Export by aircraft type

The export is an export service in Lightroom's Export dialog. It reads nothing from the pictures; it follows the keywords and the fields that Sort stored.

```mermaid
flowchart TB
    check{"Has every photo<br/>been sorted?"} -->|"no"| stop["Export nothing,<br/>say how many"]
    check -->|"yes"| types["Get each photo's types<br/>from its keywords,<br/>else look them up"]
    types --> move["Copy or move each rendered<br/>file into its folders"]
```

- A file goes to `type\registration`. With several registrations it is copied into each folder.
- A photo without a registration goes to `No aircraft` or `Unknown registration`.
- Folder names are made safe for Windows. No file is overwritten ("-2", "-3"), and an XMP sidecar goes with its photo.
- Python is only needed if a type cannot be taken straight from the keywords.

### Setup

`setup.ps1` can be run again at any time. It:

1. creates the Python environment in `planespotter.lrplugin\.venv` and installs the packages in `requirements.txt`;
2. downloads the models, each pinned by revision and checked by SHA-256;
3. downloads the aircraft database and builds `aircraft.sqlite` from it. This file changes upstream, so it cannot be pinned: it is rejected if it has too few rows, and the old one is kept.

Each command checks that the files it needs exist before it starts, and says to run setup if not.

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
