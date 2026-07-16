
"""
thumbs_track.py

Toggles face tracking on/off using a thumbs-up gesture:
 - First thumbs-up by someone -> start tracking that person's face.
 - Same person's thumbs-up again -> stop tracking.

Sends "pitch,yaw\n" commands over serial to Arduino.
"""

import cv2
import time
import numpy as np
import serial
import argparse
import mediapipe as mp
import imutils
from math import hypot

# ----------------- CONFIG -----------------
DEFAULT_SERIAL_PORT = "COM3"   # change to your port, e.g. /dev/ttyUSB0
BAUDRATE = 9600

CAMERA_IDX = 0
FRAME_WIDTH = 640
FRAME_HEIGHT = 480

# Servo mapping / center
CENTER_PITCH = 90
CENTER_YAW = 90

# How many degrees the head can swing for full-frame offset
MAX_YAW_RANGE_DEG = 45.0
MAX_PITCH_RANGE_DEG = 30.0

# Gains & smoothing
Kp_yaw = 0.7
Kp_pitch = 0.6
SMOOTHING_ALPHA = 0.5
MAX_ANGLE_STEP = 2          # degrees per loop (smoothness)
DEADZONE_PIXELS = 15

MIN_SERIAL_INTERVAL = 0.03

# Matching threshold (hand -> face)
HAND_FACE_MAX_DIST = 200    # pixels (max distance to consider a hand belongs to a face)
SAME_PERSON_DIST = 80       # pixels to consider a thumbs-up from same person (toggle off)

# MediaPipe config
MP_MIN_DETECTION_CONF = 0.5
MP_MIN_TRACKING_CONF = 0.5
# ------------------------------------------

mp_face = mp.solutions.face_detection
mp_hands = mp.solutions.hands
mp_drawing = mp.solutions.drawing_utils

def clamp(a, lo, hi):
    return max(lo, min(hi, a))

def map_offset_to_angle(offset_px, max_px, max_deg):
    return (offset_px / max_px) * max_deg

def send_serial_angle(ser, pitch, yaw):
    cmd = f"{int(round(pitch))},{int(round(yaw))}\n"
    ser.write(cmd.encode('utf-8'))

def hand_center_from_landmarks(landmarks, w, h):
    xs = [lm.x * w for lm in landmarks]
    ys = [lm.y * h for lm in landmarks]
    return (int(sum(xs)/len(xs)), int(sum(ys)/len(ys)))

def is_thumb_up(landmarks, w, h):
    """
    Heuristic for thumbs-up:
     - Thumb tip (4) is above (smaller y) than its IP/MCP joints (3,2).
     - Other fingers (index/middle/ring/pinky) are folded: tip y > pip y.
    landmarks are Mediapipe normalized landmarks with .x,.y
    """
    # indices: thumb_tip=4, thumb_ip=3, thumb_mcp=2
    # finger tips: index=8, middle=12, ring=16, pinky=20
    def y(i): return landmarks[i].y * h
    # Thumb upwards
    thumb_up = (y(4) < y(3)) and (y(4) < y(2))
    # Other fingers folded (tip lower than pip)
    folded = True
    for tip_idx, pip_idx in ((8,6),(12,10),(16,14),(20,18)):
        if y(tip_idx) < y(pip_idx) - 5:  # tip significantly above pip -> finger extended
            folded = False
            break
    return thumb_up and folded

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", default=DEFAULT_SERIAL_PORT)
    ap.add_argument("--baud", type=int, default=BAUDRATE)
    ap.add_argument("--camera", type=int, default=CAMERA_IDX)
    args = ap.parse_args()

    try:
        ser = serial.Serial(args.serial, args.baud, timeout=1)
        time.sleep(2.0)  # wait for Arduino reset
        print(f"[INFO] Opened serial {args.serial} @ {args.baud}")
    except Exception as e:
        print("[ERROR] Could not open serial port:", e)
        print("If you don't need Arduino connection now, set --serial to 'none' to run detection UI only.")
        ser = None

    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
    time.sleep(0.3)

    face_detector = mp_face.FaceDetection(model_selection=0, min_detection_confidence=MP_MIN_DETECTION_CONF)
    hands_detector = mp_hands.Hands(static_image_mode=False,
                                    max_num_hands=2,
                                    min_detection_confidence=MP_MIN_DETECTION_CONF,
                                    min_tracking_confidence=MP_MIN_TRACKING_CONF)

    frame_w = FRAME_WIDTH
    frame_h = FRAME_HEIGHT
    max_px_x = frame_w / 2.0
    max_px_y = frame_h / 2.0

    current_pitch = float(CENTER_PITCH)
    current_yaw = float(CENTER_YAW)
    target_pitch = current_pitch
    target_yaw = current_yaw

    tracking_active = False
    tracked_face_center = None   # (x,y) of the person being tracked
    last_sent = 0.0

    print("[INFO] Starting. Press 'q' to quit, 'r' to recenter, 't' to force toggle tracking off.")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("[WARN] No frame — exiting.")
            break
        frame = imutils.resize(frame, width=frame_w)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # detect faces
        face_results = face_detector.process(rgb)

        faces = []  # list of dicts: {box:(x1,y1,x2,y2), center:(cx,cy), score}
        if face_results.detections:
            for det in face_results.detections:
                bbox = det.location_data.relative_bounding_box
                x1 = int(bbox.xmin * frame_w)
                y1 = int(bbox.ymin * frame_h)
                w = int(bbox.width * frame_w)
                h = int(bbox.height * frame_h)
                x2 = x1 + w
                y2 = y1 + h
                cx = x1 + w/2
                cy = y1 + h/2
                faces.append({"box":(x1,y1,x2,y2),"center":(int(cx),int(cy)),"score":det.score[0] if det.score else 0.0})

        # detect hands
        hands_results = hands_detector.process(rgb)
        hands = []  # list of dicts: {landmarks, center, thumb_up boolean}
        if hands_results.multi_hand_landmarks:
            for hand_landmarks in hands_results.multi_hand_landmarks:
                cx, cy = hand_center_from_landmarks(hand_landmarks.landmark, frame_w, frame_h)
                thumbs = is_thumb_up(hand_landmarks.landmark, frame_w, frame_h)
                hands.append({"lm": hand_landmarks.landmark, "center":(cx,cy), "thumbs":thumbs})
                # draw hand for debug
                mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)

        # --- Gesture handling: thumbs-up toggles tracking ---
        # For each detected hand that is thumbs-up, try to associate to nearest face
        for hinfo in hands:
            if not hinfo["thumbs"]:
                continue
            hx, hy = hinfo["center"]
            # find nearest face
            best_face = None
            best_dist = 1e9
            for fi in faces:
                fx, fy = fi["center"]
                d = hypot(hx - fx, hy - fy)
                if d < best_dist:
                    best_dist = d
                    best_face = fi
            if best_face and best_dist < HAND_FACE_MAX_DIST:
                fcx, fcy = best_face["center"]
                # If not currently tracking -> start tracking this face
                if not tracking_active:
                    tracked_face_center = (fcx, fcy)
                    tracking_active = True
                    print(f"[INFO] Thumbs-up detected -> START TRACKING face at {tracked_face_center}")
                    # small visual cue (we'll draw later)
                    # avoid processing multiple thumbs-ups this frame
                    break
                else:
                    # If tracking active, check if this thumbs-up came from same person (close to tracked_face_center)
                    if tracked_face_center is not None:
                        dist_to_tracked = hypot(fcx - tracked_face_center[0], fcy - tracked_face_center[1])
                        if dist_to_tracked < SAME_PERSON_DIST:
                            # toggle off
                            tracking_active = False
                            print("[INFO] Thumbs-up by tracked person -> STOP TRACKING")
                            tracked_face_center = None
                            break
                        else:
                            # thumbs-up from different person -> switch tracking to them
                            tracked_face_center = (fcx, fcy)
                            print(f"[INFO] Thumbs-up from different person -> SWITCH TRACK to {tracked_face_center}")
                            break
        # --- End gesture handling ---

        # Determine which face to track (if tracking_active)
        track_face_box = None
        if tracking_active and faces:
            # find the face whose center is closest to tracked_face_center
            if tracked_face_center is None:
                # no stored tracked center, pick largest face
                faces_sorted = sorted(faces, key=lambda f: (f["score"], (f["box"][2]-f["box"][0])*(f["box"][3]-f["box"][1])), reverse=True)
                track_face_box = faces_sorted[0]["box"]
                tracked_face_center = faces_sorted[0]["center"]
            else:
                best_face = None
                best_dist = 1e9
                for fi in faces:
                    fx, fy = fi["center"]
                    d = hypot(fx - tracked_face_center[0], fy - tracked_face_center[1])
                    if d < best_dist:
                        best_dist = d
                        best_face = fi
                # if best_dist reasonable, follow it; otherwise if face lost, we keep trying
                if best_face and best_dist < 200:
                    track_face_box = best_face["box"]
                    tracked_face_center = best_face["center"]
                else:
                    # no matching face found this frame: don't update tracked_face_center (keep last)
                    track_face_box = None

        # If tracking, compute offset -> angles and send to Arduino
        if tracking_active and track_face_box is not None:
            x1,y1,x2,y2 = track_face_box
            face_cx = (x1+x2)/2.0
            face_cy = (y1+y2)/2.0

            frame_cx = frame_w / 2.0
            frame_cy = frame_h / 2.0
            offset_x = face_cx - frame_cx   # positive -> face is to the right
            offset_y = face_cy - frame_cy   # positive -> face is downwards

            # deadzone
            if abs(offset_x) < DEADZONE_PIXELS: offset_x = 0.0
            if abs(offset_y) < DEADZONE_PIXELS: offset_y = 0.0

            yaw_deg_offset = map_offset_to_angle(offset_x, max_px_x, MAX_YAW_RANGE_DEG)
            pitch_deg_offset = map_offset_to_angle(offset_y, max_px_y, MAX_PITCH_RANGE_DEG)

            # apply gains (invert yaw sign if needed for your geometry)
            yaw_change = yaw_deg_offset * Kp_yaw
            pitch_change = pitch_deg_offset * Kp_pitch

            target_yaw = CENTER_YAW + (-1.0 * yaw_change)   # invert so face right => yaw increases (adjust if needed)
            target_pitch = CENTER_PITCH + pitch_change     # adjust sign depending on mounting

            # smoothing (exponential)
            target_yaw = SMOOTHING_ALPHA * target_yaw + (1 - SMOOTHING_ALPHA) * current_yaw
            target_pitch = SMOOTHING_ALPHA * target_pitch + (1 - SMOOTHING_ALPHA) * current_pitch

            # limit per-loop change
            dy = target_yaw - current_yaw
            dp = target_pitch - current_pitch
            if abs(dy) > MAX_ANGLE_STEP: dy = np.sign(dy) * MAX_ANGLE_STEP
            if abs(dp) > MAX_ANGLE_STEP: dp = np.sign(dp) * MAX_ANGLE_STEP

            current_yaw = clamp(current_yaw + dy, 0, 180)
            current_pitch = clamp(current_pitch + dp, 0, 180)

            now = time.time()
            if ser and (now - last_sent) > MIN_SERIAL_INTERVAL:
                send_serial_angle(ser, current_pitch, current_yaw)
                last_sent = now

            # draw tracked box
            cv2.rectangle(frame, (int(x1),int(y1)), (int(x2),int(y2)), (0,255,0), 2)
            cv2.circle(frame, (int(face_cx), int(face_cy)), 4, (0,255,0), -1)
            cv2.putText(frame, f"TRACKING P:{int(current_pitch)} Y:{int(current_yaw)}", (10,30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)
        else:
            # not tracking: draw all faces normally
            for fi in faces:
                (x1,y1,x2,y2) = fi["box"]
                cv2.rectangle(frame, (x1,y1), (x2,y2), (255,0,0), 2)
                cx,cy = fi["center"]
                cv2.circle(frame, (cx,cy), 3, (255,0,0), -1)
            cv2.putText(frame, "NOT TRACKING (show thumbs-up to start)", (10,30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,0,255), 2)

        # Draw hands and thumbs-up markers
        for hinfo in hands:
            hx,hy = hinfo["center"]
            color = (0,255,0) if hinfo["thumbs"] else (0,150,255)
            cv2.circle(frame, (hx,hy), 6, color, -1)
            if hinfo["thumbs"]:
                cv2.putText(frame, "THUMBS-UP", (hx+8, hy), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        # show frame
        cv2.imshow("Thumbs-Trigger Face Tracker", frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('r'):
            # recenter immediately
            current_pitch = CENTER_PITCH
            current_yaw = CENTER_YAW
            if ser:
                send_serial_angle(ser, current_pitch, current_yaw)
        elif key == ord('t'):
            # toggle off
            tracking_active = False
            tracked_face_center = None
            print("[INFO] Forced stop tracking (t pressed).")

    # cleanup
    cap.release()
    cv2.destroyAllWindows()
    if ser:
        ser.close()
    face_detector.close()
    hands_detector.close()

if __name__ == "__main__":
    main()
