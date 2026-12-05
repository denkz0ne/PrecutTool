import unittest

from bf_highlight.layout_geometry import Frame, LayerMapping, Rect, resolve_layer


class LayoutGeometryTests(unittest.TestCase):
    def setUp(self):
        self.source = Frame(1920, 1080)
        self.canvas = Frame(1080, 1920)
        self.roi = Rect(0.125, 0.125, 0.5, 0.25)
        self.box = Rect(0, 0.25, 1, 0.5)

    def test_stretch_keeps_independent_rectangles(self):
        result = resolve_layer(self.source, self.canvas, self.roi, self.box, "stretch")
        self.assertEqual(result, LayerMapping(Rect(240, 135, 960, 270), Rect(0, 480, 1080, 960)))

    def test_contain_uses_pixel_aspect_and_bottom_anchor(self):
        source = Frame(1440, 1080, 4 / 3)
        result = resolve_layer(source, self.canvas, self.roi, self.box, "contain", (0, 1))
        self.assertEqual(result.source, Rect(180, 135, 720, 270))
        self.assertEqual(result.destination, Rect(0, 1136.25, 1080, 303.75))

    def test_cover_samples_only_inside_roi_and_honors_right_anchor(self):
        result = resolve_layer(self.source, self.canvas, self.roi, self.box, "cover", (1, 0))
        self.assertEqual(result.source, Rect(896.25, 135, 303.75, 270))
        self.assertEqual(result.destination, Rect(0, 480, 1080, 960))

    def test_cover_maps_to_the_same_framing_at_different_source_sizes(self):
        first = resolve_layer(self.source, self.canvas, self.roi, self.box, "cover")
        second = resolve_layer(Frame(2560, 1440), self.canvas, self.roi, self.box, "cover")
        self.assertAlmostEqual(first.source.x / 1920, second.source.x / 2560)
        self.assertAlmostEqual(first.source.height / 1080, second.source.height / 1440)
        self.assertEqual(first.destination, second.destination)

    def test_rejects_bad_geometry(self):
        for roi in (Rect(0.8, 0, 0.3, 1), Rect(0, 0, 0, 1), Rect(float("nan"), 0, 1, 1)):
            with self.subTest(roi=roi), self.assertRaises(ValueError):
                resolve_layer(self.source, self.canvas, roi, self.box, "cover")
        with self.assertRaises(ValueError):
            resolve_layer(self.source, self.canvas, self.roi, self.box, "cover", (0, 2))
        with self.assertRaises(ValueError):
            Frame(1920, 1080, float("inf"))

class OutputOverflowTests(unittest.TestCase):
    def test_native_qhd_scale_clips_canvas_without_repositioning(self):
        source = Frame(2560, 1440)
        canvas = Frame(1080, 1920)
        roi = Rect(0, 0, 1, 1)
        result = resolve_layer(
            source, canvas, roi,
            Rect(-740 / 1080, 240 / 1920, 2560 / 1080, 1440 / 1920),
            "contain", clip_to_canvas=True,
        )
        self.assertAlmostEqual(result.source.x, 740)
        self.assertAlmostEqual(result.source.width, 1080)
        self.assertAlmostEqual(result.destination.x, 0)
        self.assertAlmostEqual(result.destination.width, 1080)
        self.assertAlmostEqual(result.destination.height, 1440)

    def test_output_overflow_preserves_a_left_aligned_layer(self):
        box = Rect(0, 0.25, 1.5, 0.5)
        result = resolve_layer(
            Frame(2400, 1200), Frame(1000, 2000), Rect(0, 0, 1, 1),
            box, "stretch", clip_to_canvas=True,
        )
        self.assertEqual(result.source, Rect(0, 0, 1600, 1200))
        self.assertEqual(result.destination, Rect(0, 500, 1000, 1000))
