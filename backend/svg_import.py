"""Convert SVG geometry to pen strokes using Inkscape Python modules."""
import json
import math
import sys
import os

extensions = os.environ.get('INKSCAPE_EXTENSIONS')
if extensions:
    sys.path.insert(0, extensions)
elif sys.platform == 'linux':
    sys.path.append('/usr/share/inkscape/extensions')
try:
    import inkex
    from inkex.bezier import cspsubdiv
    from inkex.elements._parser import NodeBasedLookup
    from lxml import etree
except ImportError:
    sys.exit('SVG import requires Inkscape with inkex and lxml. See the README for setup.')


def convert(xml, layer, cx, cy, width, height, percent, rotation):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    parser.set_element_class_lookup(NodeBasedLookup())
    root = etree.fromstring(xml, parser)
    if not isinstance(root, inkex.SvgDocumentElement):
        raise ValueError('Expected an SVG document with the standard SVG namespace.')
    if root.getroottree().docinfo.internalDTD and root.getroottree().docinfo.internalDTD.entities():
        raise ValueError('SVG entities are unsupported.')
    x0, y0, w, h = root.get_viewbox()
    if 'viewBox' not in root.attrib:
        w, h = root.viewport_width, root.viewport_height
    if w <= 0 or h <= 0:
        raise ValueError('SVG needs a valid viewBox or page dimensions.')
    angle = math.radians(rotation)
    c, s = math.cos(angle), math.sin(angle)
    scale = percent / 100 * min(width / (abs(c)*w + abs(s)*h),
                                height / (abs(s)*w + abs(c)*h))
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('Invalid SVG scale.')
    placement = inkex.Transform()
    placement.add_translate(cx, cy)
    placement.add_scale(scale, -scale)
    placement.add_rotate(rotation)
    placement.add_translate(-x0 - w/2, -y0 - h/2)
    ids = {el.get('id'): el for el in root.iter() if el.get('id')}
    paths = []

    def visit(node, parent, refs=()):
        if not isinstance(node.tag, str):
            return
        kind = etree.QName(node).localname
        if kind in ('defs', 'title', 'desc', 'metadata', 'namedview', 'style',
                    'script', 'clipPath', 'mask', 'pattern', 'marker', 'linearGradient',
                    'radialGradient', 'filter') or (kind == 'symbol' and not refs):
            return
        if not isinstance(node, inkex.BaseElement):
            return
        style = node.specified_style()
        if (style.get('display') == 'none' or style.get('visibility') in ('hidden', 'collapse')
                or float(style.get('opacity', 1)) == 0):
            return
        for attr in ('clip-path', 'mask'):
            if style.get(attr, node.get(attr, 'none')) != 'none':
                raise ValueError('Apply SVG clips and masks to paths before importing.')
        matrix = parent @ node.transform
        if node is root or kind in ('g', 'a', 'symbol'):
            for child in node:
                if node is root and layer and child.get('id') != layer:
                    continue
                visit(child, matrix, refs)
        elif kind == 'use':
            href = node.get('href') or node.get(inkex.addNS('href', 'xlink'), '')
            if not href.startswith('#') or href[1:] not in ids or href in refs:
                raise ValueError('Expand external or recursive SVG references before importing.')
            matrix.add_translate(node.to_dimensionless(node.get('x', '0')),
                                 node.to_dimensionless(node.get('y', '0')))
            visit(ids[href[1:]], matrix, refs + (href,))
        elif kind in ('path', 'line', 'polyline', 'polygon', 'circle', 'ellipse', 'rect'):
            if style.get('stroke', 'none') == 'none' and style.get('fill') == 'none':
                return
            if kind == 'polyline':
                # Preserve the supplied vertices without converting lines to cubics.
                points = [matrix.apply_to_point(pt) for pt in node.path.end_points]
                if len(points) > 1:
                    paths.append([{'x': x, 'y': y} for x, y in points])
                return
            curves = node.path.to_absolute().transform(matrix).to_superpath()
            # Subdivide in physical millimeters, keeping each moveto separate.
            cspsubdiv(curves, 0.025)
            for subpath in curves:
                if len(subpath) > 1:
                    paths.append([{'x': x, 'y': y} for _, (x, y), _ in subpath])
        else:
            raise ValueError(f'Convert SVG {kind} elements to paths before importing.')

    visit(root, placement)
    if not paths:
        raise ValueError('No visible vector paths in this SVG selection.')
    return paths


if __name__ == '__main__':
    try:
        result = convert(sys.stdin.buffer.read(), sys.argv[1], *map(float, sys.argv[2:]))
        print(json.dumps(result, allow_nan=False))
    except Exception as exc:
        sys.exit(f'SVG import failed. {exc}')
