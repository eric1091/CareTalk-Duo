# CareTalk Duo

An Arduino-based patient–nurse call system developed as a three-person university hackathon project in November 2026.

The system allows patients to select requests using a joystick and receive feedback through LEDs and a buzzer. A Python dashboard allows nurses to monitor requests and update their status via USB serial communication.

## Prototype

![Hardware prototype](prototype.jpg)

Arduino UNO, joystick, LEDs, buzzer, and breadboard.

## Dashboard

![Python dashboard](dashboard.png)

Python/Tkinter monitoring dashboard in demo mode.

## Implementation

- Joystick input and ADC center calibration
- Exponential moving average (EMA), alpha = 0.30
- Hysteresis thresholds of 170 and 105 ADC counts
- 1.5-second hold to confirm a request
- Two-way USB serial communication at 115200 baud
- Request monitoring, status updates, and CSV export

## Technologies

- Arduino UNO
- C/C++
- Python
- Tkinter
- PySerial

## Repository layout

- `CareTalk_Duo_Arduino.ino` — Arduino sketch
- `CareTalk_Dashboard.py` — Python dashboard
- `requirements.txt` — Python dependencies

## Getting started

Install Python 3 with Tkinter and run:

```bash
python CareTalk_Dashboard.py
```

Demo mode does not require an Arduino.

For hardware communication, install the required dependency:

```bash
python -m pip install -r requirements.txt
```

Open the Arduino sketch in Arduino IDE, select Arduino UNO and the correct serial port, and upload the sketch. Close the Arduino serial monitor before connecting the dashboard. Keep the joystick centered during startup calibration.

## Wiring

| Component | Arduino pin |
| --- | --- |
| Joystick X / Y | A0 / A1 |
| Joystick switch | D2 |
| Optional touch sensor | D3 |
| Status LEDs | D5, D6, D7 |
| Active buzzer | D8 |

Use a common ground and appropriate series resistors for the LEDs.

## Award

Grand Prize — NEXT-U CREATIVE University Arduino Hackathon, November 2026.

## Project notes

This was a three-person team project at Hoseo University. The optional matrix display was not part of the demonstrated implementation. The dashboard screenshot shows simulated data in demo mode.

This project is an educational prototype and is not intended for clinical use or real medical emergencies.
