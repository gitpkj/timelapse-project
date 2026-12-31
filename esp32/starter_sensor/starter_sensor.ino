// Reads the laser (VL53L0X) and the DHT11, and sends them to the Raspberry Pi
// over Wi-Fi once a minute. Wi-Fi name and password go in secrets.h.
// After it is loaded once by USB, new versions can be loaded over Wi-Fi (port: starter-sensor).
// Laser: SDA P21, SCL P22. DHT11: P4.
// Needs two libraries: "VL53L0X" by Pololu and "DHT sensor library" by Adafruit.
#include <algorithm>
#include <ArduinoOTA.h>
#include <DHT.h>
#include <ESPmDNS.h>
#include <HTTPClient.h>
#include <VL53L0X.h>
#include <WiFi.h>
#include <Wire.h>
#include "secrets.h"

const char *PI_NAME = "raspberrypi";
const unsigned long EVERY_MS = 60000;
const int READINGS = 9;
DHT dht(4, DHT11);
IPAddress pi;

VL53L0X laser;
bool laserReady = false;

// One laser reading in mm, or -1. The library does the sensor's full setup and calibration.
int readLaser() {
  if (!laserReady) {
    laser.setTimeout(500);
    laserReady = laser.init() && laser.setMeasurementTimingBudget(200000);  // slower is steadier
    if (!laserReady) {
      Serial.println("No answer from the laser sensor. Check the four wires.");
      return -1;
    }
  }
  int mm = laser.readRangeSingleMillimeters();
  if (laser.timeoutOccurred()) { laserReady = false; return -1; }
  return ((laser.readReg(0x14) & 0x78) >> 3) == 11 ? mm : -1;  // 11 is a good reading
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
  ArduinoOTA.setHostname("starter-sensor");  // also gives the board its name on the network
  ArduinoOTA.setPassword(UPDATE_PASSWORD);
  ArduinoOTA.begin();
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
  unsigned long every = sent ? EVERY_MS : 10000;
  // Wait for the next reading, ready to take a new program over Wi-Fi.
  while (millis() - start < every) {
    ArduinoOTA.handle();
    delay(20);
  }
}
