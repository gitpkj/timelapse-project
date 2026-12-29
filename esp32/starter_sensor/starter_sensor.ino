// Reads the laser (VL53L0X) and the DHT11, and sends them to the Raspberry Pi
// over Wi-Fi once a minute. Wi-Fi name and password go in secrets.h.
// Laser: SDA P21, SCL P22. DHT11: P4.
#include <algorithm>
#include <DHT.h>
#include <ESPmDNS.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <Wire.h>
#include "secrets.h"

const char *PI_NAME = "raspberrypi";
const unsigned long EVERY_MS = 60000;
const int READINGS = 9;
DHT dht(4, DHT11);
IPAddress pi;

const uint8_t ADDR = 0x29;
bool laserReady = false;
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

// One laser reading in mm, or -1.
int readLaser() {
  if (!laserReady && !(laserReady = findSensor())) return -1;
  writeReg(0x80, 0x01); writeReg(0xFF, 0x01); writeReg(0x00, 0x00);
  writeReg(0x91, stopVariable);
  writeReg(0x00, 0x01); writeReg(0xFF, 0x00); writeReg(0x80, 0x00);
  if (!writeReg(0x00, 0x01)) { laserReady = false; return -1; }
  uint8_t done = 0;
  unsigned long start = millis();
  while ((done & 0x07) == 0) {
    if (!readRegs(0x13, &done, 1) || millis() - start > 500) { laserReady = false; return -1; }
    delay(5);
  }
  uint8_t r[12];
  if (!readRegs(0x14, r, 12)) { laserReady = false; return -1; }
  writeReg(0x0B, 0x01);
  return ((r[0] & 0x78) >> 3) == 11 ? (r[10] << 8) | r[11] : -1;
}

// The middle of 9 readings, which ignores strays. -1 if most of them failed.
int middleLaser() {
  int good[READINGS], n = 0;
  for (int i = 0; i < READINGS; i++) {
    int mm = readLaser();
    if (mm >= 0) good[n++] = mm;
    delay(30);
  }
  if (n <= READINGS / 2) return -1;
  std::sort(good, good + n);
  return good[n / 2];
}

bool connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return true;
  Serial.println("Joining Wi-Fi...");
  WiFi.disconnect();
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Couldn't join. Check secrets.h, and that the network is 2.4 GHz.");
    return false;
  }
  Serial.println("Wi-Fi connected");
  MDNS.begin("starter-sensor");
  pi = IPAddress();
  return true;
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Wire.begin(21, 22);
  Wire.setClock(100000);
  dht.begin();
  WiFi.mode(WIFI_STA);
}

void loop() {
  unsigned long start = millis();
  int mm = middleLaser();
  float f = dht.readTemperature(true), h = dht.readHumidity();
  String body = "{\"distance_mm\":" + (mm < 0 ? String("null") : String(mm)) +
                ",\"temperature_f\":" + (isnan(f) ? String("null") : String(f, 1)) +
                ",\"humidity\":" + (isnan(h) ? String("null") : String(h, 0)) + "}";
  Serial.println(body);
  bool sent = false;
  if (connectWifi()) {
    if (pi == IPAddress()) pi = MDNS.queryHost(PI_NAME, 5000);
    if (pi == IPAddress()) Serial.println("Can't find the Pi on this Wi-Fi");
    else {
      HTTPClient http;
      http.setConnectTimeout(5000);
      http.setTimeout(8000);
      http.begin("http://" + pi.toString() + ":8080/reading");
      http.addHeader("X-Starter", "1");
      http.addHeader("Content-Type", "application/json");
      int code = http.POST(body);
      http.end();
      sent = code == 200;
      Serial.println(sent ? "Sent to the Pi" : "The Pi didn't take it: " + String(code));
      if (!sent) pi = IPAddress();  // look it up again, its address may have changed
    }
  }
  unsigned long every = sent ? EVERY_MS : 10000, used = millis() - start;
  if (used < every) delay(every - used);
}
