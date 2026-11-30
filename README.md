# Spectrum analysis — user guide

See [QUICKSTART.md](QUICKSTART.md) for the commands only.

## 1. Installation (one time only)

In a terminal:

```bash
sudo apt install -y python3-venv python3-tk     # Python + the windowing library (Tk)
cd ~/spectro                                     # the unzipped folder (adapt the path)
python3 -m venv .venv                            # creates the isolated environment in .venv/
source .venv/bin/activate                        # activates it: (.venv) appears in the prompt
pip install -r requirements.txt                  # installs numpy, matplotlib, etc. INSIDE .venv
```

## 2. Run the application (every time)

```bash
cd ~/spectro
source .venv/bin/activate
python app.py
```

Drag and drop a photo into the window, or click "Open image…".
To leave the environment: `deactivate`.

## 3. What the application does

- Finds the spectrum band in the photo, flips it to blue → red, and averages the rows.
- Plots intensity as a function of wavelength, with the sensor's R, G, B channels.
- Hatches saturated areas (wrong values).
- If you load a **reference** (same setup, **no filter**, same settings), it computes the filter's
  **transmission** = photo with filter ÷ photo without filter.
- Exports the curve as CSV and the figure as PNG.

## 4. Wavelengths: estimated or calibrated

By default they are **estimated from the colors** (± 15-30 nm): good enough to compare filters, not for
precise values. To calibrate:
1. Photograph a known source **without moving the setup**: red laser pointer (≈ 650 nm) and
   compact fluorescent lamp (sharp lines at 436, 546 and 611 nm).
2. Click on the top image at the position of each line: the pixel number is filled in automatically.
3. Enter the wavelengths, click "Apply", then "Keep current calibration".
   All following photos taken with the same setup will use this calibration.

## 5. Taking good photos

- **No digital zoom**: move the phone closer to the grating instead.
- **Exposure, ISO and white balance locked**, identical for all photos of a series
  (iPhone: Halide or ProCamera app; Samsung: Pro mode).
- Exposure low enough that **no area is white/saturated**.
- Always take a photo **without filter** (reference) and a photo **in the dark** with each series.
- The setup must not move between photos (tape, stand).
