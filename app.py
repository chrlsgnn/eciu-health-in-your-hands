#!/usr/bin/env python3
"""
app.py: graphical interface to analyze a spectrum photo.

    python app.py                 # then drag-and-drop an image, or use the "Open image" button
    python app.py photo.jpg       # opens an image directly
"""
import csv
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

import spectrum as S

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:
    HAS_DND = False

IMG_TYPES = [("Images", "*.jpg *.jpeg *.png *.tif *.tiff *.heic *.HEIC *.JPG *.PNG"), ("All", "*.*")]


def nm_to_rgb(nm):
    """Approximate color of a wavelength (for the plot background)."""
    nm = np.clip(nm, 380, 750)
    r = np.interp(nm, [380, 440, 490, 510, 580, 645, 750], [0.6, 0, 0, 0, 1, 1, 0.5])
    g = np.interp(nm, [380, 440, 490, 510, 580, 645, 750], [0, 0, 1, 1, 1, 0, 0])
    b = np.interp(nm, [380, 440, 490, 510, 580, 645, 750], [0.6, 1, 1, 0, 0, 0, 0])
    return np.stack([r, g, b], -1)


class Loaded:
    """A loaded image and everything derived from it."""
    def __init__(self, path):
        self.path = Path(path)
        self.rgb, self.info = S.load_image(path)
        self.profile = S.column_profile(self.rgb)
        self.auto_cal = S.calibrate_from_hue(self.profile)
        self.analysis = None
        self.cal = None


# ---------------------------------------------------------------------- theme
BG = "#f4f6fb"        # window background
CARD = "#ffffff"      # cards
INK = "#1f2937"       # main text
MUTED = "#6b7280"     # secondary text
LINE = "#e5e7eb"      # borders
ACCENT = "#4f46e5"    # primary color
ACCENT_D = "#4338ca"
ACCENT_L = "#eef2ff"
GOOD = "#059669"
WARN = "#b45309"
FONT = "DejaVu Sans" if sys.platform.startswith("linux") else "Segoe UI"


def _font(size=10, weight="normal"):
    return (FONT, size, weight)


class App:
    def __init__(self, root):
        self.root = root
        root.title("Spectrum analysis")
        root.geometry("1380x880")
        root.minsize(1100, 700)
        root.configure(bg=BG)
        self.sample = None
        self.ref = None
        self.locked_cal = None      # calibration kept from one image to the next
        self.manual_cal = None
        self._style()
        self._build()
        if HAS_DND:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", self._on_drop)

    # ------------------------------------------------------------------ user interface
    def _style(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=INK, font=_font())
        st.configure("Card.TFrame", background=CARD)
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=INK)
        st.configure("Card.TLabel", background=CARD, foreground=INK)
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=_font(9))
        st.configure("Title.TLabel", background=CARD, foreground=INK, font=_font(11, "bold"))
        st.configure("Step.TLabel", background=ACCENT, foreground="white", font=_font(9, "bold"),
                     anchor="center")
        st.configure("File.TLabel", background=ACCENT_L, foreground=ACCENT_D, font=_font(9),
                     padding=(8, 5))
        st.configure("TButton", background=CARD, foreground=INK, bordercolor=LINE, lightcolor=CARD,
                     darkcolor=CARD, padding=(12, 7), focuscolor=CARD, relief="flat", borderwidth=1)
        st.map("TButton", background=[("active", ACCENT_L), ("disabled", BG)],
               foreground=[("disabled", MUTED)], bordercolor=[("active", ACCENT)])
        st.configure("Accent.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT,
                     lightcolor=ACCENT, darkcolor=ACCENT, font=_font(10, "bold"), padding=(12, 9))
        st.map("Accent.TButton", background=[("active", ACCENT_D)], bordercolor=[("active", ACCENT_D)])
        st.configure("Link.TButton", background=CARD, foreground=MUTED, bordercolor=CARD,
                     lightcolor=CARD, darkcolor=CARD, padding=(4, 2))
        st.map("Link.TButton", foreground=[("active", ACCENT)], background=[("active", CARD)])
        st.configure("TRadiobutton", background=CARD, foreground=INK, focuscolor=CARD, padding=(0, 3))
        st.map("TRadiobutton", background=[("active", CARD)], foreground=[("active", ACCENT)])
        st.configure("TEntry", fieldbackground="white", bordercolor=LINE, lightcolor=LINE,
                     darkcolor=LINE, padding=4)
        st.configure("TSeparator", background=LINE)

    def _card(self, parent, title, step=None, hint=None):
        """A white card with a numbered title; returns the inner frame."""
        outer = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        outer.pack(fill="x", pady=(0, 10))
        inner = ttk.Frame(outer, style="Card.TFrame", padding=(14, 12))
        inner.pack(fill="both", expand=True)
        head = ttk.Frame(inner, style="Card.TFrame")
        head.pack(fill="x")
        if step:
            ttk.Label(head, text=str(step), style="Step.TLabel", width=2).pack(side="left", padx=(0, 8))
        ttk.Label(head, text=title, style="Title.TLabel").pack(side="left")
        if hint:
            ttk.Label(inner, text=hint, style="Muted.TLabel", wraplength=290, justify="left").pack(
                anchor="w", pady=(6, 0))
        body = ttk.Frame(inner, style="Card.TFrame")
        body.pack(fill="x", pady=(8, 0))
        return body

    def _build(self):
        # ---- header
        header = tk.Frame(self.root, bg=ACCENT, height=56)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="◖◗  Spectrum analysis", bg=ACCENT, fg="white",
                 font=_font(15, "bold")).pack(side="left", padx=20)
        tk.Label(header, text="Measure the light spectrum or filter transmission from a simple photo",
                 bg=ACCENT, fg="#c7d2fe", font=_font(10)).pack(side="left", padx=4)

        # ---- status bar (bottom)
        self.status = tk.StringVar(value="Ready")
        tk.Label(self.root, textvariable=self.status, bg=BG, fg=MUTED, anchor="w", font=_font(9),
                 padx=16, pady=4).pack(side="bottom", fill="x")

        main = ttk.Frame(self.root, padding=(14, 14, 14, 0))
        main.pack(fill="both", expand=True)

        # ---- sidebar
        side = ttk.Frame(main, width=330)
        side.pack(side="left", fill="y", padx=(0, 14))
        side.pack_propagate(False)

        b = self._card(side, "Spectrum photo", 1)
        ttk.Button(b, text="Open image…", style="Accent.TButton", command=self.open_sample).pack(fill="x")
        self.sample_lbl = ttk.Label(b, text="No image loaded", style="Muted.TLabel")
        self.sample_lbl.pack(anchor="w", pady=(6, 0))

        b = self._card(side, "Reference  (optional)", 2,
                       "Photo of the same light WITHOUT filter, same settings: gives the real "
                       "transmission of the filter.")
        row = ttk.Frame(b, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="Load reference…", command=self.open_ref).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="✕", width=3, style="Link.TButton", command=self.clear_ref).pack(side="left", padx=(4, 0))
        self.ref_lbl = ttk.Label(b, text="No reference", style="Muted.TLabel")
        self.ref_lbl.pack(anchor="w", pady=(6, 0))

        b = self._card(side, "Wavelength scale", 3)
        self.cal_mode = tk.StringVar(value="auto")
        for txt, val in [("Automatic (from colors)", "auto"), ("From reference", "ref"),
                         ("Kept calibration", "locked"), ("Manual (two known lines)", "manual")]:
            ttk.Radiobutton(b, text=txt, variable=self.cal_mode, value=val,
                            command=self.refresh).pack(anchor="w")
        grid = ttk.Frame(b, style="Card.TFrame")
        grid.pack(fill="x", pady=(8, 0))
        self.e = {}
        for r, (pk, nk, pd, nd) in enumerate([("px1", "nm1", "", "650"), ("px2", "nm2", "", "546")]):
            ttk.Label(grid, text=f"Line {r + 1}", style="Muted.TLabel").grid(row=r, column=0, sticky="w", pady=2)
            for c, (key, default, unit) in enumerate([(pk, pd, "px"), (nk, nd, "nm")]):
                ent = ttk.Entry(grid, width=6, justify="center")
                ent.insert(0, default)
                ent.grid(row=r, column=1 + 2 * c, padx=(8, 2), pady=2)
                ttk.Label(grid, text=unit, style="Muted.TLabel").grid(row=r, column=2 + 2 * c)
                self.e[key] = ent
        ttk.Label(b, style="Muted.TLabel", wraplength=290, justify="left",
                  text="Tip: click the top image to fill in the pixel of a known line "
                       "(red laser ≈ 650 nm, green of a compact fluorescent lamp ≈ 546 nm)."
                  ).pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(b, style="Card.TFrame")
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Apply", command=self.apply_manual).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Keep current", command=self.lock_cal).pack(side="left", fill="x", expand=True, padx=(6, 0))

        b = self._card(side, "Export", 4)
        row = ttk.Frame(b, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="CSV data…", command=self.export_csv).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Figure…", command=self.export_fig).pack(side="left", fill="x", expand=True, padx=(6, 0))

        # ---- right: plot card + results card
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)

        res = tk.Frame(right, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        res.pack(side="bottom", fill="x", pady=(10, 0))
        self.text = tk.Text(res, height=7, wrap="word", font=_font(10), bg=CARD, fg=INK, relief="flat",
                            padx=14, pady=10, spacing1=2, spacing3=2, cursor="arrow")
        self.text.pack(fill="x")
        self.text.tag_configure("h", font=_font(10, "bold"), foreground=ACCENT_D)
        self.text.tag_configure("warn", foreground=WARN)
        self.text.tag_configure("info", foreground=MUTED)

        plot = tk.Frame(right, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        plot.pack(fill="both", expand=True)
        self.fig = Figure(figsize=(11, 6.5), dpi=100, facecolor=CARD)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot)
        tb = NavigationToolbar2Tk(self.canvas, plot, pack_toolbar=False)
        tb.config(background=CARD)
        for w in tb.winfo_children():
            try:
                w.config(background=CARD)
            except tk.TclError:
                pass
        tb.update()
        tb.pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._on_click)
        self._placeholder()

    def _placeholder(self):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.axis("off")
        # rainbow band as a visual cue
        strip = nm_to_rgb(np.linspace(380, 750, 300))[None]
        ax.imshow(strip, extent=[0.2, 0.8, 0.60, 0.66], aspect="auto", alpha=0.85,
                  transform=ax.transAxes)
        ax.text(0.5, 0.50, "Drop a spectrum photo here" if HAS_DND else "Open a spectrum photo",
                ha="center", va="center", fontsize=20, color=INK, fontweight="bold", transform=ax.transAxes)
        ax.text(0.5, 0.42, 'or click  “Open image…”  in step 1', ha="center", va="center",
                fontsize=12, color=MUTED, transform=ax.transAxes)
        if not HAS_DND:
            ax.text(0.5, 0.35, "(drag-and-drop unavailable: pip install tkinterdnd2)",
                    ha="center", va="center", fontsize=9, color=MUTED, transform=ax.transAxes)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        self.canvas.draw()
        self._say([("Getting started", "h"),
                   ("\n1. Open a photo of a spectrum (light seen through a diffraction grating).\n"
                    "2. Optionally load a reference photo without filter to get the filter transmission.\n"
                    "3. Check the wavelength scale, then export your results.", None)])

    def _say(self, parts):
        """parts: a string, or a list of (text, tag)."""
        if isinstance(parts, str):
            parts = [(parts, None)]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for t, tag in parts:
            self.text.insert("end", t, tag or ())
        self.text.configure(state="disabled")

    # ------------------------------------------------------------------ loading
    def _on_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        if not paths:
            return
        self.load_sample(paths[0])
        if len(paths) > 1:
            self.load_ref(paths[1])

    def open_sample(self):
        p = filedialog.askopenfilename(title="Spectrum photo", filetypes=IMG_TYPES)
        if p:
            self.load_sample(p)

    def open_ref(self):
        p = filedialog.askopenfilename(title="Reference: same setup, NO filter", filetypes=IMG_TYPES)
        if p:
            self.load_ref(p)

    def _load(self, path):
        self.status.set(f"Loading {Path(path).name}…")
        self.root.update_idletasks()
        try:
            return Loaded(path)
        except Exception as ex:
            self.status.set("Error while loading the image")
            messagebox.showerror("Error", f"Unable to read the image:\n{path}\n\n{ex}")
            return None

    def load_sample(self, path):
        obj = self._load(path)
        if obj:
            self.sample = obj
            self.sample_lbl.config(text="✓ " + obj.path.name, foreground=GOOD)
            self.refresh()

    def load_ref(self, path):
        obj = self._load(path)
        if obj:
            self.ref = obj
            self.ref_lbl.config(text="✓ " + obj.path.name, foreground=GOOD)
            if self.cal_mode.get() == "auto":
                self.cal_mode.set("ref")
            self.refresh()

    def clear_ref(self):
        self.ref = None
        self.ref_lbl.config(text="No reference", foreground=MUTED)
        if self.cal_mode.get() == "ref":
            self.cal_mode.set("auto")
        self.refresh()

    # ------------------------------------------------------------------ calibration
    def apply_manual(self):
        if not self.sample:
            messagebox.showinfo("Calibration", "Open a spectrum photo first.")
            return
        try:
            v = {k: float(self.e[k].get().replace(",", ".")) for k in self.e}
            self.manual_cal = S.calibrate_manual(v["px1"], v["nm1"], v["px2"], v["nm2"], self.sample.profile)
        except Exception as ex:
            messagebox.showerror("Calibration", f"Invalid values: {ex}")
            return
        self.cal_mode.set("manual")
        self.refresh()

    def lock_cal(self):
        if self.sample and self.sample.cal:
            self.locked_cal = self.sample.cal
            self.cal_mode.set("locked")
            self.status.set("Calibration kept: it will be reused for the next images.")
            self.refresh()

    def _choose_cal(self, obj):
        mode = self.cal_mode.get()
        if mode == "manual" and self.manual_cal:
            return self.manual_cal
        if mode == "locked" and self.locked_cal:
            return self.locked_cal
        if mode == "ref" and self.ref and self.ref.auto_cal:
            return self.ref.auto_cal
        return obj.auto_cal

    def _on_click(self, event):
        if event.inaxes is getattr(self, "ax_img", None) and event.xdata is not None:
            x = int(round(event.xdata))
            nm = f" ≈ {self.sample.cal.nm(x):.0f} nm (current calibration)" if self.sample and self.sample.cal else ""
            target = "px1" if not self.e["px1"].get() or self.e["px2"].get() else "px2"
            self.e[target].delete(0, "end")
            self.e[target].insert(0, str(x))
            self.status.set(f"Pixel {x}{nm}  →  copied to “{target}” in the wavelength scale")

    # ------------------------------------------------------------------ computation + display
    def refresh(self):
        if not self.sample:
            return
        s = self.sample
        s.cal = self._choose_cal(s)
        parts = []
        if s.cal is None:
            parts.append(("Unable to estimate wavelengths automatically (too few distinct colors). "
                          "Use the manual calibration or a reference without filter.\n", "warn"))
            s.cal = S.Calibration(slope=300 / s.profile.width, offset=400, method="none (arbitrary axis)")
        s.analysis = S.analyze(s.profile, s.cal, s.info)
        trans, note = None, None
        if self.ref:
            r = self.ref
            r.cal = r.auto_cal if self.cal_mode.get() in ("auto", "ref") else s.cal
            if r.cal is None:
                r.cal = s.cal
            r.analysis = S.analyze(r.profile, r.cal, r.info)
            trans, note = S.transmission(s.analysis, s.info, r.analysis, r.info)
        self._draw(s, trans)
        parts.append(("Results\n", "h"))
        parts.append((S.summary_text(s.analysis, s.cal, s.info, s.path.name), None))
        if s.profile.flipped:
            parts.append(("\nImage flipped to display blue on the left and red on the right.", "info"))
        if self.ref:
            parts.append((f"\n\nReference: {self.ref.path.name}", "h"))
            if note:
                parts.append(("\n" + note, "warn"))
            if trans is not None and np.isfinite(trans).any():
                ok = np.isfinite(trans) & (s.analysis.nm > 400) & (s.analysis.nm < 700)
                if ok.any():
                    t = np.where(ok, trans, -1)
                    parts.append((f"\nMax transmission: {np.nanmax(t):.0%} near {s.analysis.nm[np.argmax(t)]:.0f} nm"
                                  f"  |  bands > 50%: " + (", ".join(f"{a:.0f}-{b:.0f} nm" for a, b in _ranges(
                                      s.analysis.nm, ok & (trans > 0.5))) or "none"), None))
        self._say(parts)
        self.status.set(f"{s.path.name} — wavelength scale: {s.cal.method}")

    def _style_ax(self, ax):
        ax.set_facecolor(CARD)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(LINE)
        ax.tick_params(colors=MUTED, labelsize=9, length=3)
        ax.xaxis.label.set_color(MUTED)
        ax.yaxis.label.set_color(MUTED)
        ax.grid(color="#eef0f4", lw=0.8)
        ax.set_axisbelow(True)

    def _draw(self, s, trans):
        a = s.analysis
        self.fig.clear()
        n = 3 if trans is not None else 2
        gs = self.fig.add_gridspec(n, 1, height_ratios=[1, 2.4] + ([1.6] if n == 3 else []), hspace=0.55,
                                   top=0.93, bottom=0.09, left=0.07, right=0.97)

        # 1. image (blue on the left) + band used
        ax = self.ax_img = self.fig.add_subplot(gs[0])
        img = s.rgb[:, ::-1] if s.profile.flipped else s.rgb
        ax.imshow(img, aspect="auto")
        r0, r1 = s.profile.band
        ax.axhline(r0, color="w", lw=1.2, ls="--")
        ax.axhline(r1, color="w", lw=1.2, ls="--")
        ax.set_title("Photo — averaged between the dashed lines · click to read a pixel", fontsize=9,
                     color=MUTED, loc="left")
        ax.set_yticks([])
        ax.tick_params(labelsize=8, colors=MUTED)
        for sp in ax.spines.values():
            sp.set_color(LINE)

        # 2. spectrum
        ax2 = self.fig.add_subplot(gs[1])
        self._style_ax(ax2)
        nm = a.nm
        lo, hi = max(380, np.nanmin(nm)), min(750, np.nanmax(nm))
        strip = nm_to_rgb(np.linspace(lo, hi, 300))[None]
        ax2.imshow(strip, extent=[lo, hi, 0, 1.3], aspect="auto", alpha=0.10, zorder=0)
        # intensity area filled with the colors of the visible spectrum
        inten = np.nan_to_num(a.intensity)
        poly = ax2.fill_between(nm, 0, inten, facecolor="none", lw=0)
        fill = ax2.imshow(strip, extent=[lo, hi, 0, 1.3], aspect="auto", alpha=0.75, zorder=1)
        fill.set_clip_path(poly.get_paths()[0], ax2.transData)
        for i, c in enumerate(["#ef4444", "#22c55e", "#3b82f6"]):
            ax2.plot(nm, a.channels[:, i], color=c, lw=1.0, alpha=0.55, label="RGB"[i] + " (sensor)", zorder=2)
        ax2.plot(nm, a.intensity, color=INK, lw=1.8, label="Total intensity", zorder=3)
        clip = a.clipped > 0.05
        if clip.any():
            ax2.fill_between(nm, 0, 1.3, where=clip, color="none", hatch="///", edgecolor="#9ca3af",
                             lw=0, label="Saturated")
        ax2.axvline(a.peak_nm, color=ACCENT, ls=":", lw=1.2, zorder=2)
        ax2.annotate(f"peak {a.peak_nm:.0f} nm", xy=(a.peak_nm, 1.28), xytext=(5, 0),
                     textcoords="offset points", fontsize=9, color=ACCENT_D, fontweight="bold", va="top")
        ax2.set_xlim(lo, hi)
        ax2.set_ylim(0, 1.3)
        ax2.set_xlabel(f"Wavelength (nm) — {s.cal.method}", fontsize=9)
        ax2.set_ylabel("Relative intensity", fontsize=9)
        ax2.legend(fontsize=8, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=5, frameon=False,
                   labelcolor=MUTED)
        ax2.set_title("Spectrum", fontsize=11, color=INK, loc="left", fontweight="bold")

        # 3. transmission
        if trans is not None:
            ax3 = self.fig.add_subplot(gs[2], sharex=ax2)
            self._style_ax(ax3)
            ax3.fill_between(nm, 0, np.nan_to_num(trans), color=ACCENT, alpha=0.12, lw=0)
            ax3.plot(nm, trans, color=ACCENT, lw=1.8)
            ax3.axhline(1, color="#9ca3af", lw=0.8, ls="--")
            ax3.set_ylim(0, max(1.2, np.nanpercentile(trans, 98) * 1.1 if np.isfinite(trans).any() else 1.2))
            ax3.set_ylabel("Transmission", fontsize=9)
            ax3.set_xlabel("Wavelength (nm)", fontsize=9)
            ax3.set_title(f"Filter transmission (vs {self.ref.path.name})", fontsize=11, color=INK,
                          loc="left", fontweight="bold")
        self.canvas.draw()

    # ------------------------------------------------------------------ exports
    def export_csv(self):
        if not self.sample or not self.sample.analysis:
            messagebox.showinfo("Export", "Open a spectrum photo first.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=self.sample.path.stem + "_spectrum.csv")
        if not p:
            return
        a = self.sample.analysis
        with open(p, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["nm", "intensity", "R", "G", "B", "saturated"])
            for i in range(len(a.nm)):
                w.writerow([f"{a.nm[i]:.2f}", f"{a.intensity[i]:.5f}", *(f"{v:.5f}" for v in a.channels[i]),
                            int(a.clipped[i] > 0.05)])
        self.status.set(f"Saved {p}")

    def export_fig(self):
        if not self.sample:
            messagebox.showinfo("Export", "Open a spectrum photo first.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".png", initialfile=self.sample.path.stem + "_analysis.png")
        if p:
            self.fig.savefig(p, dpi=150, bbox_inches="tight")
            self.status.set(f"Saved {p}")


def _ranges(nm, mask):
    out, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        if (not m or i == len(mask) - 1) and start is not None:
            end = i if m else i - 1
            if end - start >= 3:
                out.append((nm[start], nm[end]))
            start = None
    return out


def main():
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    app = App(root)
    if len(sys.argv) > 1:
        root.after(100, lambda: app.load_sample(sys.argv[1]))
        if len(sys.argv) > 2:
            root.after(200, lambda: app.load_ref(sys.argv[2]))
    root.mainloop()


if __name__ == "__main__":
    main()
