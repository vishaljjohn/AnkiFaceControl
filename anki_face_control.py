#!/usr/bin/env python3
"""
Anki Face Controller (macOS / webcam)

Controls:
- Move head LEFT  -> press "1"
- Move head RIGHT -> press "space"  (with its own, longer cooldown)
- Move head UP    -> scroll UP (adaptive speed, smoother)
- Move head DOWN  -> scroll DOWN (adaptive speed, smoother)
- Mouth OPEN (hold) -> press "u"

Keys:
- c : calibrate neutral head position (recommended)
- d : toggle debug overlay
- q : quit
"""

import time
from collections import deque

import cv2
import mediapipe as mp
import pyautogui


# -------------------- USER SETTINGS --------------------
CAM_INDEX = 1

# Head movement sensitivity
DEADZONE_X = 0.025
DEADZONE_Y = 0.035

# Must hold a direction this long before it triggers (seconds)
HOLD_SEC = 0.12

# Separate cooldowns per action (seconds)
COOLDOWN_SPACE_SEC = 0.75   # head RIGHT -> space
COOLDOWN_LEFT_SEC = 0.45    # head LEFT  -> "1"
COOLDOWN_SCROLL_SEC = 0.05  # more frequent scroll updates = smoother

# Smoothing window for landmark deltas (higher = smoother but more lag)
SMOOTHING_WINDOW = 9

# Key mapping
KEY_LEFT = "1"
KEY_RIGHT = "space"

# Adaptive scroll settings
SCROLL_MIN = 8
SCROLL_MAX = 55
SCROLL_DY_RANGE = 0.10
SCROLL_GAMMA = 1.8

# Extra smoothing for scroll speed (EMA)
SCROLL_EMA_ALPHA = 0.25     # 0.15–0.35

# ✅ Mouth-open -> key (replaces triple-blink)
MOUTH_KEY = "u"
MOUTH_OPEN_THRESHOLD = 0.30  # tune ~0.25–0.40 using HUD
MOUTH_HOLD_SEC = 0.12        # must remain open this long
MOUTH_COOLDOWN_SEC = 1.2     # prevent repeats

# Camera resolution (optional)
FRAME_W = 1280
FRAME_H = 720
# -------------------------------------------------------


pyautogui.FAILSAFE = True

mp_face = mp.solutions.face_mesh
face_mesh = mp_face.FaceMesh(
    static_image_mode=False,
    max_num_faces=1,
    refine_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5,
)

# Landmarks
NOSE_TIP = 1
L_CHEEK = 234
R_CHEEK = 454
FOREHEAD = 10
CHIN = 152

# ✅ Mouth landmarks (MediaPipe FaceMesh)
MOUTH_UPPER = 13
MOUTH_LOWER = 14
MOUTH_LEFT = 61
MOUTH_RIGHT = 291


def open_camera(index: int) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(index, cv2.CAP_AVFOUNDATION)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        raise RuntimeError(
            f"Could not open webcam at index {index}. "
            "Check Camera permission and close apps using the camera."
        )
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
    return cap


def sign_label(dx: float, dy: float, dzx: float, dzy: float) -> str:
    if abs(dy) > dzy and abs(dy) >= abs(dx):
        return "DOWN" if dy > 0 else "UP"
    if abs(dx) > dzx:
        return "RIGHT" if dx > 0 else "LEFT"
    return "CENTER"


def press_key(key: str):
    pyautogui.press(key)
    print(f"Pressed: {key}")


def do_scroll(amount: int):
    pyautogui.scroll(amount)
    # print(f"Scrolled: {amount}")  # uncomment if you want spammy logs


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def adaptive_scroll_amount(dy: float) -> float:
    """
    Returns a *float* scroll amount before final rounding,
    so we can smooth it with EMA.
    dy > 0 => head down => negative scroll
    """
    mag = abs(dy)
    excess = mag - DEADZONE_Y
    if excess <= 0:
        return 0.0

    t = clamp(excess / SCROLL_DY_RANGE, 0.0, 1.0)
    eased = t ** SCROLL_GAMMA
    amt = SCROLL_MIN + eased * (SCROLL_MAX - SCROLL_MIN)

    return -amt if dy > 0 else +amt


def dist2d(a, b) -> float:
    dx = a.x - b.x
    dy = a.y - b.y
    return (dx * dx + dy * dy) ** 0.5


def mouth_ratio(face_landmarks) -> float:
    """
    Mouth Aspect Ratio (MAR) ~= (vertical opening) / (horizontal width)
    Higher => mouth more open.
    """
    up = face_landmarks[MOUTH_UPPER]
    lo = face_landmarks[MOUTH_LOWER]
    left = face_landmarks[MOUTH_LEFT]
    right = face_landmarks[MOUTH_RIGHT]

    vert = dist2d(up, lo)
    horiz = max(dist2d(left, right), 1e-4)
    return vert / horiz


def ema(prev: float, new: float, alpha: float) -> float:
    return (1 - alpha) * prev + alpha * new


def main():
    cap = open_camera(CAM_INDEX)

    print("Starting Anki Face Controller")
    print("Controls:")
    print(f"  head LEFT  -> {KEY_LEFT}")
    print(f"  head RIGHT -> {KEY_RIGHT}  (cooldown {COOLDOWN_SPACE_SEC}s)")
    print("  head UP    -> scroll up (adaptive + smoother)")
    print("  head DOWN  -> scroll down (adaptive + smoother)")
    print(f"  MOUTH OPEN -> '{MOUTH_KEY}'")
    print("\nKeys: c=calibrate  d=debug  q=quit\n")

    baseline_dx = 0.0
    baseline_dy = 0.0
    has_baseline = False

    dx_buf = deque(maxlen=SMOOTHING_WINDOW)
    dy_buf = deque(maxlen=SMOOTHING_WINDOW)

    current_dir = "CENTER"
    dir_start_time = None

    last_space_time = 0.0
    last_left_time = 0.0
    last_scroll_time = 0.0

    debug = True

    # ✅ Mouth state (hold + cooldown)
    mouth_open_since = None
    last_mouth_fire_time = 0.0
    mar = 0.0

    # ✅ Scroll EMA state
    scroll_amt_ema = 0.0

    while True:
        ok, frame = cap.read()
        if not ok:
            print("Camera read failed. Close other camera apps and try again.")
            break

        frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = face_mesh.process(rgb)

        info_line = "No face detected"
        direction = "CENTER"
        dx_s = 0.0
        dy_s = 0.0
        scroll_preview = 0

        now = time.time()

        if results.multi_face_landmarks:
            face = results.multi_face_landmarks[0].landmark

            # ---- Head tracking ----
            nx, ny = face[NOSE_TIP].x, face[NOSE_TIP].y
            lx, rx = face[L_CHEEK].x, face[R_CHEEK].x
            ty, by = face[FOREHEAD].y, face[CHIN].y
            cx = (lx + rx) / 2.0
            cy = (ty + by) / 2.0

            dx_buf.append(nx - cx)
            dy_buf.append(ny - cy)

            dx_s = sum(dx_buf) / len(dx_buf)
            dy_s = sum(dy_buf) / len(dy_buf)

            if has_baseline:
                dx_s -= baseline_dx
                dy_s -= baseline_dy

            direction = sign_label(dx_s, dy_s, DEADZONE_X, DEADZONE_Y)

            # ---- Mouth-open detection ----
            mar = mouth_ratio(face)

            is_mouth_open = mar >= MOUTH_OPEN_THRESHOLD
            if is_mouth_open:
                if mouth_open_since is None:
                    mouth_open_since = now
                elif (now - mouth_open_since) >= MOUTH_HOLD_SEC:
                    if (now - last_mouth_fire_time) >= MOUTH_COOLDOWN_SEC:
                        press_key(MOUTH_KEY)
                        last_mouth_fire_time = now
                        mouth_open_since = None
            else:
                mouth_open_since = None

            # ---- Hold-to-trigger logic ----
            if direction != current_dir:
                current_dir = direction
                dir_start_time = now if direction != "CENTER" else None
            else:
                if direction != "CENTER" and dir_start_time is not None:
                    held = now - dir_start_time
                    if held >= HOLD_SEC:
                        if direction == "RIGHT":
                            if (now - last_space_time) >= COOLDOWN_SPACE_SEC:
                                press_key(KEY_RIGHT)
                                last_space_time = now
                                dir_start_time = now

                        elif direction == "LEFT":
                            if (now - last_left_time) >= COOLDOWN_LEFT_SEC:
                                press_key(KEY_LEFT)
                                last_left_time = now
                                dir_start_time = now

                        elif direction in ("UP", "DOWN"):
                            # smoother scroll:
                            raw = adaptive_scroll_amount(dy_s)
                            scroll_amt_ema = ema(scroll_amt_ema, raw, SCROLL_EMA_ALPHA)
                            scroll_preview = int(round(scroll_amt_ema))

                            if (now - last_scroll_time) >= COOLDOWN_SCROLL_SEC:
                                amt_int = int(round(scroll_amt_ema))
                                if abs(amt_int) >= 2:
                                    do_scroll(amt_int)
                                    last_scroll_time = now
                                    dir_start_time = now
                        else:
                            scroll_amt_ema = ema(scroll_amt_ema, 0.0, SCROLL_EMA_ALPHA)

            # If not UP/DOWN, decay scroll EMA smoothly to 0
            if direction not in ("UP", "DOWN"):
                scroll_amt_ema = ema(scroll_amt_ema, 0.0, SCROLL_EMA_ALPHA)
                scroll_preview = int(round(scroll_amt_ema))
            else:
                if scroll_preview == 0:
                    scroll_preview = int(round(scroll_amt_ema))

            info_line = (
                f"dir={direction} dx={dx_s:+.3f} dy={dy_s:+.3f} "
                f"scroll={scroll_preview:+d} MAR={mar:.2f} "
                f"baseline={'ON' if has_baseline else 'OFF'}"
            )

            if debug:
                # Nose vector visualization
                center_px = (int(cx * w), int(cy * h))
                nose_px = (int(nx * w), int(ny * h))
                cv2.circle(frame, center_px, 6, (0, 255, 0), -1)
                cv2.circle(frame, nose_px, 6, (0, 0, 255), -1)
                cv2.line(frame, center_px, nose_px, (255, 255, 255), 2)

                # Deadzone box
                dzx_px = int(DEADZONE_X * w)
                dzy_px = int(DEADZONE_Y * h)
                x1, y1 = center_px[0] - dzx_px, center_px[1] - dzy_px
                x2, y2 = center_px[0] + dzx_px, center_px[1] + dzy_px
                cv2.rectangle(frame, (x1, y1), (x2, y2), (200, 200, 200), 2)

                # Mouth points to help tuning
                for idx in (MOUTH_UPPER, MOUTH_LOWER, MOUTH_LEFT, MOUTH_RIGHT):
                    lm = face[idx]
                    cv2.circle(frame, (int(lm.x * w), int(lm.y * h)), 3, (0, 255, 255), -1)

        # HUD
        if debug:
            cv2.putText(frame, info_line, (20, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2)
            cv2.putText(frame, "c=calibrate  d=debug  q=quit", (20, 75),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.68, (255, 255, 255), 2)
            cv2.putText(
                frame,
                f"SmoothScroll: cooldown={COOLDOWN_SCROLL_SEC}s ema_alpha={SCROLL_EMA_ALPHA} min={SCROLL_MIN} max={SCROLL_MAX}",
                (20, 110),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                frame,
                f"MouthOpen: MAR_th={MOUTH_OPEN_THRESHOLD:.2f} hold={MOUTH_HOLD_SEC:.2f}s cd={MOUTH_COOLDOWN_SEC:.1f}s",
                (20, 140),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )

        cv2.imshow("Anki Face Controller", frame)

        k = cv2.waitKey(1) & 0xFF
        if k == ord("q"):
            break
        elif k == ord("d"):
            debug = not debug
        elif k == ord("c"):
            if len(dx_buf) and len(dy_buf):
                baseline_dx = sum(dx_buf) / len(dx_buf)
                baseline_dy = sum(dy_buf) / len(dy_buf)
                has_baseline = True
                print(f"Calibrated baseline: dx={baseline_dx:+.3f}, dy={baseline_dy:+.3f}")
            else:
                print("Calibration failed: no face data yet. Look at the camera and try again.")

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
