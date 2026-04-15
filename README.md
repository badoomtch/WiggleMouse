# WiggleMouse

A sleek, configurable mouse wiggler for Windows with a modern dark UI. Keep your screen alive, simulate activity, or just have fun watching patterns — toggle it on and off with a global hotkey.

![WiggleMouse](screenshots/app.png)

## Features

- **6 Movement Patterns** — Circle, Figure-8, Square, Zigzag, Random Walk, Bounce
- **Live Pattern Preview** — Animated canvas shows exactly how the cursor will move
- **Speed & Amplitude Controls** — Fine-tune how fast and how far the mouse moves
- **Jitter** — Add randomness to any pattern for more natural-looking movement
- **Bounding Box** — Define a screen region with click-and-drag overlay or manual coordinates; the pattern scales to fill it
- **Global Hotkey** — Toggle with F1 (default), rebindable to any key
- **Auto-Stop Timer** — Automatically stop after a set number of minutes
- **Prevent Sleep** — Keeps Windows awake while active (`SetThreadExecutionState`)
- **System Tray** — Minimize to tray with color-coded icon (green = active, red = inactive)
- **Running Timer** — See how long the wiggler has been active
- **Dark Theme** — Catppuccin Mocha-inspired UI built with CustomTkinter

## Installation

### Download

Grab the latest `MouseWiggler.exe` from [Releases](../../releases) — no Python required, just run it.

### From Source

```bash
git clone https://github.com/badoomtch/WiggleMouse.git
cd WiggleMouse
pip install -r requirements.txt
python mouse_wiggler.py
```

### Build Executable

```bash
pip install -r requirements.txt
python build_icon.py
pyinstaller --noconfirm --onefile --windowed --name "MouseWiggler" --icon "icon.ico" --add-data "icon.ico;." --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 --hidden-import pystray._win32 mouse_wiggler.py
```

The executable will be in `dist/MouseWiggler.exe`.

## Usage

1. **Start/Stop** — Click the green button or press **F1** (global hotkey works even when minimized)
2. **Pick a pattern** — Choose from the dropdown and watch the live preview
3. **Adjust sliders** — Speed, amplitude, and jitter update in real-time
4. **Set a bounding box** — Click "Select Area on Screen", drag a rectangle, and the pattern scales to fill that area. Amplitude slider becomes a fill percentage.
5. **Change hotkey** — Click "Change" next to the hotkey display, then press any key
6. **Minimize to tray** — Click "Minimize to Tray" to hide the window; right-click the tray icon for options

## Tech Stack

- **Python 3.10+**
- **CustomTkinter** — Modern themed UI widgets
- **pynput** — Global keyboard listener and mouse control
- **pystray** — System tray integration
- **Pillow** — Icon generation
- **PyInstaller** — Single-file executable packaging

## License

MIT
