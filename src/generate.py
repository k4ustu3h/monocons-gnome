#!/usr/bin/env python3

import os
import re
import shutil
import json
import xml.etree.ElementTree as ET

THEME_NAME = "monocons"

BASE_DIR = "base/scalable/apps"
THEME_DIR = os.path.expanduser(f"~/.local/share/icons/{THEME_NAME}")
OUTPUT_DIR = os.path.join(THEME_DIR, "scalable/apps")
MAP_FILE = "icon_map.json"
INDEX_FILE = "index.theme"

SQUIRCLE_PATH = "M176 102c0 22.358 0 33.538-3.511 42.406a50 50 0 0 1-28.083 28.083C135.538 176 124.358 176 102 176H90c-22.358 0-33.538 0-42.406-3.511a50 50 0 0 1-28.083-28.083C16 135.538 16 124.358 16 102V90c0-22.358 0-33.538 3.511-42.406a50 50 0 0 1 28.083-28.083C56.462 16 67.642 16 90 16h12c22.358 0 33.538 0 42.406 3.511a50 50 0 0 1 28.083 28.083C176 56.462 176 67.642 176 90z"

CANVAS_SIZE = 192
INNER_SIZE = 118

COLORS_CSS = os.path.expanduser("~/.config/gtk-4.0/colors.css")
GTK_CSS = os.path.expanduser("~/.config/gtk-4.0/gtk.css")

XLINK_NS = "{http://www.w3.org/1999/xlink}"

ALLOWED_TAGS = {
    "path",
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "g",
    "defs",
    "use",
    "symbol",
    "mask",
    "clipPath",
    "style",
    "linearGradient",
    "radialGradient",
}

INHERITABLE_ATTRS = (
    "fill",
    "fill-rule",
    "fill-opacity",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "stroke-dasharray",
    "stroke-dashoffset",
    "stroke-opacity",
    "clip-rule",
    "color",
    "style",
)


def get_primary_color():
    """Extracts the --primary CSS variable from colors.css."""
    if os.path.exists(COLORS_CSS):
        with open(COLORS_CSS) as f:
            match = re.search(r"--primary:\s*(#[0-9a-fA-F]+);?", f.read())
            if match:
                return match.group(1)
    return None


def get_gtk_color(name):
    """Extracts standard @define-color GTK variables from gtk.css."""
    if not os.path.exists(GTK_CSS):
        return None

    with open(GTK_CSS) as f:
        match = re.search(rf"@define-color {name} (#[0-9a-fA-F]+);", f.read())

    return match.group(1) if match else None


def get_accent():
    """Cascades through colors.css, then gtk.css, then the hardcoded fallback."""
    return get_primary_color() or get_gtk_color("accent_color") or "#7f5af0"


def get_background():
    return get_gtk_color("window_bg_color") or "#2e2e2e"


def strip_namespace(root):
    for elem in root.iter():
        if "}" in elem.tag:
            elem.tag = elem.tag.split("}", 1)[1]

        for attr in list(elem.attrib.keys()):
            if attr.startswith(XLINK_NS):
                elem.attrib["xlink:" + attr[len(XLINK_NS) :]] = elem.attrib.pop(attr)
            elif attr.startswith("{"):
                # Drop editor-specific namespaced attributes (e.g., inkscape:*, sodipodi:*)
                elem.attrib.pop(attr)


def recolor_value(val, fg):
    v = val.strip().lower()
    if v in ("none", "transparent", "inherit") or v.startswith("url("):
        return val
    return fg


def recolor_css(css_text, fg):
    def repl(match):
        prop, val = match.group(1), match.group(2)
        return f"{prop}: {recolor_value(val, fg)}"

    return re.sub(r"(?i)\b(fill|stroke|stop-color)\s*:\s*([^;}\n]+)", repl, css_text)


def recolor_element(elem, fg):
    for attr in ("fill", "stroke"):
        if attr in elem.attrib:
            elem.attrib[attr] = recolor_value(elem.attrib[attr], fg)

    if "style" in elem.attrib:
        parts = []
        for prop in elem.attrib["style"].split(";"):
            prop = prop.strip()
            if not prop or ":" not in prop:
                continue
            k, v = prop.split(":", 1)
            if k.strip().lower() in ("fill", "stroke", "stop-color"):
                v = recolor_value(v, fg)
            parts.append(f"{k.strip()}:{v.strip()}")
        elem.attrib["style"] = ";".join(parts)

    if elem.tag == "style" and elem.text:
        elem.text = recolor_css(elem.text, fg)

    if elem.tag == "stop":
        if "stop-color" in elem.attrib:
            elem.attrib["stop-color"] = recolor_value(elem.attrib["stop-color"], fg)
        elif "stop-color" not in elem.attrib.get("style", "").lower():
            elem.attrib["stop-color"] = fg


def recolor_tree(elem, fg):
    # Leave <mask> contents untouched since luminance (white/black) controls visibility
    if elem.tag == "mask":
        return
    recolor_element(elem, fg)
    for child in elem:
        recolor_tree(child, fg)


def parse_dimension(val, default=192.0):
    if not val:
        return default
    match = re.match(r"\s*([0-9.]+)", val)
    return float(match.group(1)) if match else default


def parse_viewbox(root):
    viewbox = root.attrib.get("viewBox")
    if viewbox:
        parts = list(map(float, viewbox.replace(",", " ").split()))
        if len(parts) == 4:
            return parts[0], parts[1], parts[2], parts[3]

    w = parse_dimension(root.attrib.get("width"), 192.0)
    h = parse_dimension(root.attrib.get("height"), 192.0)
    return 0.0, 0.0, w, h


def extract_svg_data(svg_path, fg):
    tree = ET.parse(svg_path)
    root = tree.getroot()
    strip_namespace(root)

    min_x, min_y, width, height = parse_viewbox(root)

    # Preserve inheritable attributes from root <svg> (e.g., fill="none" stroke="#000")
    recolor_element(root, fg)
    root_attrs = {a: root.attrib[a] for a in INHERITABLE_ATTRS if a in root.attrib}
    root_attrs.setdefault("fill", fg)

    for child in root:
        recolor_tree(child, fg)

    elements = [
        ET.tostring(child, encoding="unicode")
        for child in root
        if child.tag in ALLOWED_TAGS
    ]

    return "\n".join(elements), min_x, min_y, width, height, root_attrs


def build_icon(path_data, bg, min_x, min_y, orig_w, orig_h, root_attrs):
    scale = INNER_SIZE / max(orig_w, orig_h)
    offset_x = (CANVAS_SIZE - orig_w * scale) / 2 - min_x * scale
    offset_y = (CANVAS_SIZE - orig_h * scale) / 2 - min_y * scale

    g_attrs = " ".join(
        f'{k}="{v.replace(chr(34), "&quot;")}"' for k, v in root_attrs.items()
    )

    return f"""<svg viewBox="0 0 {CANVAS_SIZE} {CANVAS_SIZE}" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
  <path fill="{bg}" d="{SQUIRCLE_PATH}"/>
  <g {g_attrs} transform="translate({offset_x},{offset_y}) scale({scale})">
    {path_data}
  </g>
</svg>
"""


def generate_theme():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    shutil.copy(INDEX_FILE, THEME_DIR)

    if not os.path.exists(MAP_FILE):
        print(f"Error: Map file '{MAP_FILE}' not found. Cannot generate theme.")
        return

    with open(MAP_FILE, "r") as f:
        icon_map = json.load(f)

    # DEVELOPER WARNING: Check if there are SVGs in base/ not listed in the JSON map
    base_svgs = {
        f.replace(".svg", "") for f in os.listdir(BASE_DIR) if f.endswith(".svg")
    }
    mapped_svgs = set(icon_map.keys())
    unmapped = base_svgs - mapped_svgs

    if unmapped:
        print(f"Warning: Found {len(unmapped)} untracked SVG(s) in base folder:")
        for u in unmapped:
            print(f"  - {u}.svg (Add to icon_map.json to generate)")
        print("-" * 40)

    fg = get_accent()
    bg = get_background()

    # Generate SVGs and Symlinks directly from the JSON map
    for master_icon, aliases in icon_map.items():
        master_file = f"{master_icon}.svg"
        src_path = os.path.join(BASE_DIR, master_file)
        dst_path = os.path.join(OUTPUT_DIR, master_file)

        if not os.path.exists(src_path):
            print(
                f"Warning: '{master_file}' is in icon_map but missing from base directory."
            )
            continue

        # 1. Generate master SVG
        paths, min_x, min_y, w, h, root_attrs = extract_svg_data(src_path, fg)
        with open(dst_path, "w") as f:
            f.write(build_icon(paths, bg, min_x, min_y, w, h, root_attrs))
        print(f"generated {master_file}")

        # 2. Create symlinks for aliases
        for alias in aliases:
            alias_file = f"{alias}.svg"
            alias_path = os.path.join(OUTPUT_DIR, alias_file)

            if os.path.lexists(alias_path):
                os.remove(alias_path)

            os.symlink(master_file, alias_path)
            print(f"  -> linked {alias_file}")


def main():
    print("Building monocons...")
    generate_theme()
    print("\nmonocons generated successfully")


if __name__ == "__main__":
    main()
