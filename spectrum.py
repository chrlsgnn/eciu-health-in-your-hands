"""
spectrum.py: analysis of a spectrum photo (slit + diffraction grating + phone).

No user interface here: only the computations, so they can be tested and reused.

Steps:
  1. Load the photo and convert it to (approximately) linear values.
  2. Find the spectrum band (the image rows that contain light).
  3. Average those rows column by column -> intensity as a function of position (pixel).
  4. Convert pixel -> wavelength, either:
       - with a manual calibration (two known reference lines: laser, compact fluorescent lamp...)
       - or with an ESTIMATE based on the hue of the colors (approximate, +/-15-30 nm)
  5. Extract peak, width, transmitted bands, saturated areas; transmission if a reference
     (same setup WITHOUT filter) is provided.
"""
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps, ExifTags

try:                                  # iPhone photos in HEIC format
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass

MAX_WIDTH = 2400


# --------------------------------------------------------------------------- loading
def load_image(path):
    """Return (rgb float [0,1] sRGB-encoded, useful EXIF info)."""
    im = Image.open(path)
    info = {}
    try:
        ex = im.getexif()
        base = {ExifTags.TAGS.get(k, k): v for k, v in ex.items()}
        sub = {ExifTags.TAGS.get(k, k): v for k, v in ex.get_ifd(0x8769).items()}
        info = {
            "model": base.get("Model"),
            "exposure_s": _f(sub.get("ExposureTime")),
            "iso": _f(sub.get("ISOSpeedRatings") or sub.get("PhotographicSensitivity")),
            "digital_zoom": _f(sub.get("DigitalZoomRatio")),
            "auto_white_balance": sub.get("WhiteBalance") == 0 if "WhiteBalance" in sub else None,
        }
    except Exception:
        pass
    im = ImageOps.exif_transpose(im).convert("RGB")
    if im.width > MAX_WIDTH:
        im = im.resize((MAX_WIDTH, round(im.height * MAX_WIDTH / im.width)), Image.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0, info


def _f(v):
    try:
        return float(v)
    except Exception:
        return None


def srgb_to_linear(c):
    """Undo the sRGB gamma curve (approximation: the phone also applies other adjustments)."""
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def smooth(y, w=9):
    if w <= 1 or len(y) < w:
        return y
    k = np.ones(w) / w
    pad = np.pad(y, (w // 2, w // 2), mode="edge")
    return np.convolve(pad, k, mode="valid")


# --------------------------------------------------------------------------- band + profile
def find_band(rgb, frac=0.5):
    """Rows (r0, r1) containing the spectrum: around the brightest row,
    as long as the brightness stays above `frac` x the maximum."""
    rows = smooth(rgb.mean(axis=(1, 2)), 5)
    top = int(np.argmax(rows))
    thr = rows.min() + frac * (rows[top] - rows.min())
    r0 = top
    while r0 > 0 and rows[r0 - 1] >= thr:
        r0 -= 1
    r1 = top
    while r1 < len(rows) - 1 and rows[r1 + 1] >= thr:
        r1 += 1
    # trim the blurry edges of the slit a little
    m = (r1 - r0) // 10
    return r0 + m, max(r1 - m, r0 + m + 1)


@dataclass
class Profile:
    x: np.ndarray            # column indices (pixels), in blue -> red order
    rgb_enc: np.ndarray      # (n, 3) mean encoded color (used for the hue)
    rgb_lin: np.ndarray      # (n, 3) linear intensity per channel
    total: np.ndarray        # total linear intensity (R+G+B)
    clipped: np.ndarray      # fraction of saturated pixels per column
    band: tuple              # rows used
    flipped: bool            # True if the image was flipped (red on the left originally)
    width: int


def column_profile(rgb, band=None):
    if band is None:
        band = find_band(rgb)
    r0, r1 = band
    sl = rgb[r0:r1 + 1]
    enc = sl.mean(axis=0)
    lin = srgb_to_linear(sl).mean(axis=0)
    clipped = (sl.max(axis=2) >= 0.985).mean(axis=0)
    # Orientation: we want blue on the left, red on the right (increasing wavelength)
    x = np.arange(rgb.shape[1], dtype=float)
    wr, wb = lin[:, 0].sum(), lin[:, 2].sum()
    cr = (x * lin[:, 0]).sum() / max(wr, 1e-12)
    cb = (x * lin[:, 2]).sum() / max(wb, 1e-12)
    flipped = cr < cb
    if flipped:
        enc, lin, clipped = enc[::-1], lin[::-1], clipped[::-1]
    total = lin.sum(axis=1)
    return Profile(x=x, rgb_enc=enc, rgb_lin=lin, total=total, clipped=clipped,
                   band=band, flipped=flipped, width=rgb.shape[1])


# --------------------------------------------------------------------------- calibration
# hue (degrees) -> approximate wavelength as perceived by a phone camera
_HUE = np.array([-60, -30, 0, 30, 60, 120, 180, 210, 240, 270])
_NM = np.array([690, 650, 625, 600, 580, 530, 495, 475, 455, 425])


def hue_deg(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx, mn = np.max(rgb, -1), np.min(rgb, -1)
    d = np.where(mx - mn < 1e-9, 1e-9, mx - mn)
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    h = np.where(h > 290, h - 360, h)     # reds leaning toward magenta -> red end
    sat = (mx - mn) / np.maximum(mx, 1e-9)
    return h, sat


@dataclass
class Calibration:
    slope: float
    offset: float
    method: str              # "manual" or "hue-based estimate"
    residual_nm: float = float("nan")
    n_points: int = 0

    def nm(self, x):
        return self.slope * np.asarray(x, dtype=float) + self.offset


def calibrate_from_hue(p: Profile):
    """Fit lambda = a*pixel + b on columns that are well colored, unsaturated and bright enough.
    A diffraction grating disperses light almost linearly: a straight line is enough."""
    h, sat = hue_deg(p.rgb_enc)
    bright = p.total / max(p.total.max(), 1e-12)
    ok = (bright > 0.08) & (sat > 0.35) & (p.clipped < 0.2) & (h > -60) & (h < 275)
    x, lam = p.x[ok], np.interp(h[ok], _HUE, _NM)
    w = bright[ok]
    if len(x) < 20:
        return None
    keep = np.ones(len(x), bool)
    for _ in range(5):                         # robust fit: discard outliers
        A = np.vstack([x[keep], np.ones(keep.sum())]).T
        coef, *_ = np.linalg.lstsq(A * w[keep, None], lam[keep] * w[keep], rcond=None)
        res = lam - (coef[0] * x + coef[1])
        mad = np.median(np.abs(res[keep])) + 1e-9
        new = np.abs(res) < 3 * 1.4826 * mad + 5
        if new.sum() < 20 or (new == keep).all():
            break
        keep = new
    if coef[0] <= 0:
        return None
    return Calibration(slope=float(coef[0]), offset=float(coef[1]), method="hue-based estimate",
                       residual_nm=float(np.sqrt(np.mean(res[keep] ** 2))), n_points=int(keep.sum()))


def calibrate_manual(px1, nm1, px2, nm2, p: Profile):
    """px = horizontal position read on the DISPLAYED image (already flipped to blue -> red)."""
    if px1 == px2:
        raise ValueError("The two reference points must be at different positions.")
    a = (nm2 - nm1) / (px2 - px1)
    return Calibration(slope=a, offset=nm1 - a * px1, method="manual", n_points=2)


# --------------------------------------------------------------------------- analysis
@dataclass
class Analysis:
    nm: np.ndarray
    intensity: np.ndarray          # normalized total (max = 1)
    channels: np.ndarray           # (n, 3) normalized by the same factor
    clipped: np.ndarray
    peak_nm: float
    centroid_nm: float
    fwhm_nm: float
    bands: list                    # [(start_nm, end_nm), ...] above 50% of the max
    warnings: list = field(default_factory=list)
    scale: float = 1.0             # raw -> normalized factor (to compare with a reference)


def analyze(p: Profile, cal: Calibration, info=None, visible=(390, 720)):
    nm = cal.nm(p.x)
    raw = smooth(p.total, 7)
    sel = (nm >= visible[0]) & (nm <= visible[1])
    if sel.sum() < 10:
        sel = np.ones_like(nm, bool)
    mx = raw[sel].max() if raw[sel].max() > 0 else 1.0
    y = raw / mx
    ch = np.column_stack([smooth(p.rgb_lin[:, i], 7) for i in range(3)]) / mx
    i_pk = np.argmax(np.where(sel, y, -1))
    above = sel & (y >= 0.5)
    bands, start = [], None
    for i in range(len(y)):
        if above[i] and start is None:
            start = i
        if (not above[i] or i == len(y) - 1) and start is not None:
            end = i if above[i] else i - 1
            if end - start >= 3:
                bands.append((float(nm[start]), float(nm[end])))
            start = None
    # full width at half maximum around the peak
    l = i_pk
    while l > 0 and y[l - 1] >= 0.5:
        l -= 1
    r = i_pk
    while r < len(y) - 1 and y[r + 1] >= 0.5:
        r += 1
    wsel = np.where(sel, y, 0)
    centroid = float((nm * wsel).sum() / max(wsel.sum(), 1e-12))

    warn = []
    clip_frac = float((p.clipped[sel] > 0.05).mean())
    if clip_frac > 0.02:
        warn.append(f"{clip_frac:.0%} of the spectrum is SATURATED (hatched areas): lower the exposure, "
                    "intensities there are wrong.")
    if y[sel].size and np.percentile(raw[sel], 95) < 0.02:
        warn.append("Very dark image: increase the exposure or move the source closer.")
    if cal.method != "manual":
        warn.append("Wavelengths ESTIMATED from the colors (+/- 15-30 nm). "
                    "For reliable values, calibrate with two known reference lines.")
    if info:
        z = info.get("digital_zoom")
        if z and z > 1.05:
            warn.append(f"Digital zoom x{z:.1f}: the image is enlarged by software (loss of detail). "
                        "Move the phone closer or crop afterwards instead of zooming.")
        if info.get("auto_white_balance"):
            warn.append("AUTOMATIC white balance: the phone changes the colors from one photo to the "
                        "next. Lock it (app such as Halide / ProCamera / Pro mode).")
    return Analysis(nm=nm, intensity=y, channels=ch, clipped=p.clipped, peak_nm=float(nm[i_pk]),
                    centroid_nm=centroid, fwhm_nm=float(nm[r] - nm[l]), bands=bands, warnings=warn,
                    scale=float(mx))


def exposure_factor(info):
    """exposure x ISO: lets us (roughly) compare two photos taken with different settings."""
    if not info or not info.get("exposure_s") or not info.get("iso"):
        return None
    return info["exposure_s"] * info["iso"]


def transmission(sample: Analysis, s_info, ref: Analysis, r_info):
    """Transmission = sample / reference (same setup, no filter), on the sample's wavelength grid."""
    s_raw = sample.intensity * sample.scale
    r_raw = np.interp(sample.nm, ref.nm, ref.intensity * ref.scale, left=np.nan, right=np.nan)
    note = None
    fs, fr = exposure_factor(s_info), exposure_factor(r_info)
    if fs and fr and abs(fs / fr - 1) > 0.05:
        s_raw = s_raw * (fr / fs)
        note = (f"Different settings between the two photos (exposure x ISO: {fs:.3g} vs {fr:.3g}): "
                "correction applied, but it remains approximate. Better: same locked settings.")
    floor = 0.03 * np.nanmax(r_raw)
    t = np.where(r_raw > floor, s_raw / r_raw, np.nan)
    return t, note


def summary_text(a: Analysis, cal: Calibration, info=None, name=""):
    lines = [f"File: {name}"] if name else []
    if info and info.get("model"):
        exp = info.get("exposure_s")
        lines.append(f"Device: {info['model']} | exposure "
                     f"{'1/%d s' % round(1 / exp) if exp else '?'} | ISO {info.get('iso') or '?'}")
    lines.append(f"Calibration: {cal.method}  (~ {cal.slope:.3f} nm/pixel"
                 + (f", mean error {cal.residual_nm:.0f} nm)" if cal.residual_nm == cal.residual_nm else ")"))
    lines.append(f"Peak: {a.peak_nm:.0f} nm | centroid: {a.centroid_nm:.0f} nm | "
                 f"FWHM: {a.fwhm_nm:.0f} nm")
    if a.bands:
        lines.append("Regions > 50% of max: " + ", ".join(f"{s:.0f}-{e:.0f} nm" for s, e in a.bands))
    for w in a.warnings:
        lines.append("! " + w)
    return "\n".join(lines)
