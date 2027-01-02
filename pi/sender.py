"""Sends new run photos and sensor readings to the private /starter page (Dough Bro).

Runs beside app.py as its own service. It only sends outward, so nothing on the internet can reach
the Pi. If the Wi-Fi drops it tries again and catches up. Only photos from a timed run are sent,
never "Take one photo" shots. It also has level.py measure the rise in each new photo, in a process
of its own so the image tools don't stay in memory. The key in the file `key` stays on this Pi.
"""
import csv, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("STARTER_ROOT", Path(__file__).resolve().parent))
URL = os.environ.get("STARTER_URL", "")  # set in starter-sender.service
SENT = ROOT / "sent.json"
CLOCK_SET = Path(os.environ.get("STARTER_CLOCK", "/run/systemd/timesync/synchronized"))
RUN = re.compile(r"^\d{8}-\d{6}$")
MAX_AGE = 2 * 86400  # after a long outage, skip anything older than two days
SHRINK = ["ffmpeg", "-y", "-loglevel", "error", "-i", "{in}", "-vf", "scale=1100:-2", "-q:v", "5", "-f", "mjpeg", "{out}"]


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def post(data, headers):
    key = (ROOT / "key").read_text().strip()
    req = urllib.request.Request(URL, data=data, headers=dict(headers, **{"X-Starter-Key": key}), method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


def load():
    try:
        return json.loads(SENT.read_text())
    except (OSError, ValueError):
        # First time: begin with the newest run.
        runs = sorted(d.name for d in (ROOT / "runs").iterdir() if RUN.match(d.name))
        start = time.mktime(time.strptime(runs[-1], "%Y%m%d-%H%M%S")) - 1 if runs else time.time()
        return {"photo": start, "reading": start}


def save(sent):
    tmp = SENT.with_suffix(".tmp")
    tmp.write_text(json.dumps(sent))
    os.replace(tmp, SENT)


def new_readings(since):
    rows = []
    try:
        lines = (ROOT / "readings.csv").read_text().splitlines()[1:]
    except OSError:
        return rows
    for line in lines[-3000:]:
        try:
            when, *values = line.split(",")
            t = time.mktime(time.strptime(when, "%Y-%m-%d %H:%M:%S"))
            mm, f, h = (float(v) if v else None for v in values)
        except ValueError:
            continue
        if t > since:
            rows.append((t, {"at": iso(t), "distance_mm": None if mm is None else round(mm), "temperature_f": f, "humidity": h}))
    return sorted(rows, key=lambda r: r[0])


def new_photos(since):
    found = []
    for run in (ROOT / "runs").iterdir():
        if RUN.match(run.name):
            for p in run.glob("*.jpg"):
                try:
                    t = time.mktime(time.strptime(p.stem, "%Y%m%d-%H%M%S"))
                except ValueError:
                    continue
                if t > since:
                    found.append((t, p))
    return sorted(found)


def measure():
    """Measures the two newest runs' photos that aren't in rise.csv yet. Never stops the sending."""
    for run in sorted(d for d in (ROOT / "runs").iterdir() if RUN.match(d.name))[-2:]:
        names = list(run.glob("*.jpg"))
        rise = run / "rise.csv"
        if names and not (rise.exists() and rise.stat().st_mtime >= max(p.stat().st_mtime for p in names)):
            try:
                subprocess.run(["nice", sys.executable, str(Path(__file__).with_name("level.py")), str(run)], check=True, timeout=900)
            except Exception as e:
                print("measure:", type(e).__name__, flush=True)


def new_rises(since):
    """Rises newer than `since`, plus the two before them, which a newer photo can still change."""
    found = []
    for run in (ROOT / "runs").iterdir():
        if not RUN.match(run.name) or not (run / "rise.csv").exists():
            continue
        with (run / "rise.csv").open(newline="") as f:
            rows = [(time.mktime(time.strptime(r["photo"][:15], "%Y%m%d-%H%M%S")), r["mm"]) for r in csv.DictReader(f)]
        first = next((i for i, (t, _) in enumerate(rows) if t > since), None)
        if first is not None:
            found += [(t, {"at": iso(t), "mm": float(mm) if mm else None}) for t, mm in rows[max(0, first - 2):]]
    return sorted(found, key=lambda r: r[0])


def send_fed(sent):
    """The amounts typed in at a feeding, again whenever they're changed."""
    for run in sorted(d for d in (ROOT / "runs").iterdir() if RUN.match(d.name))[-2:]:
        fed = run / "fed.json"
        # The batch exists online once its first photo is there.
        first = min((p.stem for p in run.glob("*.jpg")), default=None)
        if not fed.exists() or not first or time.mktime(time.strptime(first, "%Y%m%d-%H%M%S")) > sent["photo"]:
            continue
        changed, done = fed.stat().st_mtime, sent.setdefault("fed", {})
        if done.get(run.name) != changed:
            post(json.dumps({"fed": dict(json.loads(fed.read_text()), session=run.name)}).encode(), {"Content-Type": "application/json"})
            sent["fed"] = {**done, run.name: changed}
            save(sent)


def send_once(sent):
    oldest = time.time() - MAX_AGE
    rows = new_readings(max(sent["reading"], oldest))
    for i in range(0, len(rows), 400):
        part = rows[i:i + 400]
        post(json.dumps({"readings": [r for _, r in part]}).encode(), {"Content-Type": "application/json"})
        sent["reading"] = part[-1][0]
        save(sent)
    small = ROOT / "send.jpg.tmp"
    for t, photo in new_photos(max(sent["photo"], oldest)):
        subprocess.run([a.format(**{"in": photo, "out": small}) for a in SHRINK], check=True, timeout=60)
        post(small.read_bytes(), {"Content-Type": "image/jpeg", "X-Photo-At": iso(t), "X-Session": photo.parent.name})
        small.unlink(missing_ok=True)
        sent["photo"] = t
        save(sent)
    send_fed(sent)
    measure()
    rises = new_rises(max(sent.get("rise", 0), oldest))
    for i in range(0, len(rises), 400):
        part = rises[i:i + 400]
        post(json.dumps({"rises": [r for _, r in part]}).encode(), {"Content-Type": "application/json"})
        sent["rise"] = part[-1][0]
        save(sent)


def main():
    while not CLOCK_SET.exists():  # times would be wrong
        time.sleep(5)
    sent, wait = load(), 20
    while True:
        try:
            send_once(sent)
            wait = 20
        except Exception as e:
            # Never print the request: its headers hold the key.
            print("send:", type(e).__name__, getattr(e, "code", ""), flush=True)
            wait = min(wait * 2, 600)
        time.sleep(wait)


if __name__ == "__main__":
    main()
