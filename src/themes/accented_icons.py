# SPDX-License-Identifier: GPL-3.0-or-later

import colorsys
import os
import re
from pathlib import Path

from gi.repository import Gdk, Gio, GLib


THEME_NAME = "Rewaita-Accent"
REFRESH_THEME_NAME = "Rewaita-Accent-Refresh"
APP_ICON_REFERENCES = Path(__file__).with_name("app-icon-references")
ADWAITA_FOLDER_SHADES = {
    "#438de6": -0.18,
    "#62a0ea": 0.0,
    "#a4caee": 0.44,
    "#afd4ff": 0.61,
    "#c0d5ea": 0.67,
}
HEX_COLOR = re.compile(r"#[0-9a-f]{6}\b", re.IGNORECASE)
SVG_PAINT_COLOR = re.compile(
    r"(?P<property>(?<![\w-])(?:fill|stroke|stop-color|flood-color|lighting-color)"
    r"\s*(?:=\s*[\"']|:)\s*)#(?P<color>[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{4}|[0-9a-f]{3})\b",
    re.IGNORECASE,
)
HUE_RANGE = 0.06
BLUE_REFERENCE = colorsys.rgb_to_hls(0x35 / 255, 0x84 / 255, 0xe4 / 255)


def recolor_app_icon(svg, channels):
    hue, lightness, saturation = colorsys.rgb_to_hls(*channels)
    base_hue, base_lightness, _ = BLUE_REFERENCE

    def replace_shade(match):
        color = match["color"]
        if len(color) in (3, 4):
            color = "".join(channel * 2 for channel in color)
        rgb = tuple(channel / 255 for channel in bytes.fromhex(color[:6]))
        original_hue, original_lightness, original_saturation = colorsys.rgb_to_hls(*rgb)
        if original_saturation < 0.30 or abs(original_hue - base_hue) > HUE_RANGE:
            return match[0]

        if original_lightness < base_lightness:
            shade = lightness * original_lightness / base_lightness
        else:
            fraction = (original_lightness - base_lightness) / (1 - base_lightness)
            shade = lightness + (1 - lightness) * fraction
        tinted = colorsys.hls_to_rgb(hue, shade, saturation)
        hex_color = "".join(f"{round(channel * 255):02x}" for channel in tinted)
        return f"{match['property']}#{hex_color}{color[6:]}"

    return SVG_PAINT_COLOR.sub(replace_shade, svg)


def generate_accented_icon_theme(accent_color, icons_dir):
    accent = Gdk.RGBA()
    if not accent.parse(accent_color):
        raise ValueError(f"Invalid accent color: {accent_color}")

    for data_dir in GLib.get_system_data_dirs():
        source = Path(data_dir, "icons", "Adwaita", "scalable")
        if (source / "places" / "folder.svg").is_file():
            break
    else:
        raise FileNotFoundError("Adwaita's scalable folder icons are unavailable")

    channels = (accent.red, accent.green, accent.blue)
    shades = {}
    for original, tint in ADWAITA_FOLDER_SHADES.items():
        target = 1 if tint >= 0 else 0
        shades[original] = "#" + "".join(
            f"{round((channel + (target - channel) * abs(tint)) * 255):02x}"
            for channel in channels
        )

    theme_dir = icons_dir / THEME_NAME
    icon_files = {}
    for context in ("places", "status"):
        for icon in sorted((source / context).glob("*.svg")):
            if not (icon.stem.startswith("folder") or icon.stem in {"user-home", "user-desktop"}):
                continue
            svg = icon.read_text(encoding="utf-8")
            tinted = HEX_COLOR.sub(lambda match: shades.get(match[0].lower(), match[0]), svg)
            if tinted != svg:
                icon_files[Path("scalable", context, icon.name)] = tinted

    if Path("scalable/places/folder.svg") not in icon_files:
        raise ValueError("The installed Adwaita folder icons use an unsupported palette")

    for icon in sorted(APP_ICON_REFERENCES.glob("*.svg")):
        svg = icon.read_text(encoding="utf-8")
        icon_files[Path("scalable", "apps", icon.name)] = recolor_app_icon(svg, channels)

    directories = sorted({path.parent.as_posix() for path in icon_files})
    index = (
        "[Icon Theme]\n"
        "Name=Rewaita Accent\n"
        "Comment=Folders and application icons tinted with the Rewaita accent\n"
        "Inherits=Adwaita,hicolor\n"
        "Example=folder\n"
        f"Directories={','.join(directories)}\n"
    )
    for directory in directories:
        context = "Applications" if directory == "scalable/apps" else directory.rsplit("/", 1)[1].capitalize()
        index += f"\n[{directory}]\nContext={context}\nSize=128\nType=Scalable\nMinSize=8\nMaxSize=512\n"
    icon_files[Path("index.theme")] = index

    changed = False
    for relative_path, content in icon_files.items():
        destination = theme_dir / relative_path
        if destination.is_file() and destination.read_text(encoding="utf-8") == content:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        GLib.file_set_contents(str(destination), content.encode("utf-8"))
        changed = True
    for previous_icon in (theme_dir / "scalable/apps").glob("*.svg"):
        if previous_icon.relative_to(theme_dir) not in icon_files:
            previous_icon.unlink(missing_ok=True)
            changed = True
    if changed:
        # GTK checks the theme root for changes, including updates to existing icons.
        os.utime(theme_dir)
    return changed


def refresh_gnome_icon_theme(icons_dir):
    schema_source = Gio.SettingsSchemaSource.get_default()
    schema = schema_source.lookup("org.gnome.desktop.interface", True) if schema_source else None
    if not (schema and schema.has_key("icon-theme")):
        return

    settings = Gio.Settings.new_full(schema, None, None)
    active_theme = settings.get_string("icon-theme")
    if active_theme not in (THEME_NAME, REFRESH_THEME_NAME) or not settings.is_writable("icon-theme"):
        return

    if active_theme == THEME_NAME:
        alias = icons_dir / REFRESH_THEME_NAME / "index.theme"
        if not alias.is_file():
            alias.parent.mkdir(parents=True, exist_ok=True)
            GLib.file_set_contents(str(alias), (
                "[Icon Theme]\n"
                "Name=Rewaita Accent\n"
                "Comment=Refresh alias for Rewaita Accent\n"
                "Hidden=true\n"
                f"Inherits={THEME_NAME}\n"
                "Directories=scalable/places\n\n"
                "[scalable/places]\nContext=Places\nSize=128\nType=Scalable\nMinSize=8\nMaxSize=512\n"
            ).encode("utf-8"))

    # Shell discards its cached icon textures when the selected theme name changes.
    next_theme = REFRESH_THEME_NAME if active_theme == THEME_NAME else THEME_NAME
    settings.set_string("icon-theme", next_theme)
