# Servo Motor Face Tracker (OpenCV + MediaPipe + Arduino)

A pan tilt camera rig that tracks a person's face using computer vision and moves
two servo motors (yaw and pitch) via serial communication with an Arduino.
Tracking is toggled on/off with a **thumbs-up gesture**.

## How It Works

1. A webcam feed is processed on the PC using **MediaPipe** for face detection and hand-landmark detection.
2. Showing a **thumbs-up** gesture starts tracking the nearest face to that hand.
   - Thumbs-up again from the same person stops tracking.
   - Thumbs-up from a different person switches tracking to them.
3. Once tracking is active, the script computes how far the tracked face is from the center of the frame (in pixels) and converts that offset into **pitch** (up/down) and **yaw** (left/right) servo angles.
4. These angles are smoothed and rate-limited, then sent to the Arduino over serial as text commands (`pitch,yaw\n`).
5. The Arduino sketch parses the incoming commands and moves the two servos smoothly, step by step, to the target angles.

## Hardware

| Component | Notes |
|---|---|
| Arduino (Uno/Nano/etc.) | Runs `servo_motor.ino` |
| 2x Servo motors | One for pitch (up/down), one for yaw (left/right) |
| 2S LiPo battery | 7.4 V, 2200–5000 mAh, ≥25C rating |
| DC-DC step-down (buck) converter | Set to 6.0 V output, rated ≥8 A |
| Webcam | For face/hand detection on the PC |

### Wiring

```
Battery (7.4V) --> Buck Converter (set to 6.0V) --> Servo power + Arduino
                                                       (shared GND)
```

- **Servos** are powered from the buck converter's 6.0 V output, not directly from the battery.
- **Arduino** can be powered from the converter's 5–6 V rail *only if* the converter is stable and rated for it; otherwise power the Arduino separately via USB or its own regulator, to avoid brownouts when the servos draw current.
- **All grounds (battery, converter, servos, Arduino) must be common/shared.**
- Servo signal pins:
  - Pitch servo → Arduino pin **D9**
  - Yaw servo → Arduino pin **D10**

> ⚠️ Servos can draw sudden current spikes when moving under load. Undersized power or a shared 5V-USB-only supply can cause the Arduino to brown out/reset — this is why a separate buck converter for the servos is recommended.

## Software Requirements

### PC side (Python)
- Python 3.8+
- Install dependencies:
  ```bash
  pip install opencv-python mediapipe imutils numpy pyserial
  ```

### Arduino side
- Arduino IDE with the built-in `Servo` library (no extra install needed).

## Files

| File | Description |
|---|---|
| `servo_motor.ino` | Arduino sketch — listens on serial for angle commands and drives the pitch/yaw servos with smooth, step-wise motion. |
| `servo + face detction.py` | Python script — detects faces and hand gestures via webcam, computes tracking angles, and streams them to the Arduino over serial. |
| `notes.txt` | Hardware notes: battery, converter, and wiring reference; yaw/pitch axis definitions. |

## Setup & Usage

1. **Flash the Arduino**
   - Open `servo_motor.ino` in the Arduino IDE.
   - Select your board and port, then upload.
   - Wire the servos to pins D9 (pitch) and D10 (yaw) as described above.

2. **Wire the power system**
   - Battery → buck converter (set to 6.0 V) → servos + Arduino (common ground), as described above.

3. **Find your serial port**
   - Windows: something like `COM3`
   - macOS/Linux: something like `/dev/ttyUSB0` or `/dev/cu.usbmodemXXXX`

4. **Run the Python tracker**
   ```bash
   python "servo + face detction.py" --serial COM3 --baud 9600 --camera 0
   ```
   - Use `--serial none` to run the vision UI only, without sending data to the Arduino.

5. **Controls (in the OpenCV window)**
   - 👍 **Thumbs-up** — start tracking the nearest face; thumbs-up again to stop.
   - **`r`** — recenter both servos to 90°.
   - **`t`** — force-stop tracking.
   - **`q`** — quit the program.

## Serial Command Protocol

The Arduino accepts plain text lines over serial (9600 baud), terminated with `\n`:

| Command | Effect |
|---|---|
| `<angle>` | Set pitch only (e.g. `45`) |
| `y<angle>` | Set yaw only (e.g. `y135`) |
| `<pitch>,<yaw>` | Set both (e.g. `45,135`) — used by the Python script |
| `r` or `c` | Recenter both servos to 90° |

Angles must be within **0–180**. The Arduino moves servos gradually (`stepSize`/`stepDelay` in the sketch) to avoid jerky motion.

## Tuning Parameters

In `servo + face detction.py`:
- `Kp_yaw`, `Kp_pitch` — proportional gain for how aggressively the servo reacts to face offset.
- `SMOOTHING_ALPHA` — exponential smoothing factor for angle changes.
- `MAX_ANGLE_STEP` — max degrees moved per loop iteration (limits jerkiness).
- `DEADZONE_PIXELS` — ignore small offsets near the frame center to reduce jitter.
- `MAX_YAW_RANGE_DEG`, `MAX_PITCH_RANGE_DEG` — how many degrees of servo swing correspond to a full-frame offset.

In `servo_motor.ino`:
- `stepDelay`, `stepSize` — control how smooth/fast servo motion is on the Arduino side.

## Notes / Definitions

- **Yaw** — left-right rotation.
- **Pitch** — up-down rotation.

## Troubleshooting

- **Servo jitters or Arduino resets when moving** — check power wiring; servos should not be powered from the same 5V pin used to power the Arduino from USB.
- **No serial connection** — verify the correct port name and that no other program (e.g. Arduino Serial Monitor) is holding the port open.
- **Face tracked but no movement** — confirm the Arduino sketch is uploaded and the correct serial port/baud rate is passed to the Python script.
- **Thumbs-up not detected reliably** — ensure good lighting and that your hand is fully visible in frame; adjust `MP_MIN_DETECTION_CONF` if needed.
