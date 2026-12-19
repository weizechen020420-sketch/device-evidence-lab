"""Parallel-beam CT with analytic projections and a spatial filtered backprojection.

Educational phantom only. All coordinates, distances and intensities use arbitrary
units. No patient data, scanner inputs, external services or numerical packages.
"""
import argparse
from dataclasses import dataclass
from math import cos, floor, fsum, isfinite, pi, radians, sin, sqrt
import json
from operator import mul
from pathlib import Path
import sys


@dataclass(frozen=True)
class Ellipse:
    x: float
    y: float
    a: float
    b: float
    angle: float
    density: float

    def __post_init__(self):
        if not all(map(isfinite, vars(self).values())) or min(self.a, self.b) <= 0:
            raise ValueError("Expected finite parameters and positive semi-axes")

    def value(self, x, y):
        u, v = x - self.x, y - self.y
        c, s = cos(self.angle), sin(self.angle)
        inside = ((u*c + v*s)/self.a)**2 + ((v*c - u*s)/self.b)**2 <= 1
        return self.density if inside else 0.0

    def projection(self, theta, t):
        """Exact weighted chord for the ray x cos(theta) + y sin(theta) = t."""
        offset = t - self.x*cos(theta) - self.y*sin(theta)
        q = theta - self.angle
        radius = sqrt((self.a*cos(q))**2 + (self.b*sin(q))**2)
        return (2*self.a*self.b*self.density/radius *
                sqrt(max(0.0, 1.0 - (offset/radius)**2)))


# Additive inserts in a uniform disk. The three beads on y=0 make a resolution target.
PHANTOM = (
    Ellipse(0, 0, .81, .81, 0, .45),
    Ellipse(-.26, .29, .31, .125, radians(28), .47),
    Ellipse(.27, .29, .19, .19, 0, -.31),
    Ellipse(.27, .29, .08, .08, 0, .64),
    Ellipse(-.24, -.34, .14, .18, radians(-12), -.34),
    Ellipse(.24, -.35, .29, .085, radians(-22), .26),
    Ellipse(-.26, 0, .062, .062, 0, .55),
    Ellipse(0, 0, .038, .038, 0, .55),
    Ellipse(.26, 0, .021, .021, 0, .55),
)
N, BINS, PITCH = 113, 193, 1/64
VIEWS = (12, 36, 108)
FILTERS = ("Ram-Lak", "Hann")


def grid(n):
    """Row-major pixel centers over a square, with positive y pointing up."""
    if type(n) is not int or n < 2:
        raise ValueError("Bad image size")
    return [((2*i + 1 - n)/n, (n - 1 - 2*j)/n) for j in range(n) for i in range(n)]


def acquire(objects, views, bins=BINS, pitch=PITCH):
    if (type(views) is not int or views < 1 or type(bins) is not int
            or bins < 3 or not isfinite(pitch) or pitch <= 0):
        raise ValueError("Bad acquisition geometry")
    offsets = [(i - (bins-1)/2)*pitch for i in range(bins)]
    objects = tuple(objects)
    return [[fsum(obj.projection(j*pi/views, t) for obj in objects)
             for t in offsets] for j in range(views)]


def kernel(lag, pitch, name):
    """Discrete ramp with integration pitch included. Hann is a 3-tap convolution."""
    def ramp(k):
        if k == 0:
            return .25/pitch
        return -1/(pi*pi*pitch*k*k) if k % 2 else 0.0
    if name == "Ram-Lak":
        return ramp(lag)
    if name == "Hann":
        return .25*ramp(lag-1) + .5*ramp(lag) + .25*ramp(lag+1)
    raise ValueError("Unknown filter")


def reconstruct(sino, pitch=PITCH, n=N, name="Ram-Lak"):
    """Uniform views in [0, pi). Zero-extended linear convolution, then interpolation."""
    points = grid(n)
    if not sino or not isfinite(pitch) or pitch <= 0:
        raise ValueError("Missing views or invalid pitch")
    bins = len(sino[0])
    if any(len(row) != bins or not all(map(isfinite, row)) for row in sino):
        raise ValueError("Inconsistent or nonfinite detector samples")
    center = (bins-1)/2
    if center*pitch <= sqrt(2)*(1-1/n):
        raise ValueError("Detector does not cover the reconstruction grid")
    weights = [kernel(k, pitch, name) for k in range(1-bins, bins)]
    image = [0.0] * len(points)
    for j, row in enumerate(sino):
        # Symmetric kernel. A moving slice gives the lags -i through bins-1-i.
        filt = [fsum(map(mul, weights[bins-1-i:2*bins-1-i], row))
                for i in range(bins)]
        theta = j*pi/len(sino)
        cx, cy = cos(theta)/pitch, sin(theta)/pitch
        for k, (x, y) in enumerate(points):
            u = center + x*cx + y*cy
            left = floor(u)
            image[k] += filt[left] + (u-left)*(filt[left+1]-filt[left])
    return [v*pi/len(sino) for v in image]


def reference(n=N):
    return [fsum(obj.value(x, y) for obj in PHANTOM) for x, y in grid(n)]


def metrics(image, truth, n=N):
    if len(image) != n*n or len(truth) != n*n:
        raise ValueError("Grid length mismatch")
    err = [(v-t)**2 for v, t in zip(image, truth)]
    bg = [e for e, (x, y) in zip(err, grid(n)) if .86**2 <= x*x+y*y <= .98**2]
    if not bg or not all(map(isfinite, err)):
        raise ValueError("Invalid errors or no background samples")
    return {"rmse": round(sqrt(fsum(err)/len(err)), 6),
            "background_rms": round(sqrt(fsum(bg)/len(bg)), 6)}


def experiment():
    truth = reference()
    dense = acquire(PHANTOM, max(VIEWS))
    runs, images = [], []
    for views in VIEWS:
        sino = dense[::len(dense)//views]
        for name in FILTERS:
            img = reconstruct(sino, name=name)
            runs.append({"views": views, "filter": name, **metrics(img, truth)})
            images.append(img)
    report = {"synthetic": True, "pixels_per_side": N, "detectors": BINS,
              "pitch": PITCH, "views_span_degrees": "[0, 180)", "runs": runs}
    return report, truth, images, dense


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Create or reuse an empty directory for the report and plots")
    parser.add_argument("--check", action="store_true", help="Check the rounded reference results")
    args = parser.parse_args(argv)
    if args.out and args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        parser.error("Choose an empty output directory")
    report, truth, images, dense = experiment()
    raw = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.check:
        saved = Path(__file__).with_name("ct-results.json").read_text(encoding="utf-8")
        if raw != saved:
            print("CT metrics differ from ct-results.json", file=sys.stderr)
            return 1
    if args.out:
        from ct_display import chart, viewer
        output = {"ct-results.json": raw, "ct-comparison.svg": chart(report, truth, images),
                  "ct-viewer.html": viewer(report, truth, images, dense)}
        args.out.mkdir(parents=True, exist_ok=True)
        for file, data in output.items():
            with (args.out / file).open("x", encoding="utf-8") as stream:
                stream.write(data)
    sys.stdout.write(raw)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
