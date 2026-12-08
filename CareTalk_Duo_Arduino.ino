/*
 CareTalk Duo FINAL - Arduino UNO / patient input + nurse dashboard

 Joystick: VRx=A0, VRy=A1, SW=D2 (optional calibration button)
 LEDs: D5=yellow, D6=blue, D7=green; each series 220-330 ohm
 Active buzzer signal: D8 (3-pin module VCC->5V, GND->GND)
 Touch input D3: TTP223 VCC=5V, GND=GND, OUT=D3 (optional).
 Optional MAX7219 matrix driver: DIN=D10, CS=D9, CLK=D11, VCC=5V, GND=GND.
 A raw dot matrix without MAX7219 is NOT supported by these 3 pins.
 115200 baud USB serial. Tilt a direction and HOLD for 1500ms: sends automatically!
 Release to center to re-arm. SW is NEVER required to send a request.

 Demo use only: not appropriate for real patient emergency alerts.
*/
#include <Arduino.h>
#include <string.h>
#include <stdlib.h>

const byte PIN_X = A0;
const byte PIN_Y = A1;
const byte PIN_SW = 2;
const byte PIN_TOUCH = 3;
const byte PIN_WAIT = 5;
const byte PIN_ACK = 6;
const byte PIN_GREEN = 7;
const byte PIN_BUZZ = 8;

const bool USE_TOUCH_MODULE = false;  // change to TRUE only when TTP223 is connected
const bool JOY_UP_IS_LOW = true;       // change if your joystick is reversed
const bool JOY_LEFT_IS_LOW = true;     // change if reversed
const bool ENABLE_MAX7219 = false;     // set TRUE only after verifying MAX7219 driver is present
const byte MATRIX_MODULE_COUNT = 1;   // use 4 for a 4 x MAX7219 chain (if present)
const byte PIN_MATRIX_DIN = 10;
const byte PIN_MATRIX_CS = 9;
const byte PIN_MATRIX_CLK = 11;

const unsigned long SAMPLE_MS = 25;
const unsigned long HOLD_MS = 1500;   // 1.5 seconds
const unsigned long STABLE_MS = 125;  // reject rapid changes
const unsigned long REARM_MS = 220;   // keep centered before re-arming
const unsigned long BLINK_MS = 400;
const unsigned long PING_MS = 1000;
const unsigned long HOLD_REPORT_MS = 100;
const int ENTER_THRESHOLD = 170;      // joystick filtered distance from center
const int EXIT_THRESHOLD = 105;       // hysteresis dead zone
const float EMA_ALPHA = 0.30f;        // filter: lower = smoother but slower

enum Choice { NONE, WATER, POSITION, PAIN, SOS, HELP };
enum Stage { IDLE, WAITING, ACKNOWLEDGED, COMING, DONE };

Stage stage = IDLE;
Choice currentChoice = NONE;
Choice candidate = NONE;
Choice activeChoice = NONE;
unsigned long candidateStart = 0;
unsigned long stableSince = 0;
unsigned long neutralSince = 0;
unsigned long lastSample = 0;
unsigned long lastProgress = 0;
unsigned long lastPing = 0;
unsigned long lastAdcReport = 0;
// Event audio: asynchronous, no delays that disrupt the joystick hold.
byte beepsLeft = 0;
bool beepIsOn = false;
unsigned int beepHighMs = 70;
unsigned int beepGapMs = 80;
unsigned long beepSwitchAt = 0;
unsigned long touchPressStarted = 0;
bool touchFired = false;
unsigned long touchChanged = 0;
unsigned long switchPressedSince = 0;
unsigned int requestId = 0;
bool armed = true;
bool lastTouch = false;
bool stableTouch = false;
bool lastSwitch = HIGH;
bool recalibratedThisPress = false;
int centerX = 512;
int centerY = 512;
float filteredX = 512.0f;
float filteredY = 512.0f;
const char *activeSource = "NONE";
char commandBuf[64];
byte commandLen = 0;

const char *choiceName(Choice choice) {
  switch (choice) {
    case WATER: return "WATER";
    case POSITION: return "POSITION";
    case PAIN: return "PAIN";
    case SOS: return "SOS";
    case HELP: return "HELP";
    default: return "NONE";
  }
}

const char *stageName(Stage s) {
  switch (s) {
    case WAITING: return "WAIT";
    case ACKNOWLEDGED: return "ACK";
    case COMING: return "COMING";
    case DONE: return "DONE";
    default: return "IDLE";
  }
}

void sendState() {
  Serial.print(F("STATE,")); Serial.print(requestId);
  Serial.print(','); Serial.println(stageName(stage));
}
void sendSync() {
  Serial.print(F("SYNC,")); Serial.print(requestId);
  Serial.print(','); Serial.print(stageName(stage));
  Serial.print(','); Serial.print(choiceName(activeChoice));
  Serial.print(','); Serial.println(activeSource);
}
void startBeeps(byte count, unsigned int onMs, unsigned int gapMs) {
  beepsLeft = count;
  beepHighMs = onMs;
  beepGapMs = gapMs;
  beepIsOn = count > 0;
  digitalWrite(PIN_BUZZ, beepIsOn ? HIGH : LOW);
  beepSwitchAt = millis() + onMs;
}

void updateBeeps(unsigned long now) {
  if (beepsLeft == 0 || (long)(now - beepSwitchAt) < 0) return;
  if (beepIsOn) {
    digitalWrite(PIN_BUZZ, LOW);
    beepIsOn = false;
    --beepsLeft;
    if (beepsLeft > 0) beepSwitchAt = now + beepGapMs;
  } else {
    digitalWrite(PIN_BUZZ, HIGH);
    beepIsOn = true;
    beepSwitchAt = now + beepHighMs;
  }
}

// Supports MAX7219 driver modules only; not a bare LED matrix.
void matrixWrite(byte reg, byte val) {
  if (!ENABLE_MAX7219) return;
  digitalWrite(PIN_MATRIX_CS, LOW);
  for (byte i = 0; i < MATRIX_MODULE_COUNT; ++i) {
    shiftOut(PIN_MATRIX_DIN, PIN_MATRIX_CLK, MSBFIRST, reg);
    shiftOut(PIN_MATRIX_DIN, PIN_MATRIX_CLK, MSBFIRST, val);
  }
  digitalWrite(PIN_MATRIX_CS, HIGH);
}

void matrixDisplay(byte shape) {
  if (!ENABLE_MAX7219) return;
  // 8x8 icons: 0 idle dot, 1 water, 2 reposition, 3 pain,
  // 4 SOS, 5 general help, 6 acknowledged, 7 en-route, 8 done.
  const byte icons[9][8] = {
    {0x00,0x00,0x00,0x18,0x18,0x00,0x00,0x00},
    {0x08,0x18,0x1C,0x3E,0x3E,0x1C,0x00,0x00},
    {0x18,0x18,0x7E,0xDB,0x7E,0x18,0x18,0x00},
    {0x18,0x18,0x18,0x18,0x18,0x00,0x18,0x00},
    {0x3C,0x7E,0xE7,0xC3,0xE7,0x7E,0x3C,0x00},
    {0x00,0x18,0x3C,0x7E,0x18,0x18,0x18,0x00},
    {0x00,0x03,0x07,0x0E,0xDC,0xF8,0x70,0x00},
    {0x00,0x18,0x3C,0x7E,0x18,0x18,0x18,0x00},
    {0x00,0x66,0x66,0x00,0x81,0x42,0x3C,0x00}
  };
  if (shape > 8) shape = 0;
  for (byte r = 0; r < 8; ++r) matrixWrite(r + 1, icons[shape][r]);
}

void matrixInit() {
  if (!ENABLE_MAX7219) return;
  pinMode(PIN_MATRIX_DIN, OUTPUT);
  pinMode(PIN_MATRIX_CS, OUTPUT);
  pinMode(PIN_MATRIX_CLK, OUTPUT);
  digitalWrite(PIN_MATRIX_CS, HIGH);
  matrixWrite(0x0F, 0); // display test off
  matrixWrite(0x09, 0); // no BCD decode
  matrixWrite(0x0B, 7); // scan 8 rows
  matrixWrite(0x0A, 2); // low brightness
  matrixWrite(0x0C, 1); // normal operation
  matrixDisplay(0);
}

byte choiceShape(Choice choice) {
  switch(choice) {
    case WATER: return 1;
    case POSITION: return 2;
    case PAIN: return 3;
    case SOS: return 4;
    case HELP: return 5;
    default: return 0;
  }
}

void sendSelection() {
  Serial.print(F("SEL,")); Serial.println(choiceName(currentChoice));
  if (currentChoice != NONE) {
    // selection preview is SHORT; confirmation after actual send is LONG.
    byte n = currentChoice == WATER ? 1 : currentChoice == POSITION ? 2 :
             currentChoice == PAIN ? 3 : 4;
    startBeeps(n, 50, 65);
    if (stage == IDLE || stage == DONE) matrixDisplay(choiceShape(currentChoice));
  } else if (stage == IDLE || stage == DONE) {
    matrixDisplay(stage == DONE ? 8 : 0);
  }
}
void sendHoldProgress(unsigned long now) {
  if (now - lastProgress < HOLD_REPORT_MS) return;
  lastProgress = now;
  unsigned int pct = 0;
  if (armed && candidate != NONE && now - candidateStart >= STABLE_MS) {
    unsigned long elapsed = now - candidateStart;
    pct = (elapsed >= HOLD_MS) ? 100 : (unsigned int)(100UL * elapsed / HOLD_MS);
  }
  Serial.print(F("HOLD,")); Serial.print(choiceName(candidate));
  Serial.print(','); Serial.print(pct);
  if (candidate != NONE && !armed) Serial.println(F(",LOCKED"));
  else Serial.println(F(""));
}

void calibrateCenter() {
  long sx = 0;
  long sy = 0;
  for (byte i = 0; i < 64; ++i) {
    sx += analogRead(PIN_X);
    sy += analogRead(PIN_Y);
    delay(4);
  }
  int nx = sx / 64;
  int ny = sy / 64;
  // Most joystick modules center near 512. If held far from center,
  // do not mistake the extreme position for the neutral position.
  if (nx >= 300 && nx <= 720 && ny >= 300 && ny <= 720) {
    centerX = nx;
    centerY = ny;
  } else {
    centerX = 512;
    centerY = 512;
    Serial.println(F("WARN,CAL_KEEP_CENTER"));
  }
  filteredX = centerX;
  filteredY = centerY;
  candidate = NONE;
  currentChoice = NONE;
  stableSince = 0;
  candidateStart = 0;
  neutralSince = 0;
  armed = true;
  Serial.print(F("CAL,")); Serial.print(centerX);
  Serial.print(','); Serial.println(centerY);
  sendSelection();
}

void sendRequest(Choice choice, const char *source) {
  if (choice == NONE) return;
  bool busy = (stage == WAITING || stage == ACKNOWLEDGED || stage == COMING);
  if (busy && (choice != SOS || activeChoice == SOS)) {
    Serial.println(F("ERR,BUSY"));
    return;
  }
  ++requestId;
  activeChoice = choice;
  activeSource = source;
  stage = WAITING;
  startBeeps(1, choice == SOS ? 650 : 420, 80); // confirmed send
  matrixDisplay(choiceShape(choice));
  Serial.print(F("REQ,")); Serial.print(requestId);
  Serial.print(','); Serial.print(choiceName(choice));
  Serial.print(','); Serial.println(source);
}

// Keep a selected direction until it moves inside EXIT_THRESHOLD.
// This prevents the decision rapidly toggling near ENTER_THRESHOLD.
Choice detectChoice(float dx, float dy) {
  float ax = dx < 0 ? -dx : dx;
  float ay = dy < 0 ? -dy : dy;
  if (candidate != NONE) {
    bool horizontal = (candidate == SOS || candidate == POSITION);
    if (horizontal && ax >= EXIT_THRESHOLD && ax >= ay * 0.95f) {
      bool left = JOY_LEFT_IS_LOW ? (dx < 0) : (dx > 0);
      if ((left && candidate == SOS) || (!left && candidate == POSITION)) return candidate;
    }
    if (!horizontal && ay >= EXIT_THRESHOLD && ay >= ax * 0.95f) {
      bool up = JOY_UP_IS_LOW ? (dy < 0) : (dy > 0);
      if ((up && candidate == WATER) || (!up && candidate == PAIN)) return candidate;
    }
  }
  if (ax >= ENTER_THRESHOLD && ax >= ay * 1.20f) {
    bool left = JOY_LEFT_IS_LOW ? (dx < 0) : (dx > 0);
    return left ? SOS : POSITION;
  }
  if (ay >= ENTER_THRESHOLD && ay >= ax * 1.20f) {
    bool up = JOY_UP_IS_LOW ? (dy < 0) : (dy > 0);
    return up ? WATER : PAIN;
  }
  return NONE;
}

void updateJoystick(unsigned long now) {
  int rx = analogRead(PIN_X);
  int ry = analogRead(PIN_Y);
  filteredX += EMA_ALPHA * ((float)rx - filteredX);
  filteredY += EMA_ALPHA * ((float)ry - filteredY);
  float dx = filteredX - centerX;
  float dy = filteredY - centerY;
  if (now - lastAdcReport >= 200) {
    lastAdcReport = now;
    Serial.print(F("ADC,")); Serial.print(rx);
    Serial.print(','); Serial.print(ry);
    Serial.print(','); Serial.print((int)filteredX);
    Serial.print(','); Serial.println((int)filteredY);
  }
  Choice next = detectChoice(dx, dy);

  if (next != candidate) {
    candidate = next;
    candidateStart = now;
    stableSince = now;
  }

  if (next == NONE) {
    if (neutralSince == 0) neutralSince = now;
    if (now - neutralSince >= REARM_MS) armed = true;
    if (currentChoice != NONE) {
      currentChoice = NONE;
      sendSelection();
    }
  } else {
    neutralSince = 0;
    if (now - stableSince >= STABLE_MS && currentChoice != next) {
      currentChoice = next;
      sendSelection();
    }
    if (armed && now - candidateStart >= HOLD_MS && now - stableSince >= STABLE_MS) {
      armed = false;  // exactly one call per hold, must return to center to re-arm
      sendRequest(next, "JOY");
    }
  }
  sendHoldProgress(now);
}

void updateSwitch(unsigned long now) {
  // SW is NOT needed for sending requests. Optional: center the stick,
  // then hold SW for 2 sec to calibrate the neutral ADC values again.
  bool pressed = (digitalRead(PIN_SW) == LOW);
  if (!pressed) {
    switchPressedSince = 0;
    recalibratedThisPress = false;
    lastSwitch = HIGH;
    return;
  }
  if (lastSwitch == HIGH) switchPressedSince = now;
  lastSwitch = LOW;
  if (!recalibratedThisPress && switchPressedSince != 0 &&
      now - switchPressedSince >= 2000 && candidate == NONE) {
    recalibratedThisPress = true;
    calibrateCenter();
  }
}

void updateTouch(unsigned long now) {
  if (!USE_TOUCH_MODULE) return; // D3 unconnected: do not read it.
  bool touch = (digitalRead(PIN_TOUCH) == HIGH); // common TTP223 mode
  if (touch != lastTouch) {
    lastTouch = touch;
    touchChanged = now;
  }
  if (now - touchChanged >= 50 && stableTouch != touch) {
    stableTouch = touch;
    touchPressStarted = touch ? now : 0;
    touchFired = false;
  }
  // Require 1.5 s sustained touch, exactly one call per press.
  if (stableTouch && !touchFired && touchPressStarted > 0 &&
      now - touchPressStarted >= HOLD_MS) {
    touchFired = true;
    sendRequest(HELP, "TOUCH");
  }
}

void processLine(char *line) {
  if (!strcmp(line, "HELLO")) {
    Serial.println(F("READY"));
    sendSync();
    sendSelection();
    return;
  }
  char *cmd = strtok(line, ",");
  char *ridText = strtok(NULL, ",");
  if (!cmd || !ridText) return;
  unsigned int rid = (unsigned int)atoi(ridText);
  if (rid != requestId || stage == IDLE) {
    Serial.println(F("ERR,STALE"));
    return;
  }
  if (!strcmp(cmd, "ACK") && stage == WAITING) stage = ACKNOWLEDGED;
  else if (!strcmp(cmd, "COMING") && stage == ACKNOWLEDGED) stage = COMING;
  else if (!strcmp(cmd, "DONE") && stage == COMING) stage = DONE;
  else {
    Serial.println(F("ERR,STAGE"));
    return;
  }
  sendState();
  if (stage == ACKNOWLEDGED) {
    startBeeps(2, 180, 120);
    matrixDisplay(6);
  } else if (stage == COMING) {
    startBeeps(2, 70, 100);
    matrixDisplay(7);
  } else if (stage == DONE) {
    startBeeps(3, 120, 95);
    matrixDisplay(8);
  }
}

void readSerial() {
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      commandBuf[commandLen] = 0;
      processLine(commandBuf);
      commandLen = 0;
    } else if (commandLen < sizeof(commandBuf) - 1) {
      commandBuf[commandLen++] = ch;
    } else {
      commandLen = 0;
    }
  }
}

void updateLedsAndBuzzer(unsigned long now) {
  bool blink = ((now / BLINK_MS) % 2UL) == 0UL;
  digitalWrite(PIN_WAIT, (stage == WAITING && blink) ? HIGH : LOW);
  digitalWrite(PIN_ACK, stage == ACKNOWLEDGED ? HIGH : LOW);
  digitalWrite(PIN_GREEN, ((stage == COMING && blink) || stage == DONE) ? HIGH : LOW);
  updateBeeps(now);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_SW, INPUT_PULLUP);
  if (USE_TOUCH_MODULE) pinMode(PIN_TOUCH, INPUT);
  pinMode(PIN_WAIT, OUTPUT);
  pinMode(PIN_ACK, OUTPUT);
  pinMode(PIN_GREEN, OUTPUT);
  pinMode(PIN_BUZZ, OUTPUT);
  digitalWrite(PIN_BUZZ, LOW);
  matrixInit();
  delay(100);
  calibrateCenter();  // Joystick MUST be centered during startup
  Serial.println(F("READY"));
  sendSync();
}

void loop() {
  unsigned long now = millis();
  readSerial();
  if (now - lastSample >= SAMPLE_MS) {
    lastSample = now;
    updateJoystick(now);
  }
  updateSwitch(now);
  updateTouch(now);
  updateLedsAndBuzzer(now);
  if (now - lastPing >= PING_MS) {
    lastPing = now;
    Serial.print(F("PING,")); Serial.print(requestId);
    Serial.print(','); Serial.println(stageName(stage));
  }
}
