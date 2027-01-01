# Planespotter: crop, fix dark corners, apply Auto color and sort by aircraft

Four commands: **Crop aircraft**, **Fix dark corners**, **Apply Auto color** and **Sort by aircraft type**, plus an **export by aircraft type** in the Export dialog. Find the commands under `File > Plug-in Extras` in any module (including Develop), or `Library > Plug-in Extras` in the Library module. Run any of them; only the export needs Sort first.

## Install (once)
1. In PowerShell, run: `powershell -ExecutionPolicy Bypass -File d:\Coding\Planespotter\setup.ps1`. It needs Python 3.12 and internet access to download packages, five models (about 340 MB) and the aircraft database (9 MB). If you installed an earlier version, run it again: cropping and sorting need files that it adds. Running it again also refreshes the aircraft database; the models are not downloaded twice.
2. In Lightroom Classic, open `File > Plug-in Manager`, click `Add`, and choose `d:\Coding\Planespotter\planespotter.lrplugin`.
3. Check that the plugin shows as enabled. Keep the folder where it is; if you move it, run setup and add it again.

After an update, click `Reload Plug-in` in the Plug-in Manager (or restart Lightroom), so that the new menu names and fields appear.

## Crop photos
1. Select one or more photos, in the Library grid or the filmstrip. Start with a few.
2. Choose `File > Plug-in Extras > Crop aircraft`.
3. Set the space around the aircraft, the ratio and what to do with several aircraft, choose whether to straighten tilted photos, then click `Crop`. All choices are remembered.
4. Wait for the progress bar, then read the summary.
5. Open this run's review collection, named at the end of the summary, and check those photos.

**Before using it on many photos:** the crop conversion has not yet been proven inside Lightroom. Try about 10 virtual copies first: landscape, portrait-orientation, mirrored, already cropped, straightened, too tight and no aircraft. Check the framing, the review collection, the crop note and Undo.

| Option | What it does | At first |
|---|---|---|
| Left, Right | Space beside the aircraft as you see the photo, 0 to 100% of the aircraft's length | 30%, or the value you used last |
| Up, Down | Least space above and below, 0 to 100% of the aircraft's height, fin and gear included | 10% |
| Ratio | 16:9, 3:2, 4:3, 5:4, 1:1, 2:1, 21:9, 4:5, 2:3, 9:16, or Custom with your own width and height, such as 7 : 5 (from 1:5 to 5:1) | 16:9 |
| Photos with several aircraft | Crop the main aircraft and flag for review; crop it and don't flag; or don't crop (goes to review) | Crop and flag |

Another aircraft counts only if it is at least half as long as the main (largest) one.

**What you get:** a crop of the chosen ratio with the space you chose around the aircraft. Head-on shots may have more side space so that the full height fits; if the ratio makes the crop wider than asked, the extra is shared equally between left and right. Different Left and Right values move the aircraft sideways. If the photo has too little room, the crop is tightened, keeps the Left to Right proportion where possible, and goes to review. An existing straighten angle is kept.

**Up and down,** the middle of the fuselage (halfway along its length and depth) is put on the centre line of the crop. The fin, wings and landing gear are not counted, but are never cut off; to fit them the crop can be wider than usual. Because the fuselage stays on the centre line, Up and Down are the least space: the crop grows until both fit, so one side often has more than you set. If the aircraft is near the top or bottom of the photo, the crop is made tighter so that the fuselage is still centred. If no crop that holds the whole aircraft can centre it, it is cropped off centre. Both cases go to review. The fuselage height is estimated from an outline of the aircraft, so it can be a few percent of the picture height off, most often a little low.

**Straightening** uses Lightroom's own `Transform > Level`, so a photo that is not tilted should stay as it is. The crop avoids the empty white corners that turning leaves. Good to know:
- Lightroom needs something level to go by, such as a horizon or buildings. Photos with only sky usually stay as they are.
- A runway or fence seen at an angle can mislead it. Photos turned more than 3 degrees go to review; look over the others too.
- To undo it on one photo, set `Transform > Upright` to `Off`, then crop again with straightening unticked.
- Photos that you straightened yourself with the crop angle are not touched.
- If you also use Fix dark corners, run that first.

| Left and Right, both | Aircraft fills about |
|---|---|
| 10% | 83% of the width |
| 20% | 71% |
| 30% (default) | 62% |
| 50% | 50% |
| 100% | 33% |

With different values it is 100 / (100 + Left + Right) of the width, for example 62% for 50% and 10%. A crop made taller than asked shows the aircraft smaller.

To change a photo you already cropped, run the command again with other values. If the aircraft was cut off by a manual crop, use Reset Crop first.

## Crop note
Each run writes a read-only "Crop note" field on every photo it looks at. To see it, open the Metadata panel in the Library module. The menu left of the word "Metadata" in the panel's header says `Default`: switch it to `All Plug-in Metadata`. Examples: `Not cropped: aircraft cannot fit whole in 3:2`, `Cropped, check: low confidence`. It is replaced on each run, and emptied when there is nothing to check.

## Review collections (cropping)
Each run that has something to review makes its own collection, named by date and time:
```
Planespotter - Crop review
  2026-12-30 14.05.10
  2026-12-30 16.40.32
```
Runs are never merged, and Crop never empties these collections. Delete any of them when you are done. The "Planespotter - Needs review" collection of earlier versions stays as it is; no command adds to it now.

## Why a cropped photo needs review
| Reason | What to do |
|---|---|
| Less than the space you chose on the left or on the right (for example "less than 30% space on the left") | Accept it, or adjust the crop by hand |
| Less than the space you chose above or below (for example "less than 10% space above") | The crop was tightened to centre the fuselage. Accept it, or adjust by hand |
| Fuselage not centered vertically | There was no room to centre it. Adjust by hand if it matters |
| Fuselage not found | The middle of the whole aircraft, fin and gear included, was centred instead. Check it |
| Crop under 1920 px on its long side | Check that it is sharp enough for your use |
| Low confidence | Check that it framed an aircraft, not a bird |
| Turned more than 3 degrees | Check that the horizon is really level |
| Several aircraft | Check that the right one was framed. With "Don't crop", the photo was not changed; crop it by hand |
| No aircraft found, cut off, or cannot fit whole in the ratio | Photo was not changed; crop it by hand or choose another ratio |
| Orientation unknown, or size does not match its crop settings | Photo was not changed; Lightroom gave unusable information |
| Could not be analysed, or export failed | Photo was not changed; see the log |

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

A tiny aircraft also gives a tiny crop, flagged "under 1920 px on its long side".

## Undo (cropping)
Press `Ctrl+Z` right after a run (once per batch of 20), or select the photos and use Reset Crop later. Reset Crop returns to the full photo, not to an earlier custom crop. Straightening and making the review collection are separate Undo steps.

## Fix dark corners

**Not yet proven inside Lightroom.** It has only been tested on synthetic images and a stand-in for Lightroom; for "Everything else", the engine was tried on 44 exported photos without aircraft (fireworks at night, clouds, sunsets, helicopters). Try it on about 10 virtual copies first: clear blue sky, overcast, sunset, broken cloud, aircraft filling the frame, portrait orientation, already cropped, lens profile off, and post-crop vignette in use. Try "Everything else" on a landscape and a street or indoor shot. Compare before and after: corners should look even, not brighter than the middle.

### First use: setting up (once)
The first run asks to set up the corner fix. It adds a grey test image (`planespotter-gray.tif`) to your catalog and takes 28 small exports of it to measure what the Lens Vignetting sliders do. Then it carries on with your selected photos. You can remove the grey image from the catalog afterwards. If you choose Cancel, nothing changes.

To measure again (for example after a Lightroom update), delete `planespotter.lrplugin\engine\vignette_response.json` and run the command.

### Use
1. Select one or more photos, in the Library grid or the filmstrip. **Run it before cropping:** more of the darkening is then visible. In tests on 80 real aircraft photos, mostly cropped, the cropped ones gave less reliable amounts.
2. Choose `File > Plug-in Extras > Fix dark corners`.
3. Choose what the photos show (see below), then click `Fix`. The choice applies to all selected photos and is remembered.
4. Wait for the progress bar, then read the summary.
5. Open this run's review collection, named at the end of the summary, and check those photos. The "Corner note" on each says why.

| Option | Aircraft | A photo without clear sky |
|---|---|---|
| Concentrate on object (aircraft), chosen at first | Found and left out of the measurement. Needs the aircraft detector | Gets the lens profile only, and goes to review |
| Everything else (landscape and so on) | Not looked for; the detector is not needed | The Amount is estimated from the whole photo, and it goes to review |

**What it does:** turns on `Enable Profile Corrections` and `Remove Chromatic Aberration` where they are off, then sets `Lens Corrections > Manual > Vignetting` Amount and Midpoint so that the clear sky is even. It exports each photo up to 3 times to check the result. Everything stays editable. Cancelling puts unfinished photos back to their original lens settings; finished photos keep their result.

A photo whose corners are already even keeps its sliders (the lens profile and Remove Chromatic Aberration are still turned on).

**Chromatic aberration** is the thin red/cyan or green/magenta edge that a lens adds towards the sides of a photo. Lightroom removes it with one switch, without an amount to set, and the summary says for how many photos it was turned on. It stays on when the corners are not corrected. Purple or green fringes that remain around bright edges need `Lens Corrections > Manual > Defringe`, which the plugin does not touch.

**Corners are not made brighter than the sky around them.** The ring just inside can then stay slightly darker (under 0.1 EV in the real photos). This goes by the typical corner, so one corner can still end a little brighter than the others. It applies where the sky reaches the corners, not to an estimate.

Photos already corrected by an earlier version are not redone on their own. Running the command again lowers the Amount only if the corners then measure at least 0.07 EV too bright. Otherwise set `Lens Corrections > Manual > Vignetting` Amount to 0 first, then run it.

**The estimate** ("Everything else" only). Where there is no clear or otherwise smooth area to measure, the plugin compares the outer parts of each quarter of the photo with parts nearer the middle. Only if all four corners are darker does it set the Amount (at Midpoint 50), by as much as the least dark corner needs, and at most 40. It is **a guess**: on synthetic busy photos that were already even, about 25 to 35% were still brightened (Amount 40 at most), and real dark corners are often only partly corrected, which is why these photos are flagged. Look at each one. A sunset or a bright subject in the middle is the typical case where the estimate is wrong. The engine was tried on 44 exported photos without aircraft, but not inside Lightroom.

**Large corrections** ("Everything else" only). A sky that measures more than 1 EV darker at the corners is corrected, but flagged "sky may be naturally uneven": with the lens profile on, that much is not the lens. It is often the sky of a sunset.

The estimate is only made from a Vignetting Amount of 0, so running the command again does not brighten a photo twice.

### Corner note and review collection
Each run writes a read-only "Corner note" field on every photo it finishes, for example `Corrected, check: corners uneven` or `Not corrected: not enough clear sky`. It is replaced on each run, and emptied when there is nothing to check. To see it, switch the Metadata panel to `All Plug-in Metadata`.

Each run that has something to review makes its own collection, named by date and time, inside "Planespotter - Corner review". Runs are never merged, and these collections are never emptied.

### Why a photo needs review
| Reason | What it means and what to do |
|---|---|
| Vignette effect already in use | The photo has a post-crop vignette or a negative Vignetting Amount, taken to be a deliberate look. Only Remove Chromatic Aberration was turned on, and not even that if Lens Corrections are switched off for the photo. |
| Not enough clear sky | Only the lens profile and Remove Chromatic Aberration were turned on, and the Vignetting sliders were left as they were. Set them by hand if needed. With "Everything else" this only happens when the Amount was already set (also by an earlier estimate), or almost all of the photo is clipped. |
| Estimated, no clear sky | The Amount is a guess from the whole photo. Check the corners; set the Amount back to 0 if they now look too bright, or raise it if they are still dark. |
| Corners uneven | One corner differs from the others (cloud, sun, hood). Check the result. |
| Sky may be naturally uneven | The photo was corrected, but a sky with a glow in the middle or darker sides looks the same as gentle lens darkening. With "Everything else", also when the corners measured more than 1 EV dark, which is more than a lens does. If it now looks too bright at the edges, set the Amount back. |
| High amount for a cropped photo | The photo is cropped, and the new setting would brighten the corners of the uncropped frame by more than 1 EV. With only part of the darkening inside the crop, such an amount is less reliable. Check it; to redo it, set the Amount to 0, use Reset Crop, run the command, then crop again. |
| Corners still dark | The sliders could not fully even them out. Check, or finish by hand. |
| Corners too bright | The best setting found over-corrects a little. Lower the Amount if it shows. |
| Correction did not help | The lens settings were put back, except Remove Chromatic Aberration. |
| Slider effect on cropped photos unknown | Setting up found that the sliders behaved unexpectedly on a cropped image. The corners of cropped photos are left unchanged. |
| Lens profile could not be turned on | No matching lens profile. The sliders were still set. |
| Chromatic aberration removal could not be turned on | Lightroom did not take the setting. Tick `Lens Corrections > Profile > Remove Chromatic Aberration` yourself. |
| Orientation unknown, or size does not match its crop settings | The corners were not changed; Lightroom gave unusable information. |
| Could not be analysed, or export failed | The lens settings were put back, except Remove Chromatic Aberration; see the log. |
| Lens settings could not be put back | The run stopped and could not restore this photo. Use Undo. |

### Limits
- It measures clear, smooth sky in at least two corners of the photo. With "Concentrate on object", busy ground shots mostly get the lens profile only, and so can very noisy or heavily textured skies.
- With "Everything else", such photos are estimated. A photo that the estimate leaves alone is **not flagged**, even if its corners are dark.
- **It can mistake the sky for the lens.** A sky that is naturally brighter in the middle (sun or haze glow behind the aircraft) or darker to both the left and right (polariser, deep blue wide-angle shots) looks like dark corners and gets brightened. **Portrait photos are affected most.** In tests such photos were flagged "sky may be naturally uneven", but real skies vary, so look out for them.
- A large smooth area that is not sky (tarmac, a wall) may be measured as if it were.
- When an aircraft reaches across the photo, the sky on both sides of it is used ("Concentrate on object" only). A smooth area of similar brightness beside the aircraft, such as water or tarmac, can be taken along.
- Cropped photos give less reliable amounts, so run it before cropping.
- Black corners from a hood or filter cannot be recovered; crop them off.
- It is slower than cropping, because each photo is exported 2 to 3 times.

### Undo
One run makes several Undo steps (turning on the profile and Remove Chromatic Aberration, one per measurement, the notes and the review collection), so `Ctrl+Z` must be pressed repeatedly. It is often easier to select the photos and set `Lens Corrections > Manual > Vignetting` Amount back to 0, and untick `Enable Profile Corrections` and `Remove Chromatic Aberration` if they were off before.

## Apply Auto color
**The finished command has not yet been confirmed inside Lightroom.** The Auto and Denoise calls it relies on were tried in Lightroom 15.5.1. Try it on a few virtual copies first.

The Texture, Clarity and Dehaze step needs Python, and with "Concentrate on object" also the aircraft detector, so run `setup.ps1` (step 1 of the installation). If what it needs is missing while any of the three is ticked, the command says so before changing anything. With all three unticked, Auto and Denoise work without them.

### Use
1. Select one or more photos, in the Library grid or the filmstrip.
2. Choose `File > Plug-in Extras > Apply Auto color`.
3. Tick what should be set automatically (see the table below). Everything is on at first. Change the Denoise amounts and the slider limits if you like. Above the three sliders, choose what the photos show (see "Texture, Clarity and Dehaze"), then click `Apply`. Your choices are remembered; `Reset to defaults` ticks everything again, brings back the first amounts and chooses "Concentrate on object".
4. Leave Lightroom alone until the summary appears. Do not select other photos, switch modules or edit anything.

| Tick box | Sets |
|---|---|
| Auto tone | The sliders ticked below it: Exposure, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, Saturation |
| Auto white balance | Temp and Tint together |
| AI Denoise | Denoise, with the amounts per ISO range |
| Auto Texture, Auto Clarity, Auto Dehaze | That slider, up to the amount next to it |

**Leaving out tone sliders:** Lightroom's Auto always sets all eight, so the plugin runs it and then puts the unticked ones back to what they were. Auto picks values that belong together. Leaving some out can make a photo too bright, too dark or too flat, for example Exposure without Highlights.

**What it does:** switches to Develop, opens the photos one at a time, and presses Auto for tone, then for white balance. Then it turns on AI Denoise where wanted, and goes back to the module and selection you started with. Last comes Texture, Clarity and Dehaze (see below); if only those are ticked, Develop is not opened. `Cancel` takes effect between photos, and between batches of 20 in the last step; a Denoise that has started is finished first. Run the command again to do the rest.

**Order:** run Fix dark corners first, then Crop, then Apply Auto color, so that Auto and Denoise see the final picture.

### Texture, Clarity and Dehaze
**This step has never been run inside Lightroom, and its thresholds are estimates tuned on synthetic images only.** For "Everything else", the engine was tried on 44 exported photos without aircraft (fireworks at night, clouds, sunsets, helicopters). Treat the amounts as a starting point.

It runs last, so that it judges the photo as Auto and Denoise left it. It exports each photo once as a temporary JPEG, 20 at a time, measures it, and sets the three sliders. Which part it measures is your choice in the dialog, for all selected photos:

| Option | What is measured | If there is nothing to measure |
|---|---|---|
| Concentrate on object (aircraft), chosen at first | The main aircraft, and the grain beside it | No sure aircraft: the sliders are not set, and the photo goes to review |
| Everything else (landscape and so on) | The detailed parts of the whole photo | Hardly any crisp detail (plain sky, fog, only clouds or a sunset): "no change needed", not flagged |

It measures the aircraft or the detail, not plain sky, because a plain grey sky looks like haze. "Subject" below means the aircraft, or with "Everything else" the detailed parts.

| Slider | More when | Less when |
|---|---|---|
| Dehaze | The darkest parts of the subject (windows, tyres, shadows) look grey instead of black | They are already dark; then it is 0 |
| Clarity | The subject has little contrast | Contrast is already high, the photo is noisy, or Dehaze is strong (the two add up) |
| Texture | The photo is clean and the subject is large | The photo is noisy or the subject is small |

With "Everything else", a photo of only clouds or a sunset gets no Texture, Clarity or Dehaze: soft clouds have nothing dark in them and would look like haze. A very hazy or soft photo with no crisp detail gets none either. A scene with nothing dark in it (snow, sand, a white wall) can look hazy, and one with fine detail all over and no smooth patch can be taken for a noisy one: it gets less Texture, or no change at all.

**Limits:** the highest amounts are Texture 30, Clarity 25 and Dehaze 35 at first. Change them in the dialog (0 to 100, 0 = never set that slider). Untick a slider to leave it alone; untick all three to skip the step.

The sliders act on the whole photo, not only the part that was measured, so a strong Dehaze also deepens the sky. Look for halos around wings and tails, a sky that is too dark, and noise that has become visible. What was measured for each photo is written to `planespotter.log` in your temp folder.

### Denoise strength
Only raw and DNG photos are denoised, and it needs Lightroom Classic 15.3 or later. The amount depends on the *effective ISO*: how noisy the photo will look, not just the camera setting. Start with the camera's ISO, then:
- double it for each +1 of Exposure (brightening makes noise stronger; darkening reduces it),
- raise it further if Shadows is above 0 (+100 Shadows counts like +1 Exposure),
- multiply it by how much you cropped: keeping half the area doubles it, up to 4 times at most.

| Effective ISO | Amount at first |
|---|---|
| Under 800 | 0 (off) |
| 800 to 1,599 | 0 (off) |
| 1,600 to 3,199 | 35 |
| 3,200 to 6,399 | 45 |
| 6,400 to 12,799 | 55 |
| 12,800 and up | 65 |

Example: ISO 400, Exposure +0.5, cropped to a third of the area gives about 1,700, so the amount is 35.

These amounts are starting values, not Adobe's. Change them in the dialog (0 = off); `Reset to defaults` brings them back. The ISO ranges are fixed. Exposure and Shadows are read after Auto tone, so Auto can change the amount.

### What is skipped
| Skipped | When |
|---|---|
| All of Auto (tone and white balance) | With Auto tone ticked: one of the tone sliders you ticked is not 0. Unticked ones do not count; they just keep their value. Changes made by raw defaults or import presets count too, and so does an earlier run. |
| All of Auto | The process version is older than 6.7, because Auto would convert the photo. |
| White balance | It is not "As Shot", so you (or a preset) chose it. |
| Denoise | The photo is not raw or DNG, has no ISO, already has Denoise or another Enhance step, Lightroom says Denoise is unavailable, or the amount is 0. |
| Texture, Clarity, Dehaze | A slider that is not at 0 keeps your value; each of the three is judged on its own. |
| All three sliders | The process version is older than 6.7, or the photo could not be exported or analysed. With "Concentrate on object" also: no aircraft is found, or only with low confidence. With "Everything else" also: there is hardly any detail. |
| Everything | Videos and missing originals. |

### Color note and review collection
Only problems are flagged. A photo with one gets a read-only "Color note", for example `Check: Auto had no effect; no sure aircraft found`, and goes into this run's collection, named by date and time, inside "Planespotter - Color review". To see the note, switch the Metadata panel to `All Plug-in Metadata`.

| Reason | What it means and what to do |
|---|---|
| Auto had no effect | The sliders or white balance did not change. Check the photo |
| Old process version | Auto, or Texture, Clarity and Dehaze, were left out. Update the process version if you want them |
| Denoise not possible | The photo is not raw but its ISO calls for Denoise, a raw photo has no ISO, or Lightroom says Denoise is unavailable |
| No sure aircraft found | Texture, Clarity and Dehaze were not set. Only with "Concentrate on object"; for a photo without an aircraft, run it again with "Everything else" |
| Export failed, or could not be analysed | Texture, Clarity and Dehaze were not set; see the log |
| The run stopped here, may be partly done | Check the photo, then run the command again |
| Texture, Clarity and Dehaze not finished | That step failed. Run the command again |

Values of yours that were kept, Denoise that is already on or not needed, and "no change needed" are not flagged. A later run replaces the note, and empties it when there is nothing to check. A canceled run keeps the old note of a photo it did not finish.

A photo that Auto skips can still be denoised and get Texture, Clarity and Dehaze. "No change needed" means that all amounts came out 0, also because there was too little detail to measure. "Auto had no effect" in the summary means that the sliders or white balance did not change; check those photos.

### Speed
Auto and Denoise do photos one at a time. Denoise takes longest: about 10 seconds per photo in a test on this PC with a 24-megapixel raw. The last step adds one export per photo.

### Undo
Auto and Denoise give each photo several Undo steps (one more if you left out tone sliders); Texture, Clarity and Dehaze add one Undo step per batch of 20, and the notes with the review collection are one more. Press `Ctrl+Z` repeatedly, or use the History panel in Develop on each photo. To be able to compare or discard easily, make virtual copies first.

## Sort by aircraft type
**Not yet confirmed inside Lightroom.** The reading and matching pass automated tests, and their thresholds were tuned on only about 15 real photos, shrunk to several sizes. Try about 10 virtual copies first: check the collections and keywords, a second run, a correction, Cancel and Undo.

### Use
1. Select one or more photos, in the Library grid or the filmstrip. Cropping and colour work first helps: the lettering is read from the photo as cropped. An aircraft outside the crop is not seen.
2. Choose `File > Plug-in Extras > Sort by aircraft type`.
3. Choose the options (all on at first, and remembered), then click `Sort`.
4. Read the summary, then check this run's review collection (named at the end of the summary) and "Registration from similar photos".

| Option | What it does |
|---|---|
| Save registration and type as keywords (needed for export) | Adds each registration under the keyword "Aircraft registration" and each type under "Aircraft type" |
| Search online if not in the local database | Asks adsbdb.com about a registration that the database on your PC does not have, or has with several types. Only the registration is sent, never the photo |
| Use the registration of a similar photo, with "Similarity at least" and "Taken up to" seconds before and after | See below |

**What you get:**
```
Collections
Planespotter - Aircraft types
  A359 - Airbus A350-900
    VN-A888
  B77W - Boeing 777-300ER
    B-16740
  No aircraft
  Registration review
    2026-12-30 15.10.07
  Registration from similar photos
```

| Photo | In Lightroom |
|---|---|
| One or more registrations read | Filed under every one, with a keyword for each registration and type |
| Another aircraft read, but not the largest one | Filed, and also in this run's review collection ("largest aircraft not read") |
| Aircraft seen, but no registration read for certain | This run's review collection |
| No aircraft (people, terminal, scenery) | "No aircraft" |
| Could not be analysed | This run's review collection |

Each run that has something to review makes its own collection inside "Registration review", named by date and time. When a later run finds everything on a photo, the photo leaves these collections and "No aircraft". "Registration needs review" from earlier versions stays; Sort no longer adds to it, but takes photos out of it in the same way. They are separate from the other commands' review collections, so that sorting never removes a flag set by another command. A type's collection set is found again by its code, so you may rename the part after the code.

**How it reads:** it finds every aircraft and its outline, the largest (main) one first, and reads only the lettering on them. Further aircraft under about 400 px long are skipped, and unread ones in the background are not flagged. A registration counts if it is in the database or found online. A single misread character that looks alike (0/O, 1/I, 8/B, 5/S, 2/Z, 6/G) is corrected if only one registration fits. All-letter registrations need their dash to be visible. A registration with a dash is also found when the other words on its line are misread. Lettering that leans, seen at an angle, is read again with the lean undone, and a line with a dash that is still weak is read many more times. A weak reading counts if the end of the registration, for example "888" on the nose gear door, is read clearly too, and no other registration was read. Several registrations on one aircraft count only if every one is sure.

### Correction
A photo with a keyword under "Aircraft registration" is not read again; your keywords are trusted, also when there are several. So to correct a photo:
1. Remove its wrong registration keyword, if it has one.
2. Add the right registration as a keyword **inside** "Aircraft registration" (create it there; if that parent does not exist yet, create it at the top level).
3. Run the command again. The photo moves to the right collections.

For a photo filed with "largest aircraft not read", add the keyword of the largest aircraft and run again. It leaves the review collections. To find the other aircraft on a photo that already has a keyword, remove the keyword and run Sort.

A photo that was partly read and whose keywords you have not changed keeps its place in review on later runs.

### Registration from a similar photo
In a burst, some frames show the registration and others, because of the angle, do not. Such a photo can take the registration of a **similar photo taken at nearly the same time**. Only the largest aircraft of each photo is compared, and only its registration is passed on.

| Option | Range | At first |
|---|---|---|
| Use the registration of a similar photo | on or off | on |
| Similarity at least | 50 to 99% | 90% (provisional: measured on one session only) |
| Taken up to ... seconds before | 0 to 300 seconds | 20 seconds |
| Taken up to ... seconds after | 0 to 300 seconds | 20 seconds |

The options are remembered. A single time that you set in an earlier version is not carried over.

Both times count from the photo with the registration. For example, VN-A888 is read on a photo taken at 14:05:20; with 10 seconds before and 30 seconds after, similar photos from 14:05:10 to 14:05:50 can take it. 0 switches that direction off, though photos with exactly the same capture time still count.

A photo takes a registration only if all of these hold:
- Its largest aircraft has no registration, and the reason is "no registration found" or "registration unclear". This includes a photo with another aircraft read. If another registration was clearly read on the largest aircraft, or several were, it stays in review.
- A selected photo whose largest aircraft has a registration (read, or given by your keyword) has the other one within its times before and after, **by the same camera**. If a photo has several registration keywords and it is not known which is the largest aircraft's, or it was partly read, it passes nothing on.
- The two aircraft are similar enough, directly or through the frames between them. The times always count from the photo with the registration.
- Photos at most 5 seconds apart need 10 points less than "Similarity at least": with the 90% default, they need 80%. This applies to each step through the frames between.
- Only one registration fits. If two do, the reason becomes "similar to several registrations". A photo with another aircraft already read stays filed, and in review.

Photos without a capture time, or without a camera model and serial number, are left out. The times of 20 seconds are meant to be shorter than the gap between two landings.

**To check them:** they are filed and keyworded like the others (a photo with another aircraft read keeps that registration too), and are also listed in "Registration from similar photos". The summary gives their number. In that list:
- **Confirm** a photo by removing it from the list (select it there and press `Delete`). Until then it never passes its registration on, so that one mistake cannot spread.
- **Correct** a photo by changing its registration keywords (see Correction above) and running again. It moves to the right collection and leaves the list.
- A photo also leaves the list if a later run reads it afresh (without a keyword).

**A whole burst from one keyword:** if no frame was readable, give one frame the registration keyword, select the burst and run again. The similar frames follow.

**Limit:** the similarity depends more on the shape and angle of the aircraft than on its livery. In a test, two 777s of different airlines at the same angle reached 89%. If two aircraft are photographed at a similar angle within the set times, for example while they taxi past, one can get the other's registration, above all with the same airline and type. Shorten the times or raise the similarity, and check the list.

The lower value for photos at most 5 seconds apart comes from one session of about 90 photos, where frames of the same aircraft up to 5 seconds apart were often 80-90% similar. No two different aircraft were within 5 seconds of each other in that session, so that case is not tested. Shorter times do not switch the lower value off for frames that close together; raising the similarity raises it too.

**Retired or very new aircraft** can be missing from both sources, even when the registration was read correctly. Then add two keywords: the registration inside "Aircraft registration" and the ICAO type code, for example `A388`, inside "Aircraft type". If it was read surely and has a common form, Sort has already added the registration keyword (with keywords ticked), and only the type keyword is still needed. Check the registration first; until the type is known the photo stays in review. The type keyword is only used if the lookup finds no single type, and, with several registrations, only if it is clear which one it belongs to: exactly one has no type and exactly one type keyword is left over. If you change a registration, remove the old type keyword too.

### Sort note
Each run writes a read-only "Sort note" field on every photo it looks at, also with keywords unticked. To see it, open the Metadata panel in the Library module. The menu left of the word "Metadata" in the panel's header says `Default`: switch it to `All Plug-in Metadata`.

| Sort note | When |
|---|---|
| `Not sorted: no registration found` (or another reason below) | No registration for certain; the photo is in this run's review collection |
| `Not sorted: registration not in the database (VN-A295)` | The registration was read, but its type is not known. It is also added as a keyword, if keywords are ticked |
| `Not sorted: no aircraft found` | The photo is in "No aircraft" |
| `Sorted, check: largest aircraft not read (no registration found)` | Filed under what was read; the reason says why the largest aircraft was not |
| `Sorted, check: type of the keyword's registration not found` (or another reason below) | Filed, with something else left to check |
| empty | Nothing to check, also for a registration from a similar photo |

The note is replaced on each run, so it empties once a run reads the registration or takes it from your keyword. One exception: a partly read photo whose keywords you have not changed keeps its note, as it keeps its place in review.

### Why a photo needs review
The summary counts these. A photo with "largest aircraft not read" is filed under what was read and is also in review.

| Reason | What it means and what to do |
|---|---|
| no registration found | Nothing readable matched. Add the keyword yourself |
| registration unclear | The text was read several times in slightly different ways and the readings disagreed or were weak, or look-alike registrations exist (0/O, 1/I, 8/B and so on). Check and add the keyword |
| several registrations | More than one registration was read on one aircraft, and not every one was sure |
| largest aircraft not read | Another aircraft was read. Add the keyword of the largest one |
| several types for the registration | The database lists several types and the online search did not settle it |
| registration not in the database | Text that looks like a registration was read, but was not found (online search off, unavailable, or unknown there). Often a retired or very new aircraft. If the Sort note names the registration, it has its keyword: check it and add only the type keyword. Else add both keywords, see above |
| type of the keyword's registration not found | Your keyword was not found. Check the spelling, tick the online search, or add a type keyword |
| similar to several registrations | Similar photos taken close in time have different registrations. Check and add the keyword |
| export failed | Lightroom could not export a copy to read |
| could not be analysed | See the log |

What was read on each photo, with scores, is written to `planespotter.log` in your temp folder.

### Limits
- The registration must be legible. Head-on, distant or blurred shots go to review, and so does lettering that runs steeply up the photo.
- Further aircraft under about 400 px long are not read.
- A photo that already has a registration keyword is not read again, so other aircraft on it are not found.
- A part of a registration, such as "16740" on a gear door, is never enough on its own, and nor is a registration of digits only or under 4 characters. Add such a keyword yourself.
- The sources can be missing new aircraft or be out of date. Liveries are not labelled.
- The detector only knows aeroplanes, so helicopters and very small aircraft can end up in "No aircraft".

### Undo
`Ctrl+Z` once per batch of 20 takes the photos out of the collections and removes the keywords again. Creating the collections and the keywords are separate Undo steps. Filing photos from similar photos is one more step, and so are the notes of photos similar to several registrations. You can also delete the "Planespotter - Aircraft types" set; the photos stay in the catalog.

## Export by aircraft type
**Not yet confirmed inside Lightroom.**

**Run Sort by aircraft type first, with "Save registration and type as keywords" ticked.** The export reads nothing from the pictures; it follows the keywords. Photos that were in review or without an aircraft before this update have nothing stored on them, so run Sort on them once more.

1. Select the photos and choose `File > Export`.
2. At the top, set `Export To` to `Planespotter - by aircraft type`.
3. In the Planespotter section click `Choose...` and pick the output folder. Tick the online search if you want it. Set format, size, sharpening, metadata and watermark as usual; presets work.
4. Click `Export`.

```
<your folder>\
  A359\VN-A888\
  B77W\B-16740\
  Unknown registration\
  No aircraft\
```

| Photo | Result |
|---|---|
| One registration keyword | `type\registration` |
| Several registration keywords | A copy in each `type\registration` folder |
| No keyword, Sort found no aircraft | `No aircraft` |
| No keyword, Sort put it in review | `Unknown registration` |
| Keyword whose type cannot be found | `Unknown registration` if no other registration of the photo has a type; the message gives the number |
| Anything else (not sorted, or sorted without saving keywords) | **Nothing is exported**; the message gives the number and says to run Sort with keywords on |

This still works after you delete a review collection, because Sort stores its result on the photo. A type that your keywords do not settle is looked up in the database (or online); that is the only time the export needs the plugin's Python setup.

Files are never overwritten: a name in use gets "-2", "-3". Videos are not offered. The catalog is not changed.

## If it fails
If Apply Auto color stops during Auto or Denoise, the message names the photo. The photos after it were not changed; that one may be partly done. If it stops during Texture, Clarity and Dehaze, Auto and Denoise are finished and kept; run `setup.ps1` again if it repeats, and check the log. If it says the command is already running after Lightroom crashed, wait 10 minutes.

For the other commands and the export, run `setup.ps1` again, then check the log path shown in the error message (`planespotter.log` in your temp folder).

## Credits
Detector: RF-DETR Small by Roboflow (Apache-2.0), COCO weights, ONNX conversion from https://huggingface.co/open-noodle/rfdetr-small at revision `2273529e3faaf306659186df6da4333bc2a763dc`. Outline model, used for cropping: RF-DETR Seg Small by Roboflow (Apache-2.0), COCO weights, ONNX conversion from https://huggingface.co/Younicorn/rf-detr-seg-small-ONNX at revision `6d296b3922367529922291eb5497791f6e1ee40a`. Text detector and reader, used for sorting: PP-OCRv5 mobile by PaddlePaddle (Apache-2.0), from https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx at revision `e6f4fa85f00e168c862bc462aebca69eef9b3d3d` and https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx at revision `3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b`. Aircraft database: tar1090-db (https://github.com/wiedehopf/tar1090-db, branch `csv`), based on data from Mictronics; it states no licence, so setup downloads it and it is not redistributed. Similarity: DINOv2 Small by Meta (Apache-2.0), ONNX conversion from https://huggingface.co/onnx-community/dinov2-small at revision `8b1f705a3a7f6f062f6bdd21986c1583d3ef105d`; the conversion states no licence of its own. Online search: https://www.adsbdb.com.

Photos are processed on this PC and are not sent anywhere. With the online search ticked, the registration text is sent to adsbdb.com.

## Tests
`planespotter.lrplugin\.venv\Scripts\python.exe -m pytest tests`, run from `d:\Coding\Planespotter`.
