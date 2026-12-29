// First version: Arduino Uno with a DHT11 on pin 2. Prints Celsius every 2 seconds.
// timelapse_capture_images_and_data.py expects Fahrenheit, so use readTemperature(true)
// with it, and a longer delay: it takes one photo per reading.
#include "DHT.h"

#define DHTPIN 2     // Pin where the DHT11 data pin is connected
#define DHTTYPE DHT11   // DHT11 sensor type

DHT dht(DHTPIN, DHTTYPE);

void setup() {
  Serial.begin(9600);
  dht.begin();
  Serial.println("DHT11 sensor setup complete.");
}

void loop() {
  float temperature = dht.readTemperature(); // Read temperature in Celsius
  float humidity = dht.readHumidity();      // Read humidity

  if (isnan(temperature) || isnan(humidity)) {
    Serial.println("Failed to read from DHT sensor!");
    return;
  }

  Serial.print(temperature);
  Serial.print(",");
  Serial.println(humidity);

  delay(2000); // Wait 2 seconds between readings
}
