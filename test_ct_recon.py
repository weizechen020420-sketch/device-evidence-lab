"""Independent geometry, filter, image and offline report checks."""
from base64 import b64decode
import json
from math import fsum, inf, nan, pi
from pathlib import Path
from struct import unpack
import unittest
from xml.etree import ElementTree

import ct_recon as ct
from ct_display import chart, viewer


ROOT = Path(__file__).resolve().parent


class GeometryTests(unittest.TestCase):
    def test_central_chord_equals_diameter_times_density(self):
        disk = ct.Ellipse(.2, -.3, .5, .5, 0, .75)
        self.assertAlmostEqual(disk.projection(0, .2), .75)
        self.assertAlmostEqual(disk.projection(pi/2, -.3), .75)
        self.assertAlmostEqual(disk.projection(0, .5), .60)
        self.assertEqual(disk.projection(0, -.5), 0)

    def test_ellipse_rotation_and_translation(self):
        e = ct.Ellipse(.1, -.2, .5, .25, pi/2, 1)
        self.assertAlmostEqual(e.projection(0, .1), 1)
        self.assertAlmostEqual(e.projection(pi/2, -.2), .5)
        self.assertEqual(e.value(.1, .2), 1)
        self.assertEqual(e.value(.5, -.2), 0)

    def test_integrated_chord_mass(self):
        obj = ct.Ellipse(.03, -.11, .42, .24, .34, .86)
        for row in ct.acquire([obj], 13, bins=1025, pitch=1/512):
            self.assertAlmostEqual(fsum(row)/512, obj.a*obj.b*obj.density*pi, delta=.00012)

    def test_half_rotation_mirrors_detector_axis(self):
        e = ct.Ellipse(-.15, .22, .6, .3, -.45, .9)
        for t in (-.6, -.2, 0, .34, .7):
            self.assertAlmostEqual(e.projection(.32, t), e.projection(.32+pi, -t))

    def test_additive_cancellation(self):
        objs = [ct.Ellipse(0, 0, .6, .45, .15, x) for x in [-.5, .5]]
        self.assertFalse(any(any(row) for row in ct.acquire(objs, 10)))

    def test_invalid_geometry_and_nonfinite_input(self):
        for a in (0, -1, nan, inf):
            with self.assertRaises(ValueError):
                ct.Ellipse(0, 0, a, .5, 0, 1)
            with self.assertRaises(ValueError):
                ct.acquire([], 3, pitch=a)
        for sino in ([], [[1]*4, [1]*5], [[nan]*7], [[0]*3]):
            with self.assertRaises(ValueError):
                ct.reconstruct(sino, pitch=1)

    def test_ramp_symmetry_and_hann_coefficients(self):
        for k in range(6):
            self.assertEqual(ct.kernel(-k, .1, "Ram-Lak"), ct.kernel(k, .1, "Ram-Lak"))
        self.assertEqual(ct.kernel(0, .1, "Ram-Lak"), 2.5)
        self.assertEqual(ct.kernel(2, .1, "Ram-Lak"), 0)
        self.assertAlmostEqual(ct.kernel(0, .1, "Hann"), 1.25-5/pi**2)
        with self.assertRaises(ValueError):
            ct.kernel(0, .1, "unknown")

    def test_detector_impulse_and_half_bin_interpolation(self):
        # One view. The central spike has coefficients h(0), h(±1) at sampled offsets.
        image = ct.reconstruct([[0, 0, 1, 0, 0]], pitch=1, n=2)
        for pixel in image:
            self.assertAlmostEqual(pixel, pi*(.25-1/pi**2)/2)

    def test_blank_image_and_grid_coverage(self):
        self.assertEqual(ct.reconstruct([[0]*7], 1, 5), [0]*25)
        with self.assertRaisesRegex(ValueError, "cover"):
            ct.reconstruct([[0]*5], .08, 9)


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.truth, cls.images, cls.dense = ct.experiment()

    def test_reference_and_rounded_metrics(self):
        self.assertEqual(self.report, json.loads((ROOT/"ct-results.json").read_bytes()))
        self.assertEqual(ct.metrics(self.truth, self.truth)["rmse"], 0)
        self.assertEqual(self.truth[len(self.truth)//2], 1)

    def test_physical_scaling_and_orientation(self):
        def pixel(x, y):
            return round((ct.N-1-y*ct.N)/2)*ct.N + round((ct.N-1+x*ct.N)/2)
        dense_ramp = self.images[4]
        for x, y, expected in [(-.26, .29, .92), (-.24, -.34, .11), (.5, 0, .45)]:
            self.assertAlmostEqual(dense_ramp[pixel(x, y)], expected, delta=.045)

    def test_filter_tradeoff_and_background(self):
        runs = self.report["runs"]
        self.assertLess(runs[1]["rmse"], runs[0]["rmse"])
        self.assertLess(runs[4]["rmse"], runs[5]["rmse"])
        self.assertLess(runs[5]["background_rms"], runs[4]["background_rms"])

    def test_sparse_views_use_same_acquisition(self):
        sparse = ct.acquire(ct.PHANTOM, 12)
        for actual, expected in zip(self.dense[::9], sparse):
            self.assertLess(max(abs(x-y) for x, y in zip(actual, expected)), 1e-12)

    def test_viewer_export_has_signed_pixels_and_sinogram(self):
        html = viewer(self.report, self.truth, self.images, self.dense)
        payload = json.loads(html.split("const data=")[1].split(", $=")[0])
        self.assertEqual(len(payload["planes"]), 7)
        self.assertEqual(len(b64decode(payload["sino"])), 2*ct.BINS*max(ct.VIEWS))
        for plane, source in zip(payload["planes"], [self.truth]+self.images):
            decoded = unpack(f"<{ct.N**2}h", b64decode(plane))
            self.assertLessEqual(max(abs(i/4096-j) for i, j in zip(decoded, source)), 1/8192)
        self.assertNotIn("fetch(", html)

    def test_svg_contains_reference_and_six_comparisons(self):
        svg = ElementTree.fromstring(chart(self.report, self.truth, self.images))
        self.assertEqual(len(svg.findall("{http://www.w3.org/2000/svg}g")), 7)
        for run in self.report["runs"]:
            self.assertIn(f'{run["rmse"]:.4f}', list(svg.itertext()))


if __name__ == "__main__":
    unittest.main()
