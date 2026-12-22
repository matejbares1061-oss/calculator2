# Calculator

A calculator with a "liquid glass" interface, built in Python with tkinter and Pillow.

## Features

- **Glass-style buttons** that blur and brighten the background behind them
- **Custom background:** pick any image from your computer, and the whole picture is fitted inside the window
- **Resizable window:** the calculator and its buttons scale smoothly and stay sharp
- **Animation** when you press `=`: an expanding ring, a sliding result and a flashing display border
- **Mom button** that opens a hand-drawn style get-well card
- **Sharp display** on Windows screens with scaling (125%, 150%, ...)

## Requirements

- Python 3.9 or newer
- Pillow
- Windows (recommended). The sharp-display fix and the card's handwriting font (Ink Free) are Windows features. On other systems it should still run, but it may look different.

## Installation

1. Download or clone this repository:

   ```
   git clone https://github.com/matejbares1061-oss/calculator2.git
   cd calculator2
   ```

2. Install Pillow:

   ```
   python -m pip install pillow
   ```

## Usage

Run the calculator:

```
python calculator.py
```

- Click the number and operator buttons to calculate, then press `=` to see the result.
- Press `C` to clear the display.
- Click **Background** to choose an image, and **Reset** to go back to the default gradient.
- Click **Mom** to open the get-well card. Press `Esc` to close it.
- Drag the window edges or press maximize to resize it.

## Customizing

Open `calculator.py` and look for:

- `CARD_RED`, `CARD_CREAM`, `CARD_GREEN`, `CARD_DARK`: the card colors
- The texts `"Soon, Mom!"`, `"Feel better soon"` and `"Love you, always"` in `open_card`: the card's words
- `GaussianBlur(12)` in `build_ui`: how frosted the glass looks
- `window.minsize(...)`: the smallest window size allowed

## Notes

- The calculator uses Python's `eval()` to compute results. That's fine for a personal project, but it shouldn't be used to process input from untrusted sources.
- Very bright background images can make the white text harder to read.

## License

Free to use and modify for personal projects.