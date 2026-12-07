"""Cued live tests for the crossing detector, and their scoring.

  python cued_test.py cross ../data/live_test3.log -n 15     # spoken "geç" cues at random 5-9 s intervals
  python cued_test.py quiet ../data/live_test5.log           # false-alarm test: movement that never crosses
  python cued_test.py score ../data/live_test3.log           # replay the log through the detector and score it

`cross` and `quiet` run live_detector.py with --save and speak Turkish prompts (macOS `say -v Yelda`). The
prompt times are written with the host clock, the same clock as the saved log, to <log>_cues.csv.
`score` replays the saved packets through CrossingDetector with its default settings (as the live run uses)
and matches each passage start to the first unmatched cue up to 4 s before it. The time from a cue to its
count includes the walker's reaction and walk to the link, not only the detector's delay.
"""
import argparse, csv, glob, os, random, signal, subprocess, sys, time

import numpy as np

from live_detector import CrossingDetector, parse_packet

HERE = os.path.dirname(os.path.abspath(__file__))
DELAY, CAL = 15, 10
QUIET_PROMPTS = [  # (seconds after the warm-up, prompt)
    (0, "Başla. Odada dolaş ama bağlantıdan geçme."),
    (20, "Bir yere otur."),
    (35, "Kalk ve dolaşmaya devam et."),
    (55, "Bağlantıya yarım metre kadar yaklaş, yanında dur, ama geçme."),
    (75, "Uzaklaş. Kollarını salla, eğil, kalk."),
    (95, "Odanın diğer ucunda dolaş."),
    (120, "Dur. Bitti. Teşekkürler."),
]


def cues_path(log):
    return os.path.splitext(log)[0] + "_cues.csv"


# ---------------------------------------------------------------- scoring

def detect_passages(log, every=4):
    """-> (passage start times, max RSSI dip of each passage, packets, duration s, median RSSI)."""
    det, starts, dips, rssi = CrossingDetector(), [], [], []
    n, prev, cur, t0, t = 0, False, 0.0, None, None
    with open(log, encoding="utf8", errors="ignore") as f:
        for ln in f:
            if ";" not in ln:
                continue
            ts, raw = ln.strip().split(";", 1)
            try:
                t_pkt = float(ts)
            except ValueError:
                continue
            pkt = parse_packet(raw)
            if pkt is None:
                continue
            t = t_pkt
            t0 = t if t0 is None else t0
            rssi.append(pkt[0])
            det.push(t, *pkt)
            n += 1
            if n % every:
                continue
            st = det.update()
            if not st or "rssi_drop" not in st:
                continue
            if st["crossing"] and not prev:
                starts.append(t); cur = st["rssi_drop"]
            if st["crossing"]:
                cur = max(cur, st["rssi_drop"])
            elif prev:
                dips.append(cur)
            prev = st["crossing"]
    if prev:
        dips.append(cur)
    dur = (t - t0) if n else 0.0
    return starts, dips, n, dur, float(np.median(rssi)) if rssi else float("nan")


def match_cues(cues, starts, before=0.5, window=4.0):
    """Each cue takes the first unmatched passage start in [cue - before, cue + window].
    -> (latency per matched cue or None, indices of passages left unmatched)."""
    used, lat = set(), []
    for c in cues:
        j = next((j for j, s in enumerate(starts) if j not in used and c - before <= s <= c + window), None)
        if j is None:
            lat.append(None)
        else:
            used.add(j); lat.append(starts[j] - c)
    return lat, [j for j in range(len(starts)) if j not in used]


def score(log):
    starts, dips, n, dur, med = detect_passages(log)
    print(f"{log}: {n} packets, {dur:.1f} s, {n / max(dur, 1e-9):.1f} Hz, median RSSI {med:.0f} dBm")
    with open(cues_path(log), newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and "prompt" in rows[0]:                       # quiet test: every passage is a false alarm
        print(f"false-alarm test: {len(starts)} passages counted (expected 0)")
        return
    cues = [float(r["host_time"]) for r in rows]
    lat, extra = match_cues(cues, starts)
    hits = [x for x in lat if x is not None]
    print(f"counted {len(hits)}/{len(cues)} cued crossings, {len(extra)} extra passages")
    for i, x in enumerate(lat, 1):
        if x is None:
            print(f"  cue {i}: missed")
    if hits:
        print(f"cue -> count: median {np.median(hits):.2f} s (min {min(hits):.2f}, max {max(hits):.2f})")
    if dips:
        print(f"max RSSI dip per passage: median {np.median(dips):.1f} dB (min {min(dips):.1f}, max {max(dips):.1f})")


# ---------------------------------------------------------------- recording

def say(text, wait=True):
    p = subprocess.Popen(["say", "-v", "Yelda", text])
    if wait:
        p.wait()


def start_detector(log):
    if not glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/cu.usbserial*"):
        sys.exit("Receiver not connected")
    det = subprocess.Popen([sys.executable, os.path.join(HERE, "live_detector.py"), "--save", log,
                            "--delay", str(DELAY), "--cal", str(CAL)], cwd=HERE)
    subprocess.Popen(["open", "http://localhost:8000"])
    return det, time.time()


def wait_until(t):
    while time.time() < t:
        time.sleep(0.1)


def write_cues(log, header, rows):
    with open(cues_path(log), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def stop(det):
    det.send_signal(signal.SIGINT)
    det.wait(timeout=10)


def record_cross(log, n):
    det, t0 = start_detector(log)
    say("Test başlıyor. Bağlantının bir tarafında, yaklaşık bir metre uzakta dur.")
    wait_until(t0 + DELAY - 1)
    say("Isınma. Kımıldama, kimse geçmesin.")
    wait_until(t0 + DELAY + CAL + 3)
    say("Hazır ol.")
    time.sleep(3)
    rows = []
    for i in range(1, n + 1):
        t = time.time()
        say("geç", wait=False)
        rows.append((i, round(t, 4)))
        print(f"cue {i}/{n}", flush=True)
        time.sleep(random.uniform(5.0, 9.0))
    write_cues(log, ["cue", "host_time"], rows)
    say("Yerinde dur, yirmi saniye kımıldama.")
    time.sleep(20)
    say("Bitti. Teşekkürler.")
    stop(det)


def record_quiet(log):
    det, t0 = start_detector(log)
    say("Yanlış alarm testi başlıyor. Bağlantının bir tarafında, bir metre uzakta dur.")
    wait_until(t0 + DELAY - 1)
    say("Isınma. Kımıldama.")
    start, rows = t0 + DELAY + CAL + 2, []
    for off, text in QUIET_PROMPTS:
        wait_until(start + off)
        rows.append((off, round(time.time(), 4), text))
        print(f"+{off:3d} s {text}", flush=True)
        say(text)
    write_cues(log, ["offset_s", "host_time", "prompt"], rows)
    time.sleep(2)
    stop(det)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["cross", "quiet", "score"])
    ap.add_argument("log")
    ap.add_argument("-n", type=int, default=15, help="number of cued crossings (cross)")
    a = ap.parse_args()
    if a.mode == "cross":
        record_cross(a.log, a.n); score(a.log)
    elif a.mode == "quiet":
        record_quiet(a.log); score(a.log)
    else:
        score(a.log)


if __name__ == "__main__":
    main()
