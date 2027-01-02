# Sourdough starter tracker

Watches a jar of sourdough starter rise. A laser on the lid measures how far away the starter is, a small sensor reads temperature and humidity, and a camera takes photos and time-lapses. You check it all from a web page on your phone.

The first version, from December 2024, used an Arduino Uno and a camera. The current one started in December 2026 and swaps the Uno for an ESP32, which adds the laser and sends its readings over Wi-Fi. It still uses the Raspberry Pi and camera.

**Status, January 1, 2027:** the rise now comes from the photos (`pi/level.py`), in any see-through container, with nothing to measure or set up. It shows as a percent: 100% means doubled. The laser followed the first full rise, then missed most of the second one, and why isn't known yet. Its readings are still saved.

**Laser tip:** peel the tiny yellow film off the sensor first. With it on, ours read about 30 mm too far.

## How it works

1. The ESP32 reads the sensors once a minute. For distance it takes nine readings and keeps the middle one.
2. It sends the numbers to the Raspberry Pi over home Wi-Fi.
3. The Pi saves them to `readings.csv`, runs the camera and serves the phone page.
4. After each photo, the Pi finds the starter's surface in it and works out how far it has risen.

The camera and the Pi are enough for the rise. The ESP32 and its sensors add temperature, humidity and the laser.

The two boards don't need a cable between them. Each one just needs its own USB power.

## What's in here

| File or folder | What it does |
|---|---|
| `WIRING.md` | Step-by-step wiring for both sensors |
| `esp32/starter_sensor/` | The program that runs on the ESP32 |
| `esp32/tests/` | Small programs for testing one sensor at a time over USB |
| `pi/` | The Pi's camera app and phone page |
| `pi/level.py` | Measures the rise from the photos |
| `pi/sticker.pdf` | Optional: a page of stickers to print, for the rise in millimeters |
| `pi/sender.py` | Measures each new photo, and optionally sends photos and readings to your own web endpoint, so you can look from outside home |
| `scripts/` | Measure starter height, count bubbles and make a video with graphs |
| `images/`, `processed_images/` | Example photos from December 25, 2024, before and after processing |
| `data_log.csv`, `combined_starter_data.csv` | The data that goes with those photos |
| `first-version/` | The Arduino Uno sketch and capture script from 2024 |

## Parts

| Part | Exactly which one |
|---|---|
| Sensor board | NodeMCU ESP-32S V1.1, 38 pins |
| Distance sensor | VL53L0X laser, Adafruit product 3317, on a STEMMA QT / Qwiic cable |
| Temperature and humidity | DHT11, from an Elegoo Uno R3 Super Starter Kit |
| Camera computer | Raspberry Pi Zero 2 W with a 64 GB card |
| Camera | Raspberry Pi Camera Module 2 (IMX219), in a clear case that holds the camera on its lid |
| Wiring | Breadboard and jumper wires |

An HC-SR04 ultrasonic sensor (the one with two round "cans") was tried before the laser arrived. Its beam is wide and a jar is narrow, so the laser replaced it. The current program doesn't use it.

## Wiring

The [wiring guide](WIRING.md) goes one step at a time. The short version:

| Sensor | ESP32 |
|---|---|
| Laser power (red) | 3V3 |
| Laser ground (black) | GND |
| Laser SDA (blue) | P21 |
| Laser SCL (yellow) | P22 |
| DHT11 power | 3V3 |
| DHT11 ground | GND |
| DHT11 data | P4 |

## Set up the Pi

You need Raspberry Pi OS Bookworm with `rpicam-still` and `ffmpeg`. The app itself only uses Python's standard library. The service file expects a user named `pi` and the app in `/home/pi/starter`.

```bash
mkdir -p /home/pi/starter
cp pi/app.py pi/page.html pi/focus.html /home/pi/starter/
sudo cp pi/starter-camera.service /etc/systemd/system/
sudo systemctl enable --now starter-camera
```

Then open `http://raspberrypi.local:8080` on a phone that's on the same Wi-Fi.

**Focus:** the Camera Module 2 is focused by turning a ring on the lens, and ours came focused too far away for a jar. Between runs, press "Focus the camera" for a live close-up with a sharpness number, and turn the ring a little at a time until the number is highest.

**The page has no password.** Anyone on your Wi-Fi can see the photos and use the camera, so don't open it up to the internet.

The Pi has no clock battery. After a restart it shows new readings right away, but it doesn't save them until it has the right time.

## The rise

`level.py` needs OpenCV and NumPy:

```bash
sudo apt install python3-opencv python3-numpy
cp pi/level.py pi/sender.py /home/pi/starter/
python3 /home/pi/starter/level.py /home/pi/starter/runs/20270101-111942
```

Use the name of your own run. It writes `rise.csv` in that folder, and the phone page shows it. `sender.py` runs it after every photo, but it's written to send to a web endpoint of your own (`STARTER_URL` in `starter-sender.service`). Without one, run `level.py` by hand or from cron. A photo takes a Pi Zero 2 W about 2 seconds.

What it needs from you:

- Put the container in the middle of the photo, with its bottom in view.
- Don't move the camera or the container during a run. Start a new run for a new jar.
- Wipe the glass above the starter. Thick smears can throw it off for a while.

It looks for starter that's yellower than the glass above it, or brighter in a dark room. So far it has been tried on three containers: two round glass jars and a square plastic one.

**Millimeters (optional):** print `pi/sticker.pdf` at 100% and check that a black square is 20 mm wide. Cut one out with its white border and stick it upright and flat on the front of the container, facing the camera, off to one side and above where the starter will reach. It has to be there in the run's first photo. This part has only been tested on photos with the square added by computer, not yet with a printed one. To make the page again, run `python3 sticker.py`, which needs Pillow too.

## Set up the ESP32

1. In `esp32/starter_sensor/`, copy `secrets.example.h` to `secrets.h` and type in your Wi-Fi name and password. Make up an update password too. It has to be a 2.4 GHz network. Git ignores `secrets.h`, so it stays on your computer.
2. In the Arduino IDE, install the ESP32 boards, the "DHT sensor library" from Adafruit and the "VL53L0X" library from Pololu.
3. Choose "ESP32 Dev Module" and upload `starter_sensor.ino`.
4. If your Pi isn't named `raspberrypi`, change `PI_NAME` near the top first.

The Serial Monitor at 115200 should say "Sent to the Pi".

## The first version's measuring scripts

These scripts are from the first version and run on the example photos. They haven't been connected to the new laser readings or the new photo folders yet.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cd scripts
python3 bubbles_and_height.py
python3 timelapse_animation.py
```

`bubbles_and_height.py` asks you to click along the top of the starter and draw a box around the jar. It measures height in pixels from the bottom of the photo, so it can't give a true percent rise. Both scripts write over the example results.

In the example, the starter's top edge went from 500 to 698 pixels over about eight hours, and the bubble count went from 3 to 107.
