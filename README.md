# Anki Face Control

Review Anki cards without touching the keyboard. This script watches your face through the webcam and turns head turns and an open mouth into Anki key presses and scrolling.

I made this for students with disabilities or mobility issues, so they can still do their flashcards without using their hands. You don't need any special equipment, and it works just as well if your hands are simply busy.

## Controls

| Move | What it does | Anki action (default) |
| --- | --- | --- |
| Turn head **left** | Presses `1` | Again |
| Turn head **right** | Presses `Space` | Show answer, then Good |
| Tilt head **up** | Scrolls up | Scroll a long card |
| Tilt head **down** | Scrolls down | Scroll a long card |
| **Open mouth** (hold briefly) | Presses `u` | Undo |

Scrolling speeds up the further you tilt. Every action has a short hold time and cooldown so a small twitch won't fire it.

Keys in the camera window:

- `c`: calibrate your neutral head position (do this first)
- `d`: show or hide the debug overlay
- `q`: quit

## Setup

Built and tested on macOS with a webcam. It should also run on Windows and Linux.

1. **Install Python 3.9 to 3.12.** MediaPipe 0.10.21 doesn't support Python 3.13 yet.
2. **Download the code:** grab the zip from the [latest release](https://github.com/vishaljjohn/AnkiFaceControl/releases/latest), unzip it, and open a terminal in the `AnkiFaceControl` folder. Or clone it:
   ```bash
   git clone https://github.com/vishaljjohn/AnkiFaceControl.git
   cd AnkiFaceControl
   ```
3. **Install the packages** (a virtual environment is a good idea):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate      # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   The version of MediaPipe is pinned on purpose. Newer versions removed the Face Mesh API this script uses.
4. **Allow permissions (macOS).** In **System Settings → Privacy & Security**, give your terminal app access to the **Camera** and to **Accessibility**. Accessibility is what lets it press keys in Anki.

## Usage

1. Open Anki and start a review.
2. Run the script:
   ```bash
   python3 anki_face_control.py
   ```
3. Look straight at the camera and press `c` to calibrate.
4. Click back into the Anki window so the key presses go there, and start reviewing.

To stop, press `q` in the camera window. You can also slam the mouse into any screen corner, which is PyAutoGUI's built-in emergency stop.

## Settings

Everything you can tune is at the top of `anki_face_control.py` under `USER SETTINGS`:

- `CAM_INDEX`: which camera to use. It's set to `1`; change it to `0` if the script can't open your webcam (on most laptops the built-in camera is `0`).
- `DEADZONE_X`, `DEADZONE_Y`: how far you have to turn before anything happens. Raise them if it fires too easily.
- `HOLD_SEC`: how long you hold a turn before it counts.
- `COOLDOWN_SPACE_SEC`, `COOLDOWN_LEFT_SEC`: the wait between repeat presses.
- `KEY_LEFT`, `KEY_RIGHT`, `MOUTH_KEY`: which keys each move presses.
- `MOUTH_OPEN_THRESHOLD`: how wide your mouth has to open. Watch the `MAR` number in the debug overlay to pick a good value.
- `SCROLL_MIN`, `SCROLL_MAX`: the slowest and fastest scroll speeds.

## Troubleshooting

- **"Could not open webcam"**: change `CAM_INDEX` to `0`, and close Zoom, FaceTime or any other app using the camera.
- **Keys don't reach Anki**: give your terminal Accessibility permission, and make sure the Anki window is focused, not the camera window.
- **It fires too often**: press `c` again to recalibrate, then raise the deadzones or the hold time.
- **`module 'mediapipe' has no attribute 'solutions'`**: you have a newer MediaPipe. Run `pip install mediapipe==0.10.21` with Python 3.12 or older.

## Privacy

Everything runs on your computer. Video never leaves your machine and nothing is saved.

## License

MIT. See [LICENSE](LICENSE).

## Support

If this saved you time, you can [buy me a coffee ☕](https://ko-fi.com/vishaljjohn). It is always free to use.
