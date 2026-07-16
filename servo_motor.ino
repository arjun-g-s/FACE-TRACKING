#include <Servo.h>

Servo servoPitch;  // Up/down servo (D9)
Servo servoYaw;    // Left/right servo (D10)

int pitchAngle = 90; // current position (center)
int yawAngle   = 90;

int stepDelay = 20;  // ms delay between small steps (increase -> slower)
int stepSize  = 1;   // degrees per step (increase -> larger jumps)

void setup() {
  servoPitch.attach(9);
  servoYaw.attach(10);
  servoPitch.write(pitchAngle);
  servoYaw.write(yawAngle);

  Serial.begin(9600);
  Serial.println("Serial-angle control ready.");
  Serial.println("Commands:");
  Serial.println("  <angle>        -> set pitch to <angle> (e.g. 45)");
  Serial.println("  y<angle>       -> set yaw to <angle> (e.g. y135)");
  Serial.println("  <pitch>,<yaw>  -> set both (e.g. 45,135)");
  Serial.println("  r    or c      -> center both to 90");
  Serial.println("Angles must be 0..180. Example: 30,120");
  Serial.println();
}

void smoothMove(Servo &servo, int &currentAngle, int targetAngle) {
  targetAngle = constrain(targetAngle, 0, 180);
  if (currentAngle == targetAngle) return;

  int direction = (targetAngle > currentAngle) ? 1 : -1;
  while (currentAngle != targetAngle) {
    // move by stepSize but don't overshoot target
    int step = direction * stepSize;
    if (abs(targetAngle - currentAngle) < abs(step)) {
      currentAngle = targetAngle;
    } else {
      currentAngle += step;
    }
    servo.write(currentAngle);
    delay(stepDelay);
  }
}

bool parseIntFromString(const String &s, int &outVal) {
  // trim and attempt to parse integer, returns true on success
  String t = s;
  t.trim();
  if (t.length() == 0) return false;
  bool neg = false;
  int i = 0;
  if (t.charAt(0) == '+' || t.charAt(0) == '-') {
    if (t.charAt(0) == '-') neg = true;
    i = 1;
  }
  long val = 0;
  bool any = false;
  for (; i < t.length(); ++i) {
    char c = t.charAt(i);
    if (c >= '0' && c <= '9') {
      any = true;
      val = val * 10 + (c - '0');
      if (val > 10000) break; // safety cap
    } else {
      return false;
    }
  }
  if (!any) return false;
  if (neg) val = -val;
  outVal = (int)val;
  return true;
}

void loop() {
  if (Serial.available() > 0) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) return;

    // convert to lowercase for command letters
    String low = line;
    low.toLowerCase();

    int targetPitch = pitchAngle;
    int targetYaw   = yawAngle;
    bool haveTargetPitch = false;
    bool haveTargetYaw = false;

    if (low == "r" || low == "c") {
      targetPitch = 90;
      targetYaw = 90;
      haveTargetPitch = haveTargetYaw = true;
    } else if (low.indexOf(',') >= 0) {
      // parse "pitch,yaw"
      int comma = low.indexOf(',');
      String sPitch = low.substring(0, comma);
      String sYaw   = low.substring(comma + 1);
      int p,v;
      if (parseIntFromString(sPitch, p)) {
        targetPitch = constrain(p, 0, 180);
        haveTargetPitch = true;
      }
      if (parseIntFromString(sYaw, v)) {
        targetYaw = constrain(v, 0, 180);
        haveTargetYaw = true;
      }
    } else if (low.charAt(0) == 'y') {
      // yaw only: y<angle>
      String s = low.substring(1);
      int v;
      if (parseIntFromString(s, v)) {
        targetYaw = constrain(v, 0, 180);
        haveTargetYaw = true;
      }
    } else {
      // assume pitch only if plain number
      int v;
      if (parseIntFromString(low, v)) {
        targetPitch = constrain(v, 0, 180);
        haveTargetPitch = true;
      }
    }

    // If nothing parsed, inform user
    if (!haveTargetPitch && !haveTargetYaw) {
      Serial.print("Invalid command: '");
      Serial.print(line);
      Serial.println("'  -- see command examples.");
      return;
    }

    // move smoothly: if both changed, we alternate small steps for both
    // but to keep it simple we move pitch then yaw (both smoothed)
    if (haveTargetPitch) smoothMove(servoPitch, pitchAngle, targetPitch);
    if (haveTargetYaw)   smoothMove(servoYaw,   yawAngle,   targetYaw);

    Serial.print("Done. Pitch=");
    Serial.print(pitchAngle);
    Serial.print("  Yaw=");
    Serial.println(yawAngle);
  }
}
