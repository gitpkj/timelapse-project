// Test 4: VL53L0X laser distance sensor (Adafruit 3317) on an ESP32, twice a second.
// Black: GND. Red: 3V3. Blue (SDA): P21. Yellow (SCL): P22.
// Needs the library "VL53L0X" by Pololu, which does the sensor's full setup and calibration.
// signal: how much of the laser's own light comes back. ambient: other light. spads: how many of
// the sensor's light detectors it is using. status 11 is a good reading.
#include <Wire.h>
#include <VL53L0X.h>

VL53L0X laser;
bool ready = false;

void setup() {
  Serial.begin(115200);
  delay(500);
  Wire.begin(21, 22);
  Wire.setClock(100000);
}

void loop() {
  if (!ready) {
    laser.setTimeout(500);
    ready = laser.init() && laser.setMeasurementTimingBudget(200000);
    Serial.println(ready ? "Laser set up" : "No answer from the laser sensor. Check the four wires.");
    if (!ready) { delay(1000); return; }
  }
  uint16_t mm = laser.readRangeSingleMillimeters();
  if (laser.timeoutOccurred()) { Serial.println("The laser stopped answering"); ready = false; return; }
  uint8_t r[12];
  laser.readMulti(0x14, r, 12);
  Serial.printf("%u mm  status %u  signal %.2f  ambient %.2f  spads %.1f\n", mm, (r[0] & 0x78) >> 3,
                ((r[6] << 8) | r[7]) / 128.0, ((r[8] << 8) | r[9]) / 128.0, ((r[2] << 8) | r[3]) / 256.0);
  delay(300);
}
