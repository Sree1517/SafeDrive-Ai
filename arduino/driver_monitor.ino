/*
 * Driver Drowsiness Detection & Safety Monitoring System
 * Arduino UNO Firmware
 *
 * Receives drowsiness state commands over serial from the Python backend
 * and controls hardware outputs (relay/motor, LEDs, buzzer) accordingly.
 *
 * Serial Protocol (9600 baud):
 *   Receive: SET_STATE:SAFE | SET_STATE:ATTENTION | SET_STATE:CRITICAL | PING | STOP
 *   Send:    ACK:SAFE | ACK:ATTENTION | ACK:CRITICAL | ACK:PING | ERR:<message>
 *
 * Hardware Behavior:
 *   State      | Relay/Motor | Green LED | Red LED  | Buzzer
 *   -----------|-------------|-----------|----------|-------
 *   SAFE       | ON  (HIGH)  | Steady ON | OFF      | OFF
 *   ATTENTION  | ON  (HIGH)  | Blinking  | Blinking | ON
 *   CRITICAL   | OFF (LOW)   | OFF       | Blinking | ON
 *
 * Author: SafeDriveAI Project
 * License: MIT
 */

// ──────────────────────────── Pin Definitions ────────────────────────────
const int RELAY_PIN     = 7;   // Relay module IN pin → controls DC motor
const int GREEN_LED_PIN = 5;   // Green LED (with 220Ω resistor)
const int RED_LED_PIN   = 6;   // Red LED   (with 220Ω resistor)
const int BUZZER_PIN    = 8;   // Active buzzer

// Most 5V Arduino relay modules are active-LOW (LOW = ON, HIGH = OFF).
// Set to false only if your relay module turns ON with HIGH.
const bool RELAY_ACTIVE_LOW = true;

// ──────────────────────────── Timing Constants ───────────────────────────
const unsigned long BLINK_INTERVAL = 300;  // LED blink interval in ms

// ──────────────────────────── State Definitions ──────────────────────────
enum SystemState {
  STATE_IDLE,       // Initial state – all outputs OFF until first command
  STATE_SAFE,       // Driver is alert
  STATE_ATTENTION,  // Driver needs attention (moderate drowsiness)
  STATE_CRITICAL    // Severe drowsiness – stop the motor
};

// ──────────────────────────── Global Variables ───────────────────────────
SystemState currentState = STATE_IDLE;   // Start idle until first command

String serialBuffer = "";                // Accumulates incoming serial chars
const int MAX_BUFFER_LEN = 64;           // Guard against buffer overflow

unsigned long previousBlinkMillis = 0;   // Tracks last blink toggle time
bool blinkOn = false;                    // Current blink toggle state

// ──────────────────────────── Setup ──────────────────────────────────────
void setup() {
  // Configure pin modes
  pinMode(RELAY_PIN,     OUTPUT);
  pinMode(GREEN_LED_PIN, OUTPUT);
  pinMode(RED_LED_PIN,   OUTPUT);
  pinMode(BUZZER_PIN,    OUTPUT);

  // Ensure all outputs are OFF at startup (IDLE state)
  setAllOff();

  // Begin serial communication at 9600 baud
  Serial.begin(9600);
  Serial.println("READY");  // Signal to backend that Arduino is online
}

// ──────────────────────────── Main Loop ──────────────────────────────────
void loop() {
  // 1. Read and process any incoming serial data
  readSerial();

  // 2. Update hardware outputs based on current state
  updateOutputs();
}

// ──────────────────────────── Serial Reading ─────────────────────────────
/**
 * Reads available serial bytes one at a time and accumulates them into
 * serialBuffer. When a newline ('\n') or carriage-return ('\r') is
 * received the complete command is processed.
 */
void readSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();

    if (c == '\n' || c == '\r') {
      // Ignore empty lines
      if (serialBuffer.length() > 0) {
        processCommand(serialBuffer);
        serialBuffer = "";
      }
    } else {
      // Append character, guarding against excessively long input
      if (serialBuffer.length() < MAX_BUFFER_LEN) {
        serialBuffer += c;
      } else {
        // Buffer overflow – discard and report error
        Serial.println("ERR:BUFFER_OVERFLOW");
        serialBuffer = "";
      }
    }
  }
}

// ──────────────────────────── Command Processing ─────────────────────────
/**
 * Parses and executes a command string.
 * Valid commands:
 *   SET_STATE:SAFE      → transition to SAFE state
 *   SET_STATE:ATTENTION  → transition to ATTENTION state
 *   SET_STATE:CRITICAL   → transition to CRITICAL state
 *   PING                 → health-check, respond ACK:PING
 *   STOP                 → turn everything OFF (back to IDLE)
 */
void processCommand(String cmd) {
  cmd.trim();  // Remove any stray whitespace

  if (cmd == "SET_STATE:SAFE") {
    transitionTo(STATE_SAFE);
    Serial.println("ACK:SAFE");
  }
  else if (cmd == "SET_STATE:ATTENTION") {
    transitionTo(STATE_ATTENTION);
    Serial.println("ACK:ATTENTION");
  }
  else if (cmd == "SET_STATE:CRITICAL") {
    transitionTo(STATE_CRITICAL);
    Serial.println("ACK:CRITICAL");
  }
  else if (cmd == "PING") {
    Serial.println("ACK:PING");
  }
  else if (cmd == "STOP") {
    transitionTo(STATE_IDLE);
    Serial.println("ACK:STOP");
  }
  else {
    // Unknown command – report error
    Serial.print("ERR:UNKNOWN_CMD:");
    Serial.println(cmd);
  }
}

// ──────────────────────────── State Transitions ──────────────────────────
/**
 * Cleanly transitions to a new state.
 * Resets blink timer so the new state starts with a fresh blink cycle.
 */
void transitionTo(SystemState newState) {
  if (newState == currentState) {
    return;  // Repeated identical command: keep existing blink cycle intact
  }

  blinkOn = true;
  previousBlinkMillis = millis();
  currentState = newState;

  // Immediately apply static and initial blink outputs for the new state
  applyStaticOutputs();
}

// ──────────────────────────── Output Control ─────────────────────────────
/**
 * Sets static (non-blinking) outputs for the current state.
 * Called once on transition so that relay, buzzer, and steady LEDs
 * respond instantly.
 */
void applyStaticOutputs() {
  switch (currentState) {
    case STATE_IDLE:
      setAllOff();
      break;

    case STATE_SAFE:
      setRelay(true);                      // Motor ON
      digitalWrite(GREEN_LED_PIN, HIGH);   // Green steady ON
      digitalWrite(RED_LED_PIN,   LOW);    // Red OFF
      digitalWrite(BUZZER_PIN,    LOW);    // Buzzer OFF
      break;

    case STATE_ATTENTION:
      setRelay(true);                      // Motor ON
      digitalWrite(GREEN_LED_PIN, HIGH);   // Both LEDs start ON together in sync
      digitalWrite(RED_LED_PIN,   HIGH);
      digitalWrite(BUZZER_PIN,    HIGH);   // Buzzer ON
      break;

    case STATE_CRITICAL:
      setRelay(false);                     // Motor OFF (safety!)
      digitalWrite(GREEN_LED_PIN, LOW);    // Green OFF
      digitalWrite(RED_LED_PIN,   HIGH);   // Red starts ON immediately for blink
      digitalWrite(BUZZER_PIN,    HIGH);   // Buzzer ON
      break;
  }
}

/**
 * Called every loop iteration. Handles non-blocking LED blinking
 * for ATTENTION and CRITICAL states using millis().
 */
void updateOutputs() {
  unsigned long currentMillis = millis();

  switch (currentState) {
    case STATE_IDLE:
      // Everything stays OFF – nothing to do
      break;

    case STATE_SAFE:
      // All outputs are static – set once in applyStaticOutputs()
      // Green LED stays steady ON, others OFF
      break;

    case STATE_ATTENTION:
      // Green and Red LEDs blink together at BLINK_INTERVAL
      if (currentMillis - previousBlinkMillis >= BLINK_INTERVAL) {
        previousBlinkMillis = currentMillis;
        blinkOn = !blinkOn;
        digitalWrite(GREEN_LED_PIN, blinkOn ? HIGH : LOW);
        digitalWrite(RED_LED_PIN,   blinkOn ? HIGH : LOW);
      }
      break;

    case STATE_CRITICAL:
      // Only Red LED blinks; Green stays OFF
      if (currentMillis - previousBlinkMillis >= BLINK_INTERVAL) {
        previousBlinkMillis = currentMillis;
        blinkOn = !blinkOn;
        digitalWrite(RED_LED_PIN, blinkOn ? HIGH : LOW);
      }
      break;
  }
}

// ──────────────────────────── Helper Functions ───────────────────────────
/**
 * Turns all outputs OFF. Used for IDLE/STOP state and initial setup.
 */
void setRelay(bool on) {
  if (RELAY_ACTIVE_LOW) {
    digitalWrite(RELAY_PIN, on ? LOW : HIGH);
  } else {
    digitalWrite(RELAY_PIN, on ? HIGH : LOW);
  }
}

void setAllOff() {
  setRelay(false);
  digitalWrite(GREEN_LED_PIN, LOW);
  digitalWrite(RED_LED_PIN,   LOW);
  digitalWrite(BUZZER_PIN,    LOW);
}
