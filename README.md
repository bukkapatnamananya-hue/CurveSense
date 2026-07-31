# CurveSense

## AI-Powered Blind Curve Vehicle Detection System

CurveSense is a smart road safety system designed to reduce accidents at blind curves in hilly regions. It combines computer vision, IoT, and embedded systems to detect approaching vehicles and warn drivers in real time.

## Features

- Real-time vehicle detection using YOLOv8
- ESP32-CAM live video streaming
- Vehicle classification (Car, Bus, Truck, Motorcycle, Bicycle)
- LCD-based warning display
- Ultrasonic distance sensing
- LED and buzzer alerts
- Wireless communication over Wi-Fi

## Hardware Used

- ESP32-CAM
- ESP32 Dev Module
- HC-SR04 Ultrasonic Sensor
- 16x2 I2C LCD
- LEDs
- Buzzer
- Jumper Wires
- Breadboard

## Software Used

- Python
- OpenCV
- Ultralytics YOLOv8
- Arduino IDE
- VS Code

## Folder Structure

```
CurveSense
│
├── ESP32_CAM
│   └── esp32_cam.ino
│
├── ESP32_LCD
│   └── esp32_lcd.ino
│
├── Python
│   └── curvesense_detect.py
│
├── requirements.txt
├── README.md
└── .gitignore
```

## Installation

```bash
pip install -r requirements.txt
```

## Run

```bash
python Python/curvesense_detect.py
```

## Team

CurveSense Hackathon Team