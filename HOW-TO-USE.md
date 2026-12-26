# Planespotter: crop aircraft photos to 16:9

## Install (once)
1. In PowerShell, run: `powershell -ExecutionPolicy Bypass -File d:\Coding\Planespotter\setup.ps1`. It needs Python 3.12 and internet access to download the detector (about 114 MB) and packages.
2. In Lightroom Classic, open `File > Plug-in Manager`, click `Add`, and choose `d:\Coding\Planespotter\planespotter.lrplugin`.
3. Check that the plugin shows as enabled. Keep the folder where it is; if you move it, run setup and add it again.

## Crop photos
1. In the Library module, select one or more photos. Start with a few.
2. Choose `Library > Plug-in Extras > Crop aircraft to 16:9`.
3. Wait for the progress bar, then read the summary.
4. Open the "Planespotter - Needs review" collection and check those photos.

**Before using it on many photos:** the crop conversion has not yet been proven inside Lightroom. Try about 10 virtual copies first: landscape, portrait-orientation, mirrored, already cropped, straightened, too tight and no aircraft. Check the framing, the review collection and Undo.

**What you get:** a 16:9 crop with space equal to 30% of the aircraft's length before the nose and after the tail. Head-on shots may have more side space so that the full height fits. An existing straighten angle is kept.

## Why a photo needs review
| Reason | What to do |
|---|---|
| Less than 30% space on a side | Accept it, or adjust the crop by hand |
| Crop under 1920 px wide | Check that it is sharp enough for your use |
| Low confidence | Check that it framed an aircraft, not a bird |
| Several aircraft | Check that the right one was framed |
| No aircraft found, cut off, or cannot fit whole in 16:9 | Photo was not changed; crop it by hand |
| Orientation unknown, or size does not match its crop settings | Photo was not changed; Lightroom gave unusable information |
| Could not be analysed, or export failed | Photo was not changed; see the log |

The collection is not emptied between runs.

## Small aircraft
Tested by pasting cut-out aircraft of known size onto sky backgrounds (not real photos, and only five aircraft). Width is the aircraft's share of the photo's long edge.

| Width | Found and framed correctly |
|---|---|
| 20% | 15 of 15 |
| 10% | 14 of 15 |
| 5% | 13 of 15 |
| 2% to 3% | 12 of 15 |

So it is reliable for ordinary side views down to about 5%, and often works down to 2%. Weak cases:
- Head-on views below about 10%: thin wingtips and the fin can be left out of the detected box. The crop may then be tighter than intended.
- Unusual aircraft, such as ultralights, below about 3%: often not found.
- Distant birds can look like tiny aircraft.

A tiny aircraft also gives a tiny crop, flagged "under 1920 px wide".

## Undo
Press `Ctrl+Z` right after a run (once per batch of 20), or select the photos and use Reset Crop later. Reset Crop returns to the full photo, not to an earlier custom crop. Making the review collection is a separate Undo step.

## If it fails
Run `setup.ps1` again, then check the log path shown in the error message (`planespotter.log` in your temp folder).

## Credits
Detector: RF-DETR Small by Roboflow (Apache-2.0), COCO weights, ONNX conversion from https://huggingface.co/open-noodle/rfdetr-small at revision `2273529e3faaf306659186df6da4333bc2a763dc`. Photos are processed on this PC and are not sent anywhere.

## Tests
`planespotter.lrplugin\.venv\Scripts\python.exe -m pytest tests`, run from `d:\Coding\Planespotter`.
