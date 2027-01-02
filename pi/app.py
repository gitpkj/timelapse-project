"""Starter camera: takes a photo every few minutes and shows them on a phone page.

Runs on the Raspberry Pi (home Wi-Fi only, port 8080). Python standard library only.
The camera is used only while a run is on, when "Take one photo" is pressed, or on the focus page.
"""
import bisect, csv, json, os, re, shutil, subprocess, tempfile, threading, time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(os.environ.get("STARTER_ROOT", Path(__file__).resolve().parent))
RUNS = ROOT / "runs"
STATE = ROOT / "state.json"
READINGS = ROOT / "readings.csv"
CLOCK_SET = Path(os.environ.get("STARTER_CLOCK", "/run/systemd/timesync/synchronized"))
PORT = int(os.environ.get("STARTER_PORT", "8080"))
CAPTURE = os.environ.get("STARTER_CAPTURE")  # only set for tests: replaces the whole camera command
PHOTO = "rpicam-still -n -t 2000 --width 1640 --height 1232 -q 88 --framerate 3 --ev 0.4"
PROBE = "rpicam-still -n -t 1000 --width 320 --height 240"
# A live close-up of where the jar stands, for focusing. Same camera mode as the photos, not enlarged.
LIVE = os.environ.get("STARTER_LIVE") or ("rpicam-vid -n -t 600000 --codec mjpeg -q 90 --mode 1640:1232 --roi 0.3,0.45,0.4,0.4 "
                                          "--width 640 --height 480 --framerate 5 --ev 0.4 --flush -o -")
CAMERA_TUNING = Path("/usr/share/libcamera/ipa/rpi/vc4/imx219.json")
# Color, set by eye 2026-12-30 with the box lid on. Auto turns the photos purple.
LEDS_ONLY = "1.73,1.21"
ROOM_LIGHT_TOO = "1.38,1.58"
DIM_LUX = 130  # the four LEDs alone read about 72
LASER_GOOD_FROM = "2026-12-31 14:03:00"  # distances before this were wrong (film on the sensor)
NEAR = timedelta(minutes=3)
MIN_FREE = 2 * 10**9
RUN_NAME = re.compile(r"^(sample|single|\d{8}-\d{6})$")
PHOTO_NAME = re.compile(r"^[\w.-]+\.jpg$")

lock = threading.RLock()
camera = threading.Lock()
wake = threading.Event()
state = {"on": False, "run": None, "minutes": 5, "error": None}
video = {"run": None, "status": "idle"}
focus = {"on": False, "frame": None, "asked": 0.0, "error": None}
latest = None  # newest sensor reading from the ESP32


def save():
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, STATE)


def photos(run):
    if not run or not (RUNS / run).is_dir():
        return []
    return sorted(p.name for p in (RUNS / run).glob("*.jpg"))


def slow_shutter():
    """A copy of the camera's own settings that lets the shutter stay open up to 0.3 seconds.
    Nothing in the box moves, so a slow shutter is brighter without blur or grain."""
    ours = ROOT / "camera-tuning.json"
    if not ours.exists():
        tuning = json.loads(CAMERA_TUNING.read_text())
        for part in tuning["algorithms"]:
            agc = part.get("rpi.agc")
            for channel in (agc.get("channels") or [agc]) if agc else []:
                channel["exposure_modes"]["normal"] = {"shutter": [100, 30000, 120000, 300000, 300000], "gain": [1.0, 1.0, 1.0, 2.0, 6.0]}
        ours.write_text(json.dumps(tuning))
    return ["--tuning-file", str(ours)]


def command():
    """Looks at how bright the box is, then picks the color to match."""
    if CAPTURE:
        return CAPTURE.split()
    color, extra = ROOM_LIGHT_TOO, []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            info = Path(tmp) / "info.json"
            subprocess.run(PROBE.split() + ["--metadata", str(info), "-o", tmp + "/probe.jpg"], capture_output=True, timeout=20, check=True)
            lux = json.loads(info.read_text())["Lux"]
        color = LEDS_ONLY if lux < DIM_LUX else ROOM_LIGHT_TOO
        extra = slow_shutter()
        print(f"light: {lux:.0f} lux, color {color}", flush=True)
    except Exception as e:
        print("light check:", repr(e), flush=True)
    return PHOTO.split() + extra + ["--awbgains", color, "-o"]


def live():
    """Keeps the newest picture from the camera in focus["frame"] until nobody has asked for one for
    8 seconds, or a photo needs the camera."""
    try:
        with camera:
            extra = [] if CAPTURE else slow_shutter() + ["--awbgains", LEDS_ONLY]
            film = subprocess.Popen(LIVE.split() + extra, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

            def watch():
                while film.poll() is None:
                    if not focus["on"] or time.monotonic() - focus["asked"] > 8:
                        film.terminate()
                        return
                    time.sleep(0.2)
            threading.Thread(target=watch, daemon=True).start()
            data = b""
            while chunk := film.stdout.read1(65536):
                data += chunk
                while (end := data.find(b"\xff\xd9")) >= 0:
                    start = data.find(b"\xff\xd8")
                    if 0 <= start < end:
                        focus["frame"] = data[start:end + 2]
                    data = data[end + 2:]
            try:
                film.wait(5)
            except subprocess.TimeoutExpired:
                film.kill()
                film.wait()
            if focus["frame"] is None and focus["on"]:
                focus["error"] = "The camera didn't start. Check the ribbon cable"
    except Exception as e:
        focus["error"] = "The camera didn't answer"
        print("focus:", repr(e), flush=True)
    finally:
        focus.update(on=False, frame=None)


def take(run):
    folder = RUNS / run
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(ROOT).free < MIN_FREE:
        raise RuntimeError("The memory card is almost full")
    part = folder / "next.part"
    focus["on"] = False  # a photo always comes first
    with camera:
        done = subprocess.run(command() + [str(part)], capture_output=True, text=True, timeout=60)
    if done.returncode or not part.exists() or part.stat().st_size < 1000:
        part.unlink(missing_ok=True)
        raise RuntimeError("The camera didn't take a photo. Check the ribbon cable")
    part.rename(folder / (time.strftime("%Y%m%d-%H%M%S") + ".jpg"))


def loop():
    while True:
        with lock:
            on, run, minutes = state["on"], state["run"], state["minutes"]
        if not on:
            wake.wait()
            wake.clear()
            continue
        start = time.monotonic()
        error = None
        try:
            take(run)
        except Exception as e:
            error = str(e) if isinstance(e, RuntimeError) else "The camera didn't answer"
            print("capture:", repr(e), flush=True)
        with lock:
            state["error"] = error
            save()
        if wake.wait(max(1, minutes * 60 - (time.monotonic() - start))):
            wake.clear()


def make_video(run):
    out, part = RUNS / run / "timelapse.mp4", RUNS / run / "timelapse.part"
    listing = RUNS / run / "list.txt"
    try:
        names = photos(run)
        listing.write_text("".join(f"file '{n}'\nduration 0.0833\n" for n in names))
        subprocess.run(["nice", "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing),
                        "-vf", "scale=1280:-2,format=yuv420p", "-r", "12", "-c:v", "libx264", "-preset", "veryfast",
                        "-threads", "2", "-movflags", "+faststart", "-f", "mp4", str(part)],
                       check=True, timeout=1800)
        os.replace(part, out)
        video["status"] = "ready"
    except Exception as e:
        print("video:", repr(e), flush=True)
        video["status"] = "failed"
    finally:
        listing.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


def restore():
    """After a power cut, carry on with a run only if its last photo is under an hour old."""
    try:
        old = json.loads(STATE.read_text())
    except (OSError, ValueError):
        return
    state["minutes"], state["run"] = old.get("minutes", 5), old.get("run")
    if not old.get("on"):
        return
    # The Pi has no clock battery, so wait for the real time before judging the gap.
    for _ in range(60):
        r = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True)
        if r.stdout.strip() == "yes":
            break
        time.sleep(5)
    else:
        return
    names = photos(state["run"])
    if names and 0 <= time.time() - (RUNS / state["run"] / names[-1]).stat().st_mtime < 3600:
        with lock:
            state["on"] = True
        wake.set()


def video_ready(run):
    """True only if the video includes the newest photo."""
    film, names = RUNS / run / "timelapse.mp4", photos(run)
    return film.exists() and bool(names) and film.stat().st_mtime >= (RUNS / run / names[-1]).stat().st_mtime


def number(value, low, high):
    """A sensible number, None if the sensor had no answer, or ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError("out of range")
    return value


def add_reading(body):
    global latest
    r = {"distance_mm": number(body.get("distance_mm"), 0, 2500),
         "temperature_f": number(body.get("temperature_f"), -40, 200),
         "humidity": number(body.get("humidity"), 0, 100)}
    with lock:
        latest = dict(r, at=time.monotonic())
        # The Pi has no clock battery. Until it has the real time, show the reading but don't save it.
        if not CLOCK_SET.exists():
            return
        new = not READINGS.exists()
        with READINGS.open("a") as f:
            if new:
                f.write("time,distance_mm,temperature_f,humidity\n")
            f.write(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()) + "," +
                    ",".join("" if v is None else str(v) for v in r.values()) + "\n")


def amounts(body):
    """The feeding from the page's form: grams, or None for a box left empty."""
    return dict({k: number(body.get(k), 0, 2000) for k in ("starter_g", "water_g", "flour_g")}, about=body.get("about") is True)


def save_fed(run, fed):
    (RUNS / run).mkdir(parents=True, exist_ok=True)
    tmp = RUNS / run / "fed.part"
    tmp.write_text(json.dumps(fed))
    os.replace(tmp, RUNS / run / "fed.json")  # sender.py passes it on to the online page


def read_fed(run):
    try:
        return json.loads((RUNS / run / "fed.json").read_text())
    except (OSError, ValueError):
        return None


def photo_rises(run):
    """{photo name: (percent, mm)} risen since the run's start, measured from the photos by level.py.
    mm is None when the scale isn't known."""
    try:
        with (RUNS / run / "rise.csv").open(newline="") as f:
            return {r["photo"]: (float(r["pct"]), float(r["mm"]) if r["mm"] else None) for r in csv.DictReader(f) if r["pct"]}
    except (OSError, KeyError, TypeError, ValueError):
        return {}


def photo_readings(run):
    """The saved reading closest to each photo, in photo order, or None if there's none within 3 minutes.
    rise_pct and rise_mm come from the photos, not the laser, which missed most of the 2027-01-01 rise."""
    taken = []
    for name in photos(run):
        try:
            taken.append(datetime.strptime(name[:15], "%Y%m%d-%H%M%S"))
        except ValueError:
            taken.append(None)
    known = [t for t in taken if t]
    if not known:
        return taken
    # The log grows forever and the Pi is slow, so skip other days' lines before reading their numbers.
    first, last = str(min(known) - NEAR), str(max(known) + NEAR)
    rows = []
    try:
        with READINGS.open(newline="") as f:
            for row in csv.reader(f):
                if not row or not first <= row[0] <= last:
                    continue
                try:
                    mm, temp, humidity = (float(v) if v else None for v in row[1:])
                    at = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue  # a line cut short by a power cut
                rows.append((at, {"distance_mm": mm if row[0] >= LASER_GOOD_FROM else None, "temperature_f": temp, "humidity": humidity}))
    except OSError:
        pass
    rows.sort(key=lambda x: x[0])
    times = [x[0] for x in rows]
    rises = photo_rises(run)
    out = []
    for name, t in zip(photos(run), taken):
        i = bisect.bisect(times, t) if t else 0
        near = min(rows[max(0, i - 1):i + 1], key=lambda x: abs(x[0] - t), default=None) if t else None
        close = near and abs(near[0] - t) <= NEAR
        rise = rises.get(name)
        if not close and rise is None:
            out.append(None)
            continue
        reading = near[1] if close else {"distance_mm": None, "temperature_f": None, "humidity": None}
        pct, mm = (None if v is None else int((v + 0.5) // 1) for v in rise or (None, None))
        out.append(dict(reading, rise_pct=pct, rise_mm=mm))
    return out


def status():
    runs = sorted((d.name for d in RUNS.iterdir() if d.is_dir() and RUN_NAME.match(d.name) and photos(d.name)),
                  key=lambda n: (n != "sample", n != "single", n), reverse=True)
    with lock:
        s = dict(state)
    s["reading"] = dict(latest, age=round(time.monotonic() - latest["at"])) if latest else None
    s["runs"] = [{"name": r, "photos": photos(r), "video": video_ready(r), "fed": read_fed(r)} for r in runs]
    s["making"] = video["run"] if video["status"] == "working" else None
    s["videoFailed"] = video["run"] if video["status"] == "failed" else None
    return s


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host == "localhost" or host.endswith(".local") or re.fullmatch(r"[\d.]+", host) is not None

    def send_file(self, path, kind):
        try:
            size = path.stat().st_size
            f = path.open("rb")
        except OSError:
            return self.send(404, {"error": "Not found"})
        with f:
            start, end, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            if m and int(m[1]) < size:  # iPhones need this to play video
                start, code = int(m[1]), 206
                end = min(int(m[2]), size - 1) if m[2] else size - 1
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "max-age=86400" if kind == "image/jpeg" else "no-store")
            self.end_headers()
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {"error": "Not allowed"})
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(200, (Path(__file__).parent / "page.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/focus":
            return self.send(200, (Path(__file__).parent / "focus.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/focus.jpg":
            focus["asked"] = time.monotonic()
            if focus["frame"] is None:
                return self.send(503, {"error": focus["error"], "on": focus["on"]})
            return self.send(200, focus["frame"], "image/jpeg")
        if path == "/status":
            return self.send(200, status())
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "photo" and RUN_NAME.match(parts[1]) and PHOTO_NAME.match(parts[2]):
            return self.send_file(RUNS / parts[1] / parts[2], "image/jpeg")
        if len(parts) == 2 and parts[0] == "readings" and RUN_NAME.match(parts[1]):
            return self.send(200, photo_readings(parts[1]))
        if len(parts) == 2 and parts[0] == "video" and RUN_NAME.match(parts[1]):
            return self.send_file(RUNS / parts[1] / "timelapse.mp4", "video/mp4")
        self.send(404, {"error": "Not found"})

    def do_POST(self):
        # The custom header stops other websites from pressing these buttons.
        if not self.host_ok() or self.headers.get("X-Starter") != "1":
            return self.send(403, {"error": "Not allowed"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1000)) or b"{}")
        except ValueError:
            return self.send(400, {"error": "Bad request"})
        if not isinstance(body, dict):
            return self.send(400, {"error": "Bad request"})
        if self.path == "/reading":
            try:
                add_reading(body)
            except ValueError:
                return self.send(400, {"error": "Bad reading"})
            return self.send(200, {"ok": True})
        if self.path == "/start":
            minutes = body.get("minutes")
            if minutes not in (1, 2, 5, 10, 15):
                return self.send(400, {"error": "Pick how often"})
            with lock:
                if not state["on"]:
                    state.update(on=True, run=time.strftime("%Y%m%d-%H%M%S"), minutes=minutes, error=None)
                    save()
                    wake.set()
        elif self.path == "/fed":
            # A feeding ends the batch that's on and starts the next one, with its first photo right away.
            try:
                fed = amounts(body)
            except ValueError:
                return self.send(400, {"error": "Check the amounts"})
            with lock:
                run = time.strftime("%Y%m%d-%H%M%S")
                save_fed(run, fed)
                state.update(on=True, run=run, error=None)
                save()
                wake.set()
        elif self.path == "/amounts":
            run = body.get("run")
            if not isinstance(run, str) or not re.fullmatch(r"\d{8}-\d{6}", run) or not photos(run):
                return self.send(400, {"error": "Pick a batch"})
            try:
                save_fed(run, amounts(body))
            except ValueError:
                return self.send(400, {"error": "Check the amounts"})
        elif self.path == "/stop":
            with lock:
                state.update(on=False, error=None)
                save()
                wake.set()
        elif self.path == "/focus":
            with lock:
                if state["on"]:
                    return self.send(409, {"error": "A batch is recording. Stop it first: moving the camera would spoil its rise."})
                if not focus["on"]:
                    focus.update(on=True, frame=None, error=None, asked=time.monotonic())
                    threading.Thread(target=live, daemon=True).start()
            return self.send(200, {"ok": True})
        elif self.path == "/snap":
            try:
                take("single")
            except Exception as e:
                return self.send(500, {"error": str(e) if isinstance(e, RuntimeError) else "The camera didn't answer"})
        elif self.path == "/video":
            run = body.get("run")
            if not isinstance(run, str) or not RUN_NAME.match(run) or len(photos(run)) < 2:
                return self.send(400, {"error": "Needs at least 2 photos"})
            with lock:
                if video["status"] == "working":
                    return self.send(409, {"error": "Already making a video"})
                video.update(run=run, status="working")
            threading.Thread(target=make_video, args=(run,), daemon=True).start()
        else:
            return self.send(404, {"error": "Not found"})
        self.send(200, status())


if __name__ == "__main__":
    RUNS.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=loop, daemon=True).start()
    threading.Thread(target=restore, daemon=True).start()
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
