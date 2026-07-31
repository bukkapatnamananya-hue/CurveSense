#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>

// =========================
// Wi-Fi
// =========================
const char* ssid = "Sam1";
const char* password = "sam12345";

// =========================
// AI Thinker ESP32-CAM pins
// =========================
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5

#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

WebServer server(80);
bool streaming = false;

// =========================
// Serve web page
// =========================
void handleRoot() {
  String html = "<!DOCTYPE html><html><head>";
  html += "<title>CurveSense ESP32-CAM</title></head><body>";
  html += "<h2>CurveSense Camera</h2>";
  html += "<img src='/stream' width='640'>";
  html += "</body></html>";
  server.send(200, "text/html", html);
}

// =========================
// MJPEG Stream with timeout protection
// =========================
void handleStream() {
  if (streaming) {
    server.send(503, "text/plain", "Stream busy - only 1 client allowed");
    return;
  }

  streaming = true;
  WiFiClient client = server.client();

  client.println("HTTP/1.1 200 OK");
  client.println("Content-Type: multipart/x-mixed-replace; boundary=frame");
  client.println("Access-Control-Allow-Origin: *");
  client.println();

  Serial.println("[CAM] Stream client connected");

  unsigned long lastFrameTime = millis();
  int errorCount = 0;

  while (client.connected()) {
    camera_fb_t *fb = esp_camera_fb_get();

    if (!fb) {
      Serial.println("[CAM] Capture failed");
      errorCount++;
      if (errorCount > 5) {
        Serial.println("[CAM] Too many errors, stopping stream");
        break;
      }
      delay(100);
      continue;
    }

    errorCount = 0;

    // Send frame
    int written = 0;
    written += client.printf("--frame\r\n");
    written += client.printf("Content-Type: image/jpeg\r\n");
    written += client.printf("Content-Length: %u\r\n\r\n", fb->len);

    if (written > 0) {
      size_t sent = client.write(fb->buf, fb->len);
      if (sent == 0) {
        // Client disconnected
        esp_camera_fb_return(fb);
        Serial.println("[CAM] Client write failed");
        break;
      }
      client.printf("\r\n");
    } else {
      esp_camera_fb_return(fb);
      break;
    }

    esp_camera_fb_return(fb);
    lastFrameTime = millis();

    // Small delay for stability
    delay(30);

    // Safety: if no frames sent for 10 seconds, break
    if (millis() - lastFrameTime > 10000) {
      Serial.println("[CAM] Stream timeout");
      break;
    }
  }

  client.stop();
  streaming = false;
  Serial.println("[CAM] Stream ended - ready for new client");
}

// =========================
// Single capture endpoint
// =========================
void handleCapture() {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    server.send(500, "text/plain", "Capture failed");
    return;
  }
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send_P(200, "image/jpeg", (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n[CurveSense] ESP32-CAM Starting...");

  // Camera config
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_VGA;
  config.jpeg_quality = 12;
  config.fb_count = 2;  // Double buffer - prevents freezing

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[CAM] Camera init FAILED: 0x%x\n", err);
    Serial.println("[CAM] Restarting in 3 seconds...");
    delay(3000);
    ESP.restart();  // Auto-restart on failure
    return;
  }
  Serial.println("[CAM] Camera OK!");

  // WiFi
  WiFi.begin(ssid, password);
  Serial.print("[CAM] WiFi connecting");
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("\n[CAM] WiFi FAILED! Restarting...");
    delay(2000);
    ESP.restart();
    return;
  }

  Serial.println("\n[CAM] WiFi OK!");
  Serial.print("[CAM] IP: ");
  Serial.println(WiFi.localIP());

  // Web server
  server.on("/", handleRoot);
  server.on("/stream", handleStream);
  server.on("/capture", handleCapture);
  server.begin();

  Serial.println("[CAM] Web server started!");
  Serial.println("[CAM] Ready for connections!");
}

void loop() {
  server.handleClient();

  // Auto-restart if WiFi drops
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[CAM] WiFi lost! Restarting...");
    delay(2000);
    ESP.restart();
  }
}