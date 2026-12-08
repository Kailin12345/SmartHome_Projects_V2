#include <Arduino.h>

void setup() {
  Serial.begin(115200);
  delay(100);
  Serial.println();
  Serial.println(F("SmartHome ESP8266 firmware starting"));
  Serial.println(F("Board profile: NodeMCU ESP8266 V3 / nodemcuv2"));
  Serial.println(F("Sensors and display: not configured"));
  Serial.println(F("Wi-Fi and API integrations: not configured"));
  Serial.println(F("Waiting for hardware configuration"));
}

void loop() {
  delay(1000);
}
