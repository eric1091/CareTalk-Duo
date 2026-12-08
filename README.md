# CareTalk Duo

An Arduino-based patient–nurse call system prototype developed as a three-person university hackathon project in November 2026.

The prototype uses a joystick to select a request and a PC dashboard to manage its status. The patient receives feedback through LEDs and a buzzer. Communication is over USB serial at 115200 baud.

## Implementation

- Arduino UNO: joystick ADC input, center calibration, exponential moving average (alpha = 0.30), hysteresis (170/105 ADC counts), and a 1.5-second hold to confirm a request.
- Python/Tkinter: request monitoring, status updates, simulated input, ADC visualization, and CSV export.
- Optional capacitive touch input; enable only when the module is connected. The optional matrix display is disabled by default and was not part of the demonstrated implementation.

## Repository layout

- `CareTalk_Duo_Arduino.ino`: Arduino sketch
- `CareTalk_Dashboard.py`: Python dashboard
- `requirements.txt`: Python dependencies

## Running the dashboard

Install Python 3 with Tkinter, then run:

```sh
python CareTalk_Dashboard.py
```

Demo mode does not require an Arduino. To connect hardware, install `pyserial`:

```sh
python -m pip install -r requirements.txt
```

Open the sketch in Arduino IDE, select Arduino UNO and the correct serial port, and upload. Close the Arduino serial monitor before connecting from the dashboard. Keep the joystick centered during startup calibration.

## Wiring

| Component | Arduino pin |
| --- | --- |
| Joystick X / Y | A0 / A1 |
| Joystick switch | D2 |
| Optional touch module | D3 |
| Status LEDs | D5, D6, D7 (individual series resistors) |
| Active buzzer module | D8 |

Connect common ground and use appropriate power and component ratings.

## Project notes

Grand Prize, NEXT-U CREATIVE university Arduino hackathon, November 2026. This is a team project, not a commercial or clinical system. The archived code is a prototype; it is not certified or intended for real medical emergencies. Demo statistics are simulated. No clinical validation is claimed.
