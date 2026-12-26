# Planespotter: crop aircraft to 16:9 and fix dark corners

Two commands: **Crop aircraft to 16:9** and **Fix dark corners**. Find them under `File > Plug-in Extras` in any module (including Develop), or `Library > Plug-in Extras` in the Library module. They are independent; run either or both.

## Install (once)
1. In PowerShell, run: `powershell -ExecutionPolicy Bypass -File d:\Coding\Planespotter\setup.ps1`. It needs Python 3.12 and internet access to download the detector (about 114 MB) and packages.
2. In Lightroom Classic, open `File > Plug-in Manager`, click `Add`, and choose `d:\Coding\Planespotter\planespotter.lrplugin`.
3. Check that the plugin shows as enabled. Keep the folder where it is; if you move it, run setup and add it again.

If the plugin was already added before an update, click `Reload Plug-in` in the Plug-in Manager (or restart Lightroom) so that the new menu item appears.

## Crop photos
1. Select one or more photos, in the Library grid or the filmstrip. Start with a few.
2. Choose `File > Plug-in Extras > Crop aircraft to 16:9`.
3. Set the space before and after the aircraft, choose whether to straighten tilted photos, then click `Crop`. Your last choices are remembered.
4. Wait for the progress bar, then read the summary.
5. Open the "Planespotter - Needs review" collection and check those photos.

**Before using it on many photos:** the crop conversion has not yet been proven inside Lightroom. Try about 10 virtual copies first: landscape, portrait-orientation, mirrored, already cropped, straightened, too tight and no aircraft. Check the framing, the review collection and Undo.

**What you get:** a 16:9 crop with the space you chose before the nose and after the tail, as a percentage of the aircraft's length (0 to 100%, normally 30%). The same amount is used on both sides. Head-on shots may have more side space so that the full height fits. An existing straighten angle is kept.

**Straightening** uses Lightroom's own `Transform > Level`, so a photo that is not tilted should stay as it is. The crop avoids the empty white corners that turning leaves. Good to know:
- Lightroom needs something level to go by, such as a horizon or buildings. Photos with only sky usually stay as they are.
- A runway or fence seen at an angle can mislead it. Photos turned more than 3 degrees go to the review collection; look over the others too.
- To undo it on one photo, set `Transform > Upright` to `Off`, then crop again with straightening unticked.
- Photos that you straightened yourself with the crop angle are not touched.
- If you also use Fix dark corners, run that first.

| Space on each side | Aircraft fills about |
|---|---|
| 10% | 83% of the width |
| 20% | 71% |
| 30% (default) | 62% |
| 50% | 50% |
| 100% | 33% |

To change a photo you already cropped, run the command again with another value. If the aircraft was cut off by a manual crop, use Reset Crop first.

## Why a cropped photo needs review
| Reason | What to do |
|---|---|
| Less than the space you chose on a side (for example "less than 30%") | Accept it, or adjust the crop by hand |
| Crop under 1920 px wide | Check that it is sharp enough for your use |
| Low confidence | Check that it framed an aircraft, not a bird |
| Turned more than 3 degrees | Check that the horizon is really level |
| Several aircraft | Check that the right one was framed |
| No aircraft found, cut off, or cannot fit whole in 16:9 | Photo was not changed; crop it by hand |
| Orientation unknown, or size does not match its crop settings | Photo was not changed; Lightroom gave unusable information |
| Could not be analysed, or export failed | Photo was not changed; see the log |

The collection is not emptied between runs.

## Small aircraft (cropping)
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

## Undo (cropping)
Press `Ctrl+Z` right after a run (once per batch of 20), or select the photos and use Reset Crop later. Reset Crop returns to the full photo, not to an earlier custom crop. Straightening and making the review collection are separate Undo steps.

## Fix dark corners

**Not yet proven inside Lightroom.** It has only been tested on synthetic images and a stand-in for Lightroom. Try it on about 10 virtual copies first: clear blue sky, overcast, sunset, broken cloud, aircraft filling the frame, portrait orientation, already cropped, lens profile off, and post-crop vignette in use. Compare before and after: corners should look even, not brighter than the middle.

### First use: setting up (once)
The first run asks to set up the corner fix. It adds a grey test image (`planespotter-gray.tif`) to your catalog and takes 28 small exports of it to measure what the Lens Vignetting sliders do. Then it carries on with your selected photos. You can remove the grey image from the catalog afterwards. If you choose Cancel, nothing changes.

To measure again (for example after a Lightroom update), delete `planespotter.lrplugin\engine\vignette_response.json` and run the command.

### Use
1. Select one or more photos, in the Library grid or the filmstrip. Fixing before cropping works best, because more of the darkening is visible.
2. Choose `File > Plug-in Extras > Fix dark corners`.
3. Wait for the progress bar, then read the summary.
4. Open the "Planespotter - Needs review" collection and check those photos.

**What it does:** turns on `Enable Profile Corrections` where it is off, then sets `Lens Corrections > Manual > Vignetting` Amount and Midpoint so that the clear sky is even. It exports each photo up to 3 times to check the result. Everything stays editable. Cancelling puts unfinished photos back to their original lens settings; finished photos keep their result.

A photo whose corners are already even keeps its sliders (the lens profile is still turned on).

### Why a photo needs review
| Reason | What it means and what to do |
|---|---|
| Vignette effect already in use | The photo has a post-crop vignette or a negative Vignetting Amount, taken to be a deliberate look. Nothing was changed. |
| Not enough clear sky | Only the lens profile was turned on. Set the sliders by hand if needed. |
| Corners uneven | One corner differs from the others (cloud, sun, hood). Check the result. |
| Sky may be naturally uneven | The photo was corrected, but a sky with a glow in the middle or darker sides looks the same as gentle lens darkening. If it now looks too bright at the edges, set the Amount back. |
| Corners still dark | The sliders could not fully even them out. Check, or finish by hand. |
| Corners too bright | The best setting found over-corrects a little. Lower the Amount if it shows. |
| Correction did not help | All lens settings were put back. |
| Slider effect on cropped photos unknown | Setting up found that the sliders behaved unexpectedly on a cropped image. Cropped photos are left unchanged. |
| Lens profile could not be turned on | No matching lens profile. The sliders were still set. |
| Orientation unknown, or size does not match its crop settings | Nothing was changed; Lightroom gave unusable information. |
| Could not be analysed, or export failed | Lens settings were put back; see the log. |

### Limits
- It needs clear, smooth sky in at least two corners of the photo. Busy ground shots mostly get the lens profile only, and so can very noisy or heavily textured skies.
- **It can mistake the sky for the lens.** A sky that is naturally brighter in the middle (sun or haze glow behind the aircraft) or darker to both the left and right (polariser, deep blue wide-angle shots) looks like dark corners and gets brightened. **Portrait photos are affected most.** In tests such photos were flagged "sky may be naturally uneven", but real skies vary, so look out for them.
- A large smooth area that is not sky (tarmac, a wall) may be measured as if it were.
- Black corners from a hood or filter cannot be recovered; crop them off.
- It is slower than cropping, because each photo is exported 2 to 3 times.

### Undo
One run makes several Undo steps (turning on the profile, one per measurement, and the review collection), so `Ctrl+Z` must be pressed repeatedly. It is often easier to select the photos and set `Lens Corrections > Manual > Vignetting` Amount back to 0, and untick `Enable Profile Corrections` if it was off before.

## If it fails
Run `setup.ps1` again, then check the log path shown in the error message (`planespotter.log` in your temp folder).

## Credits
Detector: RF-DETR Small by Roboflow (Apache-2.0), COCO weights, ONNX conversion from https://huggingface.co/open-noodle/rfdetr-small at revision `2273529e3faaf306659186df6da4333bc2a763dc`. Photos are processed on this PC and are not sent anywhere.

## Tests
`planespotter.lrplugin\.venv\Scripts\python.exe -m pytest tests`, run from `d:\Coding\Planespotter`.
