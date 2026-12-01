# Hardware Wiring Guide — Arduino UNO

> **Academic Safety Disclaimer:** This hardware setup is for **academic demonstration only**. The DC geared motor represents a vehicle wheel on a benchtop prototype. Never connect this prototype to an actual vehicle.

---

## 1. Bill of Materials

- 1x Arduino UNO (with USB cable)
- 1x 1-Channel 5V Relay Module (optocoupler-isolated recommended)
- 1x DC Geared Motor (6V–12V)
- 1x External DC Motor Power Supply (e.g., 6V–12V battery pack or benchtop PSU)
- 1x Green LED (5mm) + 1x 220 Ω resistor
- 1x Red LED (5mm) + 1x 220 Ω resistor
- 1x Active 5V Piezo Buzzer
- 1x Breadboard & Jumper Wires

---

## 2. Arduino UNO Pin Mapping

| Arduino Pin | Component | Notes |
|---|---|---|
| `D5` | Green LED (+) | Through 220 Ω current-limiting resistor to GND |
| `D6` | Red LED (+) | Through 220 Ω current-limiting resistor to GND |
| `D7` | Relay Module `IN` | Active HIGH (`HIGH` = Relay ON / Motor runs) |
| `D8` | Buzzer (+) | Negative pin to GND |
| `5V` | Relay `VCC` | Powers relay coil/logic |
| `GND` | Common Ground | Shared with LEDs, Buzzer, and Relay `GND` |

---

## 3. Step-by-Step Wiring Instructions

### A. LEDs & Buzzer (on Breadboard)
1. Connect Arduino `GND` to the breadboard's negative (`-`) rail.
2. **Green LED:** Connect `D5` → 220 Ω resistor → Green LED anode (long leg). Connect cathode (short leg) to the `GND` rail.
3. **Red LED:** Connect `D6` → 220 Ω resistor → Red LED anode (long leg). Connect cathode (short leg) to the `GND` rail.
4. **Buzzer:** Connect `D8` → Buzzer `+` pin. Connect Buzzer `-` pin to the `GND` rail.

### B. Relay Module & DC Motor (External Power)
> **CRITICAL SAFETY RULE:** **NEVER** power the DC motor directly from an Arduino GPIO pin or the Arduino `5V` pin. Motor inductive spikes and current draw can permanently damage the microcontroller or laptop USB port.

1. **Control Side:**
   - Relay `VCC` → Arduino `5V`
   - Relay `GND` → Breadboard `GND` rail
   - Relay `IN` → Arduino `D7`
2. **Load Side (Isolated):**
   - External Power Supply `+` → Relay `COM` (Common) terminal
   - Relay `NO` (Normally Open) terminal → DC Motor `+` lead
   - DC Motor `-` lead → External Power Supply `-` (GND)
   - *(Note: Ensure relay module contact rating exceeds your motor stall current, typically 10A @ 30V DC on standard 5V relay boards.)*

---

## 4. Text-Based Circuit Diagram

```
[Laptop USB] ---> [Arduino UNO]
                     |-- D5 ---> [220Ω] ---> [Green LED] ---> GND
                     |-- D6 ---> [220Ω] ---> [Red LED]   ---> GND
                     |-- D8 ---------------> [Buzzer]    ---> GND
                     |-- 5V ---------------> [Relay VCC]
                     |-- GND --------------> [Relay GND]
                     |-- D7 ---------------> [Relay IN]

[External 6-12V PSU +] ---> [Relay COM]
[Relay NO] ---------------> [DC Motor +]
[DC Motor -] -------------> [External PSU -]
```

---

## 5. Hardware State Mapping

| Driver State | Relay / Motor | Green LED | Red LED | Buzzer |
|---|---|---|---|---|
| `SAFE` | ON (`HIGH`) | Steady ON | OFF | OFF |
| `NEEDS_ATTENTION` | ON (`HIGH`) | Blinking (300ms) | Blinking (300ms) | ON |
| `SEVERE_DROWSINESS` | OFF (`LOW`) | OFF | Blinking (300ms) | ON |
