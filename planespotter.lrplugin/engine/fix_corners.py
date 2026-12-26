"""Choose Lens Vignetting settings, one measurement pass per run.

usage: fix_corners.py JOB.tsv RESULT.tsv [--cpu] [--table TABLE.json]

JOB columns:    the crop job columns (see main.py), then the current
                VignetteAmount and VignetteMidpoint
RESULT columns: id, action, VignetteAmount, VignetteMidpoint, review reasons
Actions: apply (set these and measure again), done (these are final),
         restore (put back the original lens settings; final).
What was measured so far is kept in state.json next to the job file.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

import vignette
from detect import Detector
from geometry import Crop

MAX_PASSES = 3
EVEN = 0.07              # EV; less than this at the corners is left alone
SURE = 0.25              # x the darkness; what must remain if the sky may curve too
TONE_LIMITS = (0.5, 2.5)
MIN_PREDICTED = 0.1      # EV; smaller changes say nothing about the tone factor
FULL = (0, 0, 1, 1, 0)


def quality_reasons(entry):
    reasons = []
    if entry["darkness"] >= EVEN:
        reasons.append("corners still dark")
    elif entry["darkness"] <= -EVEN:
        reasons.append("corners too bright")
    if entry["uneven"]:
        reasons.append("corners uneven")
    return reasons


def finish(history, memory):
    """End on the best setting that was actually measured."""
    best = min(history, key=lambda e: abs(e["darkness"]))  # ties keep the earlier one
    if best is history[0] and len(history) > 1:
        return "restore", best, ["correction did not help"]
    return "done", best, quality_reasons(best) + sky_reasons(history, memory)


def sky_reasons(history, memory):
    """For a corrected photo whose darkening could just as well be the sky's own."""
    if len(history) > 1 and memory.get("doubtful"):
        return ["sky may be naturally uneven"]
    return []


def process(detector, table, fields, memory):
    """(action, amount, midpoint, reasons) for one job row without its id."""
    path, orientation = fields[0], fields[1]
    dimensions = (float(fields[2]), float(fields[3]))
    values = [float(v) for v in fields[4:9]]
    amount, midpoint = (int(round(float(v))) for v in fields[9:11])
    history = memory.setdefault("history", [])

    def answer(action, reasons, entry=None):
        if entry is None:
            return action, amount, midpoint, reasons
        return action, entry["amount"], entry["midpoint"], reasons

    if not table.crop_ok and any(abs(a - b) > 1e-6 for a, b in zip(values, FULL)):
        return answer("restore", ["slider effect on cropped photos unknown"])
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    if "boxes" not in memory:
        memory["boxes"] = [box for _, box in detector.detect(image)]
    mask = None
    if "sky" in memory:
        shape = memory["shape"]
        bits = np.unpackbits(np.frombuffer(bytes.fromhex(memory["sky"]), np.uint8))
        mask = bits[:shape[0] * shape[1]].reshape(shape).astype(bool)

    try:
        sample = vignette.prepare(np.asarray(image), memory["boxes"], dimensions,
                                  orientation, Crop(*values), mask)
        # darkness is always measured at tone 1, so that passes are comparable
        measured = vignette.fit(sample, table, amount, midpoint)
        tone = memory.get("tone", 1.0)
        if history:
            last = history[-1]
            predicted = float(table.gain(sample.visible, amount, midpoint)[0]
                              - table.gain(sample.visible, last["amount"], last["midpoint"])[0])
            if abs(predicted) >= MIN_PREDICTED:
                observed = last["darkness"] - measured.darkness
                tone = min(max(observed / predicted, TONE_LIMITS[0]), TONE_LIMITS[1])
                memory["tone"] = tone
        # what to set next, allowing for how strongly this photo reacts
        target = (measured if tone == 1 else
                  vignette.fit(sample, table, amount, midpoint, tone))
    except vignette.Unusable as error:
        return answer("restore", [str(error)])
    except vignette.NoSky:
        if history:
            action, entry, reasons = finish(history, memory)
            if entry is not history[0]:
                return answer(action, reasons, entry)
        # profile only: the sliders go back to where they started
        return answer("done", ["not enough clear sky"], history[0] if history else None)

    if "sky" not in memory:
        memory["sky"] = np.packbits(sample.mask).tobytes().hex()
        memory["shape"] = list(sample.mask.shape)
    if not history and measured.darkness >= EVEN:
        strict = vignette.fit(sample, table, amount, midpoint, curved=True)
        memory["doubtful"] = strict.darkness < SURE * measured.darkness
    history.append({"amount": amount, "midpoint": midpoint,
                    "darkness": measured.darkness, "uneven": measured.uneven})
    print(f"  sliders {amount}/{midpoint}: {measured.darkness:+.3f} EV at radius "
          f"{sample.visible:.2f}, tone {tone:.2f}, "
          f"target {target.amount}/{target.midpoint}", flush=True)

    if abs(measured.darkness) < EVEN:
        flags = ["corners uneven"] if measured.uneven and len(history) > 1 else []
        return answer("done", flags + sky_reasons(history, memory))
    if len(history) < MAX_PASSES and (target.amount, target.midpoint) != (amount, midpoint):
        return "apply", target.amount, target.midpoint, []
    action, entry, reasons = finish(history, memory)
    return answer(action, reasons, entry)


def write_text(path, text):
    with open(f"{path}.part", "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    os.replace(f"{path}.part", path)


def main(argv):
    job_path, result_path = argv[0], argv[1]
    table_path = (argv[argv.index("--table") + 1] if "--table" in argv
                  else Path(__file__).with_name("vignette_response.json"))
    with open(table_path, encoding="utf-8") as source:
        table = vignette.Table(json.load(source))
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    state_path = Path(job_path).with_name("state.json")
    state = json.loads(state_path.read_text("utf-8")) if state_path.exists() else {}
    detector = Detector(gpu="--cpu" not in argv)
    print(f"Detector running on {detector.device}", flush=True)
    lines = []
    for row in rows:
        started = time.perf_counter()
        try:
            action, amount, midpoint, reasons = process(
                detector, table, row[1:], state.setdefault(row[0], {}))
        except Exception as error:  # one bad photo must not stop the batch
            print(f"photo {row[0]}: {error!r}", file=sys.stderr)
            action, amount, midpoint, reasons = "restore", 0, 50, ["could not be analysed"]
        lines.append("\t".join([row[0], action, str(amount), str(midpoint),
                                "; ".join(reasons)]))
        print(f"photo {row[0]}: {time.perf_counter() - started:.2f} s "
              f"{action} {amount}/{midpoint} {reasons}", flush=True)
    write_text(state_path, json.dumps(state))
    write_text(result_path, "".join(line + "\n" for line in lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
