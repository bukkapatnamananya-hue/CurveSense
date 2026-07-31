/*
 * CurveSense — Complete Blind-Curve Alert System
 * ================================================
 * ESP32 DevModule + 16x2 LCD + HC-SR04 + LEDs + Buzzer
 *
 * WIRING:
 * ---------------------------------------------------------------
 * Component        Pin          ESP32 Pin
 * ---------------------------------------------------------------
 * LCD (PCF8574T)   VCC          VIN / 5V
 *                  GND          GND
 *                  SDA          GPIO 21
 *                  SCL          GPIO 22
 *
 * HC-SR04          VCC          VIN / 5V
 *                  GND          GND
 *                  TRIG         GPIO 5
 *                  ECHO         GPIO 18 (via 1kΩ + 2kΩ divider)
 *
 * Red LED          Anode(+)     GPIO 19 → 220Ω → LED → GND
 * Green LED        Anode(+)     GPIO 4  → 220Ω → LED → GND
 * Buzzer           +            GPIO 23
 *                  −            GND
 * ---------------------------------------------------------------
 *
 * VOLTAGE DIVIDER for HC-SR04 ECHO (5V → 3.3V):
 *   ECHO pin → 1kΩ → GPIO18
 *                      ↕
 *                     2kΩ → GND
 *
 * Libraries needed (Arduino Library Manager):
 *   1. LiquidCrystal_I2C  by Frank de Brabander
 */

#include <WiFi.h>
#include <WebServer.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// =============================================================
// CONFIGURATION — CHANGE THESE
// =============================================================
const char* WIFI_SSID     = "Sam1";
const char* WIFI_PASSWORD = "sam12345";

// PCF8574T I2C address (try 0x3F if 0x27 doesn't work)
#define LCD_ADDR  0x27
#define LCD_COLS  16
#define LCD_ROWS  2

// =============================================================
// PIN DEFINITIONS
// =============================================================
#define PIN_TRIG      5
#define PIN_ECHO      18
#define PIN_RED_LED   19
#define PIN_GREEN_LED 4
#define PIN_BUZZER    23

// =============================================================
// THRESHOLDS
// =============================================================
#define DIST_DANGER_CM    50    // < 50 cm  → rapid buzzer + red LED flash
#define DIST_WARNING_CM   150   // < 150 cm → steady buzzer + red LED
#define DIST_CAUTION_CM   300   // < 300 cm → slow beep + red LED dim
#define DIST_MAX_CM       400   // beyond this = no obstacle

// Buzzer frequencies
#define BUZZ_FREQ_DANGER  2500
#define BUZZ_FREQ_WARNING 1800
#define BUZZ_FREQ_CAUTION 1000

// =============================================================
// GLOBALS
// =============================================================
LiquidCrystal_I2C lcd(LCD_ADDR, LCD_COLS, LCD_ROWS);
WebServer server(80);

// Vehicle detection state (updated by Python via HTTP)
String detectedVehicles = "";      // e.g. "car:2,bus:1"
int    detectedDanger   = 0;       // 0=none, 3=car, 5=bus/truck
int    totalVehicleCount = 0;
unsigned long lastAlertTime = 0;
bool   vehicleAlertActive = false;

// Ultrasonic state
float  currentDistance = 999.0;
unsigned long lastDistRead = 0;
#define DIST_READ_INTERVAL 100  // ms between ultrasonic reads

// Buzzer state
unsigned long lastBuzzToggle = 0;
bool buzzerOn = false;

// LCD update throttle
unsigned long lastLCDUpdate = 0;
#define LCD_UPDATE_INTERVAL 300  // ms

// Custom LCD characters
byte iconCar[8]   = {0b00000, 0b00000, 0b01110, 0b11111, 0b11111, 0b01010, 0b00000, 0b00000};
byte iconTruck[8] = {0b00000, 0b11100, 0b11110, 0b11111, 0b11111, 0b01010, 0b00000, 0b00000};
byte iconBike[8]  = {0b00000, 0b00100, 0b01110, 0b00100, 0b01010, 0b10001, 0b00000, 0b00000};
byte iconWarn[8]  = {0b00100, 0b01010, 0b01010, 0b10001, 0b11111, 0b11011, 0b11111, 0b01110};
byte iconOK[8]    = {0b00000, 0b00001, 0b00010, 0b10100, 0b01000, 0b00000, 0b00000, 0b00000};

// =============================================================
// ULTRASONIC SENSOR
// =============================================================
float readDistance() {
  // Send trigger pulse
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);

  // Read echo with timeout (25ms = ~4.25m max)
  long duration = pulseIn(PIN_ECHO, HIGH, 25000);

  if (duration == 0) {
    return 999.0;  // No echo = nothing in range
  }

  float distance = (duration * 0.0343) / 2.0;  // cm
  return distance;
}

// =============================================================
// BUZZER CONTROL
// =============================================================
void updateBuzzer(float dist) {
  unsigned long now = millis();

  if (dist > DIST_CAUTION_CM && !vehicleAlertActive) {
    // Nothing nearby and no YOLO detection — silence
    noTone(PIN_BUZZER);
    buzzerOn = false;
    return;
  }

  // If YOLO detected a vehicle but ultrasonic hasn't yet, do a gentle beep
  if (vehicleAlertActive && dist > DIST_CAUTION_CM) {
    // Single short beep every 2 seconds to indicate YOLO detection
    unsigned long interval = 2000;
    if (now - lastBuzzToggle >= interval) {
      lastBuzzToggle = now;
      if (!buzzerOn) {
        tone(PIN_BUZZER, BUZZ_FREQ_CAUTION);
        buzzerOn = true;
      }
    } else if (buzzerOn && (now - lastBuzzToggle >= 100)) {
      noTone(PIN_BUZZER);
      buzzerOn = false;
    }
    return;
  }

  // Object detected by ultrasonic — buzz based on proximity
  if (dist < DIST_DANGER_CM) {
    // RAPID continuous buzz — VERY CLOSE
    tone(PIN_BUZZER, BUZZ_FREQ_DANGER);
    buzzerOn = true;

  } else if (dist < DIST_WARNING_CM) {
    // Fast intermittent beep
    unsigned long interval = 200;
    if (now - lastBuzzToggle >= interval) {
      lastBuzzToggle = now;
      if (buzzerOn) {
        noTone(PIN_BUZZER);
        buzzerOn = false;
      } else {
        tone(PIN_BUZZER, BUZZ_FREQ_WARNING);
        buzzerOn = true;
      }
    }

  } else if (dist < DIST_CAUTION_CM) {
    // Slow intermittent beep
    unsigned long interval = 600;
    if (now - lastBuzzToggle >= interval) {
      lastBuzzToggle = now;
      if (buzzerOn) {
        noTone(PIN_BUZZER);
        buzzerOn = false;
      } else {
        tone(PIN_BUZZER, BUZZ_FREQ_CAUTION);
        buzzerOn = true;
      }
    }
  }
}

// =============================================================
// LED CONTROL
// =============================================================
void updateLEDs(float dist) {
  if (dist < DIST_DANGER_CM) {
    // DANGER: Red LED flashing, Green OFF
    bool flash = (millis() / 100) % 2;  // fast flash
    digitalWrite(PIN_RED_LED, flash ? HIGH : LOW);
    digitalWrite(PIN_GREEN_LED, LOW);

  } else if (dist < DIST_WARNING_CM) {
    // WARNING: Red LED solid, Green OFF
    digitalWrite(PIN_RED_LED, HIGH);
    digitalWrite(PIN_GREEN_LED, LOW);

  } else if (dist < DIST_CAUTION_CM || vehicleAlertActive) {
    // CAUTION: Red LED dim (PWM), Green OFF
    analogWrite(PIN_RED_LED, 80);  // dim
    digitalWrite(PIN_GREEN_LED, LOW);

  } else {
    // ALL CLEAR: Green LED on, Red OFF
    digitalWrite(PIN_RED_LED, LOW);
    digitalWrite(PIN_GREEN_LED, HIGH);
  }
}

// =============================================================
// LCD DISPLAY
// Line 1 = CAM (what vehicle YOLO detected)
// Line 2 = SENSOR (ultrasonic distance)
// =============================================================
void updateLCD(float dist) {
  unsigned long now = millis();
  if (now - lastLCDUpdate < LCD_UPDATE_INTERVAL) return;
  lastLCDUpdate = now;

  lcd.clear();

  // ================= LINE 1: CAMERA DETECTION =================
  lcd.setCursor(0, 0);

  if (vehicleAlertActive) {
    // Camera detected a vehicle — show type and count
    if (detectedVehicles.indexOf("bus") >= 0) {
      lcd.write(1);  // truck/bus icon
      lcd.print("BUS");
    } else if (detectedVehicles.indexOf("truck") >= 0) {
      lcd.write(1);
      lcd.print("TRUCK");
    } else if (detectedVehicles.indexOf("car") >= 0) {
      lcd.write(0);  // car icon
      lcd.print("CAR");
    } else if (detectedVehicles.indexOf("motorcycle") >= 0) {
      lcd.write(2);  // bike icon
      lcd.print("BIKE");
    } else if (detectedVehicles.indexOf("bicycle") >= 0) {
      lcd.write(2);
      lcd.print("BICYCLE");
    } else {
      lcd.write(3);  // warning icon
      lcd.print("VEHICLE");
    }

    // Show count if more than 1
    if (totalVehicleCount > 1) {
      lcd.print(" x");
      lcd.print(totalVehicleCount);
    }

    // Show danger label on the right
    int cursorPos = 12;  // right-align danger label
    if (detectedDanger >= 5) {
      lcd.setCursor(12, 0);
      lcd.print(" !!");
    } else if (detectedDanger >= 3) {
      lcd.setCursor(13, 0);
      lcd.print(" !");
    }

  } else {
    // No camera detection
    lcd.write(4);  // checkmark icon
    lcd.print(" NO VEHICLE");
  }

  // ================= LINE 2: SENSOR DISTANCE =================
  lcd.setCursor(0, 1);

  if (dist < DIST_DANGER_CM) {
    // Very close — DANGER
    lcd.write(3);  // warning icon
    lcd.print("CLOSE! ");
    lcd.print((int)dist);
    lcd.print("cm");

  } else if (dist < DIST_WARNING_CM) {
    // Getting close — WARNING
    lcd.print("NEAR ");
    lcd.print((int)dist);
    lcd.print("cm ");
    lcd.write(3);

  } else if (dist < DIST_CAUTION_CM) {
    // Something approaching
    lcd.print("Dist:");
    lcd.print((int)dist);
    lcd.print("cm");

  } else {
    // Nothing in ultrasonic range
    if (vehicleAlertActive) {
      lcd.print("Approaching...");
    } else {
      lcd.write(4);  // checkmark
      lcd.print(" Road Clear");
    }
  }
}

// =============================================================
// HTTP HANDLERS
// =============================================================

// POST /alert — receives vehicle data from Python
// Body format: "vehicle_type:count,vehicle_type:count|danger_level|total_count"
// Example: "car:2,bus:1|5|3"
void handleAlert() {
  if (server.method() != HTTP_POST) {
    server.send(405, "text/plain", "POST only");
    return;
  }

  String body = server.arg("plain");
  Serial.println("[CurveSense] Alert: " + body);

  // Parse: vehicles|danger|total
  int sep1 = body.indexOf('|');
  int sep2 = body.indexOf('|', sep1 + 1);

  if (sep1 > 0 && sep2 > sep1) {
    detectedVehicles = body.substring(0, sep1);
    detectedDanger   = body.substring(sep1 + 1, sep2).toInt();
    totalVehicleCount = body.substring(sep2 + 1).toInt();
  } else {
    // Simple fallback
    detectedVehicles = body;
    detectedDanger = 3;
    totalVehicleCount = 1;
  }

  lastAlertTime = millis();
  vehicleAlertActive = true;

  server.send(200, "text/plain", "OK");
}

// GET /clear — Python signals no vehicles
void handleClear() {
  detectedVehicles = "";
  detectedDanger = 0;
  totalVehicleCount = 0;
  vehicleAlertActive = false;

  noTone(PIN_BUZZER);
  buzzerOn = false;

  Serial.println("[CurveSense] Cleared");
  server.send(200, "text/plain", "Cleared");
}

// GET /status — returns JSON status
void handleStatus() {
  String json = "{";
  json += "\"alert\":" + String(vehicleAlertActive ? "true" : "false");
  json += ",\"vehicles\":\"" + detectedVehicles + "\"";
  json += ",\"danger\":" + String(detectedDanger);
  json += ",\"total\":" + String(totalVehicleCount);
  json += ",\"distance\":" + String(currentDistance, 1);
  json += "}";
  server.send(200, "application/json", json);
}

// GET / — info page
void handleRoot() {
  String html = "<html><head><title>CurveSense</title>";
  html += "<meta http-equiv='refresh' content='2'>";
  html += "<style>body{font-family:monospace;background:#111;color:#0f0;padding:20px}";
  html += "h1{color:#0ff}.danger{color:#f00}.ok{color:#0f0}</style></head><body>";
  html += "<h1>CurveSense Alert System</h1>";
  html += "<p>Alert Active: " + String(vehicleAlertActive ? "<span class='danger'>YES</span>" : "<span class='ok'>NO</span>") + "</p>";
  html += "<p>Vehicles: " + detectedVehicles + "</p>";
  html += "<p>Danger Level: " + String(detectedDanger) + "</p>";
  html += "<p>Total Count: " + String(totalVehicleCount) + "</p>";
  html += "<p>Ultrasonic Distance: " + String(currentDistance, 1) + " cm</p>";
  html += "<hr><p>POST /alert — body: vehicles|danger|total</p>";
  html += "<p>GET /clear — clear alerts</p>";
  html += "<p>GET /status — JSON status</p>";
  html += "</body></html>";
  server.send(200, "text/html", html);
}

// =============================================================
// SETUP
// =============================================================
void setup() {
  Serial.begin(115200);
  Serial.println("\n========================================");
  Serial.println("  CurveSense Alert System v2.0");
  Serial.println("========================================\n");

  // Pin modes
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_RED_LED, OUTPUT);
  pinMode(PIN_GREEN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);

  // Start with green LED
  digitalWrite(PIN_GREEN_LED, HIGH);
  digitalWrite(PIN_RED_LED, LOW);

  // Initialize LCD
  Wire.begin(21, 22);
  lcd.init();
  lcd.backlight();

  // Create custom characters
  lcd.createChar(0, iconCar);
  lcd.createChar(1, iconTruck);
  lcd.createChar(2, iconBike);
  lcd.createChar(3, iconWarn);
  lcd.createChar(4, iconOK);

  // Startup display
  lcd.setCursor(0, 0);
  lcd.print("  CurveSense  ");
  lcd.setCursor(0, 1);
  lcd.print("  Starting... ");

  // Startup buzzer beep
  tone(PIN_BUZZER, 1000);
  delay(150);
  noTone(PIN_BUZZER);

  // Connect to WiFi
  Serial.print("[CurveSense] Connecting to: ");
  Serial.println(WIFI_SSID);

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  lcd.setCursor(0, 1);
  lcd.print("WiFi...        ");

  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 40) {
    delay(500);
    Serial.print(".");
    // Blink green LED while connecting
    digitalWrite(PIN_GREEN_LED, attempts % 2);
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\n[CurveSense] WiFi Connected!");
    Serial.print("[CurveSense] IP Address: ");
    Serial.println(WiFi.localIP());

    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("  CurveSense  ");
    lcd.setCursor(0, 1);
    lcd.print(WiFi.localIP().toString());

    // Success: double beep
    digitalWrite(PIN_GREEN_LED, HIGH);
    tone(PIN_BUZZER, 1500); delay(100); noTone(PIN_BUZZER);
    delay(100);
    tone(PIN_BUZZER, 2000); delay(100); noTone(PIN_BUZZER);

  } else {
    Serial.println("\n[CurveSense] WiFi FAILED!");
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("WiFi FAILED!");
    lcd.setCursor(0, 1);
    lcd.print("Check config");
    // Error: long low beep
    digitalWrite(PIN_RED_LED, HIGH);
    digitalWrite(PIN_GREEN_LED, LOW);
    tone(PIN_BUZZER, 500); delay(1000); noTone(PIN_BUZZER);
    while (true) { delay(1000); }
  }

  // Setup HTTP server
  server.on("/", HTTP_GET, handleRoot);
  server.on("/alert", HTTP_POST, handleAlert);
  server.on("/clear", HTTP_GET, handleClear);
  server.on("/status", HTTP_GET, handleStatus);
  server.begin();

  Serial.println("[CurveSense] HTTP Server started on port 80");
  Serial.println("[CurveSense] System ready!\n");

  delay(3000);  // Show IP for 3 seconds

  // Initial "all clear" display
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("  CurveSense  ");
  lcd.setCursor(0, 1);
  lcd.write(4);
  lcd.print(" Road Clear");
}

// =============================================================
// MAIN LOOP
// =============================================================
void loop() {
  // Handle incoming HTTP requests from Python
  server.handleClient();

  // Read ultrasonic sensor periodically
  unsigned long now = millis();
  if (now - lastDistRead >= DIST_READ_INTERVAL) {
    lastDistRead = now;
    float raw = readDistance();

    // Simple moving average (smooth out noise)
    currentDistance = (currentDistance * 0.6) + (raw * 0.4);
  }

  // Auto-clear vehicle alert after 5 seconds of no updates
  if (vehicleAlertActive && (now - lastAlertTime > 5000)) {
    vehicleAlertActive = false;
    detectedVehicles = "";
    detectedDanger = 0;
    totalVehicleCount = 0;
    Serial.println("[CurveSense] Alert timeout — cleared");
  }

  // Update outputs
  updateBuzzer(currentDistance);
  updateLEDs(currentDistance);
  updateLCD(currentDistance);

  delay(10);
}