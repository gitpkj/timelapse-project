# Wiring guide

Two sensors, wired and tested one at a time. The colors match the build this came from, but any wire works.

**Unplug the USB cable before you add or move a wire.** Keep the ESP32 off metal, on wood or cardboard.

## What you need

- ESP32 board (this guide uses a 38-pin NodeMCU ESP-32S) and a USB cable that carries data
- Breadboard
- DHT11 temperature and humidity sensor on a small board with three pins
- VL53L0X laser sensor (Adafruit 3317)
- STEMMA QT or Qwiic cable with loose pins on the other end
- 5 jumper wires with a socket on one end and a pin on the other, plus 1 with a pin on both ends

The five holes in a short numbered row (a to e) are joined together. The long line marked minus down the side is joined too, and it's used for ground. On some breadboards that line has a break halfway, so stay on one half.

## Step 1: temperature and humidity

Push the DHT11's three pins into column e, rows 1, 2 and 3. Read the letters on your sensor, because the order varies. On this one, row 1 is the signal (S), row 2 is power and row 3 is ground.

| From | To |
|---|---|
| ESP32 GND, next to P19 | minus line |
| Row 3 (DHT11 ground) | minus line |
| ESP32 3V3 | row 2 (DHT11 power) |
| ESP32 P4 | row 1 (DHT11 signal) |

Some boards have a pin printed GND beside 5V that may not be ground. Use the one next to P19.

**Test it:** load `esp32/tests/temperature` and open the Serial Monitor at 115200. You should see the room's temperature. Breathe on the sensor and the humidity should climb.

## Step 2: the laser

The strip of loose pins that comes with the sensor isn't needed, and there's no soldering. Push the cable's plug into the socket on either edge of the sensor board. Both sockets work the same.

| Cable wire | Breadboard | Then to |
|---|---|---|
| Black (ground) | minus line | |
| Red (power) | a2 | shares row 2 with the DHT11's 3V3 |
| Blue (SDA) | a6 | jumper from e6 to ESP32 P21 |
| Yellow (SCL) | a8 | jumper from e8 to ESP32 P22 |

Check the red wire before you plug in. It goes to 3V3, not 5V.

**Test it:** load `esp32/tests/laser` and hold your hand a few inches above the sensor. The number in millimeters should follow your hand. If nothing is in range, it won't give a distance.

To move the sensor farther away, add a socket-to-pin jumper to each of the cable's four pins.

## The old ultrasonic sensor

Earlier builds had an HC-SR04, the sensor with two round "cans". The laser does its job now, so leave it off. If yours is still wired in, unplug the ESP32 and take off the sensor, its two resistors, and its wires to 5V, P18, P19 and the minus line. Leave the DHT11 and laser wires alone.

## Step 3: Wi-Fi

No new wires. Follow "Set up the ESP32" in the [README](README.md). Once it's running, the ESP32 can move to any USB phone charger.

## If something looks wrong

- **Something is hot or smells burnt:** unplug the USB cable right away.
- **The ESP32's light goes out:** unplug it. Power is probably touching ground.
- **The computer doesn't see the ESP32:** try another cable. Some only charge. The same goes for hub ports marked PD.
- **No reading:** unplug, push each wire in again and check the row numbers.
