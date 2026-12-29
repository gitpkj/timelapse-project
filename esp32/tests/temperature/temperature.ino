// Test 1: DHT11 temperature and humidity sensor on an ESP32.
// Wiring: VCC to 3V3, GND to GND, DATA to GPIO 4.
#include <DHT.h>

const int DHT_PIN = 4;
DHT dht(DHT_PIN, DHT11);

void setup() {
  Serial.begin(115200);
  dht.begin();
}

void loop() {
  delay(2000);  // the DHT11 can't be read faster than this
  float f = dht.readTemperature(true);  // true = Fahrenheit
  float h = dht.readHumidity();
  if (isnan(f) || isnan(h)) {
    Serial.println("No reading. Check the three DHT11 wires.");
    return;
  }
  Serial.printf("Temperature %.1f F, humidity %.0f%%\n", f, h);
}
