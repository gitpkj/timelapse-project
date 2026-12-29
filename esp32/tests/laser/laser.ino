// Test 4: VL53L0X laser distance sensor (Adafruit 3317) on an ESP32.
// Black: GND. Red: 3V3. Blue (SDA): P21. Yellow (SCL): P22.
// Needs no library: it uses the chip's power-on settings, which is enough to
// prove the wiring. Use a full library before trusting exact heights.
#include <Wire.h>

const uint8_t ADDR = 0x29;
bool ready = false;
uint8_t stopVariable = 0;  // chip's own value, needed to start each reading

bool writeReg(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(ADDR);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool readRegs(uint8_t reg, uint8_t *out, uint8_t count) {
  Wire.beginTransmission(ADDR);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(ADDR, count) != count) return false;
  for (uint8_t i = 0; i < count; i++) out[i] = Wire.read();
  return true;
}

bool findSensor() {
  uint8_t id = 0, v = 0;
  if (!readRegs(0xC0, &id, 1)) {
    Serial.println("No answer from the laser sensor. Check the four wires.");
    return false;
  }
  Serial.printf("Sensor answered, ID 0x%02X (%s)\n", id, id == 0xEE ? "VL53L0X, correct" : "not the expected 0xEE");
  if (id != 0xEE) return false;
  if (!readRegs(0x89, &v, 1) || !writeReg(0x89, v | 0x01)) return false;  // 2.8 V signal mode
  writeReg(0x88, 0x00);
  writeReg(0x80, 0x01); writeReg(0xFF, 0x01); writeReg(0x00, 0x00);
  bool ok = readRegs(0x91, &stopVariable, 1);
  writeReg(0x00, 0x01); writeReg(0xFF, 0x00); writeReg(0x80, 0x00);
  // Raise the "done" flag when a new reading is ready; without this it never sets.
  return ok && writeReg(0x0A, 0x04) && writeReg(0x0B, 0x01);
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Wire.begin(21, 22);
  Wire.setClock(100000);
}

void loop() {
  if (!ready) {
    ready = findSensor();
    if (!ready) { delay(2000); return; }
  }
  writeReg(0x80, 0x01); writeReg(0xFF, 0x01); writeReg(0x00, 0x00);
  writeReg(0x91, stopVariable);
  writeReg(0x00, 0x01); writeReg(0xFF, 0x00); writeReg(0x80, 0x00);
  if (!writeReg(0x00, 0x01)) { ready = false; return; }  // take one reading

  uint8_t done = 0;
  unsigned long start = millis();
  while ((done & 0x07) == 0) {
    if (!readRegs(0x13, &done, 1)) { ready = false; return; }
    if (millis() - start > 500) { Serial.println("Reading timed out"); delay(500); return; }
    delay(5);
  }

  uint8_t r[12];
  if (!readRegs(0x14, r, 12)) { ready = false; return; }
  writeReg(0x0B, 0x01);  // clear, ready for the next one

  uint8_t status = (r[0] & 0x78) >> 3;
  int mm = (r[10] << 8) | r[11];
  if (status == 11) Serial.printf("%d mm\n", mm);
  else Serial.printf("no good reading (status %d, raw %d mm)\n", status, mm);
  delay(500);
}
