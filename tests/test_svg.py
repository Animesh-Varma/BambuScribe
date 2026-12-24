import base64
import unittest

from backend.algorithms import process_paths_request, svg_polylines


def request(body, page='viewBox="0 0 100 100"', **settings):
    xml = f'<svg xmlns="http://www.w3.org/2000/svg" {page}>{body}</svg>'
    return dict(type='image', method='svg', image='data:image/svg+xml;base64,' +
                base64.b64encode(xml.encode()).decode(),
                bbox=dict(min_x=40, max_x=140, min_y=40, max_y=140), **settings)


def lines(body, **kwargs):
    return svg_polylines(request(body, **kwargs), 90, 90, 100, 100)


class SVGTest(unittest.TestCase):
    def test_curves_and_separate_subpaths(self):
        a, b = lines('<path d="M10 10 c0 30 20 30 20 0 s20 -10 20 0 '
                     'q10 20 20 0 t20 0 M30 50 A20 20 0 0 0 70 50 Z"/>')
        self.assertGreater(len(a), 10)
        self.assertGreater(len(b), 10)
        self.assertEqual(b[0], b[-1])

    def test_shapes(self):
        paths = lines('<rect x="5" y="5" width="10" height="15" rx="2"/>'
                      '<circle cx="35" cy="35" r="10"/><ellipse cx="60" cy="60" rx="20" ry="5"/>'
                      '<polygon points="1,1 2,2 2,3"/><polyline points="1,2 2,3 3,4"/>'
                      '<line x1="1" y1="2" x2="3" y2="4"/>')
        self.assertEqual(len(paths), 6)
        for path in paths[:4]:
            self.assertAlmostEqual(path[0]['x'], path[-1]['x'])
            self.assertAlmostEqual(path[0]['y'], path[-1]['y'])

    def test_layers_and_transforms(self):
        paths = lines('<g id="first"><path d="M0 0H10"/></g>'
                      '<g id="second" transform="translate(10,20)"><g transform="scale(2)">'
                      '<path d="M0 0h10"/><path display="none" d="M0 0V10"/></g></g>',
                      svg_layer='second', page='width="100" height="100"')
        self.assertEqual(paths, [[dict(x=50, y=120), dict(x=70, y=120)]])

    def test_clone(self):
        paths = lines('<defs><path id="p" d="M0 0 L10 10"/></defs><use href="#p" x="5"/>')
        self.assertEqual(paths[0][0], dict(x=45, y=140))

    def test_clipping(self):
        paths, outside, msg = process_paths_request(request('<path d="M-50 50H150"/>'))
        self.assertEqual(msg, 'Success')
        self.assertTrue(outside)
        self.assertEqual(paths, [[dict(x=40, y=90), dict(x=140, y=90)]])

    def test_unsupported(self):
        for body in ('<text>Title</text>', '<image href="file:///tmp/image.png"/>'):
            with self.assertRaisesRegex(ValueError, 'paths'):
                lines(body)
