import re
from xml.etree import ElementTree

SVG_NS = "http://www.w3.org/2000/svg"
MAX_SVG_SIZE = 20_000
ALLOWED_TAGS = {"svg", "g", "defs", "marker", "rect", "circle", "ellipse", "line", "polyline",
                "polygon", "path", "text", "tspan"}
ALLOWED_ATTRIBUTES = {
    "viewBox", "width", "height", "x", "y", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2",
    "points", "d", "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap",
    "stroke-linejoin", "opacity", "fill-opacity", "stroke-opacity", "transform", "font-size",
    "font-family", "font-weight", "text-anchor", "dominant-baseline", "id", "marker-end",
    "marker-start", "markerWidth", "markerHeight", "refX", "refY", "orient", "markerUnits",
}
SAFE_VALUE = re.compile(r"^[\w\s.,#%()\-+:/]*$")
LOCAL_URL = re.compile(r"url\(#[\w-]+\)")


def sanitize_svg(source: str | None) -> str | None:
    """Return a re-serialized SVG limited to drawing primitives, or None if it is not safe."""
    if not source or len(source) > MAX_SVG_SIZE or "<!" in source or "<?" in source:
        return None
    try:
        root = ElementTree.fromstring(source.strip())
    except ElementTree.ParseError:
        return None
    if root.tag != f"{{{SVG_NS}}}svg" and root.tag != "svg":
        return None
    nodes = 0
    for element in root.iter():
        nodes += 1
        tag = element.tag.removeprefix(f"{{{SVG_NS}}}") if isinstance(element.tag, str) else None
        if nodes > 400 or tag not in ALLOWED_TAGS:
            return None
        element.tag = tag
        for name in list(element.attrib):
            value = element.attrib[name]
            if name not in ALLOWED_ATTRIBUTES or not SAFE_VALUE.fullmatch(value) or len(value) > 2000:
                return None
            if "url(" in value.lower() and not LOCAL_URL.fullmatch(value.strip()):
                return None
        if tag not in {"text", "tspan"}:
            element.text = None
        element.tail = None
        if tag in {"text", "tspan"} and element.text and len(element.text) > 300:
            return None
    root.set("xmlns", SVG_NS)
    if "viewBox" not in root.attrib:
        return None
    root.attrib.pop("width", None)
    root.attrib.pop("height", None)
    # ElementTree would prefix a namespace; the attribute is set manually so serialization stays plain.
    result = ElementTree.tostring(root, encoding="unicode")
    return result if len(result) <= MAX_SVG_SIZE else None
