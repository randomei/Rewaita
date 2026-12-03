# SPDX-License-Identifier: GPL-3.0-or-later

import fcntl
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

from gi.repository import GLib

from .image_to_css import contrast_ratio
from .utils import ACCENT_COLORS, css_hex, hex_to_rgb, mix, resolve_theme_color


THEME_NAME = "Rewaita"
EXPORT_NAME = "rewaita-element-theme.json"


def readable_color(color, backgrounds, foreground):
    backgrounds = [hex_to_rgb(background) for background in backgrounds]
    for step in range(101):
        candidate = mix(color, foreground, step / 100)
        if all(contrast_ratio(hex_to_rgb(candidate), background) >= 4.5 for background in backgrounds):
            return candidate
    return foreground


def build_element_theme(palette, accent, dark):
    def color(key, fallback):
        return css_hex(resolve_theme_color(palette, key), fallback)

    start = "#222226" if dark else "#fafafb"
    foreground, on_solid = ("#ffffff", "#000000") if dark else ("#000000", "#ffffff")
    window = color("window-bg-color", start)
    base = color("view-bg-color", window)
    text = color("view-fg-color", color("window-fg-color", foreground))
    sidebar = color("sidebar-bg-color", base)
    surface = color("headerbar-bg-color", window)
    if surface == base:
        surface = mix(base, text, 0.05)
    overlay = color("card-bg-color", mix(surface, text, 0.07))
    if overlay in (base, surface):
        overlay = mix(surface, text, 0.07)
    highlight = mix(overlay, text, 0.12)
    backgrounds = (base, sidebar, surface, overlay, highlight)
    secondary = readable_color(color("purple-2", mix(text, base, 0.34)), backgrounds, foreground)
    critical = color("red-1", ACCENT_COLORS["'red'"])
    accent = css_hex(accent, ACCENT_COLORS["'blue'"])
    accent_text = readable_color(accent, backgrounds, foreground)
    accent_fill = readable_color(accent, (on_solid,), foreground)
    accent_hover = mix(accent_fill, foreground, 0.16)
    accent_pressed = readable_color(mix(accent_fill, on_solid, 0.06), (on_solid,), foreground)
    link = readable_color(color("blue-1", ACCENT_COLORS["'blue'"]), backgrounds, foreground)
    decorative = [
        critical, color("purple-1", ACCENT_COLORS["'purple'"]),
        color("blue-1", ACCENT_COLORS["'teal'"]), color("green-1", ACCENT_COLORS["'green'"]),
        color("yellow-1", ACCENT_COLORS["'yellow'"]), color("orange-1", ACCENT_COLORS["'orange'"]),
        text, secondary,
    ]

    colors = {
        "accent-color": accent,
        "primary-color": accent,
        "warning-color": critical,
        "sidebar-color": sidebar,
        "roomlist-background-color": surface,
        "roomlist-text-color": text,
        "roomlist-text-secondary-color": secondary,
        "roomlist-highlights-color": highlight,
        "roomlist-separator-color": overlay,
        "roomtile-default-badge-bg-color": accent_fill,
        "timeline-background-color": base,
        "timeline-text-color": text,
        "timeline-text-secondary-color": secondary,
        "timeline-highlights-color": overlay,
        "secondary-content": secondary,
        "tertiary-content": secondary,
        "reaction-row-button-selected-bg-color": highlight,
        "eventbubble-self-bg": overlay,
        "eventbubble-others-bg": surface,
        "eventbubble-bg-hover": highlight,
        "username-colors": [readable_color(value, backgrounds, foreground) for value in decorative],
        "avatar-background-colors": decorative,
    }
    compound = {
        "bg-canvas-default": base,
        "bg-canvas-default-level-1": surface,
        "bg-subtle-primary": overlay,
        "bg-subtle-secondary": surface,
        "bg-subtle-secondary-level-0": sidebar,
        "bg-subtle-tertiary": base,
        "bg-action-secondary-hovered": text + "14",
        "bg-action-secondary-pressed": text + "24",
        "bg-action-tertiary-hovered": overlay,
        "bg-action-tertiary-selected": highlight,
        "text-primary": text,
        "text-secondary": secondary,
        "text-action-primary": text,
        "text-link-external": link,
        "icon-primary": text,
        "icon-secondary": secondary,
        "icon-tertiary": secondary,
        "icon-success-primary": accent_fill,
        "separator-primary": highlight,
        "separator-secondary": overlay,
        "text-action-accent": accent_text,
        "icon-accent-primary": accent_text,
        "icon-accent-tertiary": accent_text,
        "border-focused": accent_text,
        "border-accent-primary": accent_text,
        "border-accent-subtle": accent_text + "80",
        "bg-badge-accent": accent + "33",
        "text-badge-accent": readable_color(accent, [mix(bg, accent, 0.20) for bg in backgrounds], foreground),
        "bg-accent-rest": accent_fill,
        "bg-accent-hovered": accent_hover,
        "bg-accent-pressed": accent_pressed,
        "bg-accent-selected": accent + "33",
        "bg-accent-subtle": accent + "1f",
        "gradient-action-stop1": accent_hover,
        "gradient-action-stop2": accent_fill,
        "gradient-action-stop3": accent_pressed,
        "gradient-action-stop4": readable_color(mix(accent_fill, on_solid, 0.12), (on_solid,), foreground),
        "text-on-solid-primary": on_solid,
        "icon-on-solid-primary": on_solid,
    }
    for index, opacity in enumerate(("4d", "33", "26", "1a", "0d"), 1):
        compound[f"gradient-subtle-stop{index}"] = accent + opacity
    return {
        "name": THEME_NAME,
        "is_dark": dark,
        "colors": colors,
        "compound": {f"--cpd-color-{key}": value for key, value in compound.items()},
    }


def read_config(path):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(config, dict):
        raise ValueError(f"{path} must contain a configuration object")
    return config


def write_json(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    try:
        if path.read_text(encoding="utf-8") == content:
            return
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o600

    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
        pending = Path(temporary.name)
        try:
            os.fchmod(temporary.fileno(), mode)
            temporary.write(content)
            temporary.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def install_theme(path, theme, packaged_config=None):
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        config = read_config(path)
        if "setting_defaults" not in config and packaged_config:
            # Element replaces top-level keys, including the entire settings object.
            config["setting_defaults"] = read_config(packaged_config).get("setting_defaults", {})
        settings = config.setdefault("setting_defaults", {})
        if not isinstance(settings, dict):
            raise ValueError(f"{path} has invalid setting_defaults")
        existing = settings.get("custom_themes", [])
        if not isinstance(existing, list):
            raise ValueError(f"{path} has an invalid custom_themes list")

        updated = []
        added = False
        for item in existing:
            if isinstance(item, dict) and item.get("name") == THEME_NAME:
                if not added:
                    updated.append(theme)
                    added = True
            else:
                updated.append(item)
        if not added:
            updated.append(theme)
        if updated != existing:
            settings["custom_themes"] = updated
            write_json(path, config)
    finally:
        os.close(directory)


def generate_element_theme(palette, accent, dark, *, flatpak):
    theme = build_element_theme(palette, accent, dark)
    output = Path(GLib.get_user_data_dir(), EXPORT_NAME)
    config_home = Path(GLib.get_user_config_dir())
    if flatpak:
        config_home = Path(GLib.getenv("HOST_XDG_CONFIG_HOME") or "")
        if not config_home.is_absolute():
            config_home = Path(GLib.get_home_dir(), ".config")

    native = config_home / "Element" / "config.json"
    element_flatpak = Path(GLib.get_home_dir(), ".var/app/im.riot.Riot/config/Element/config.json")
    host_root = Path("/run/host" if flatpak else "/")
    packaged = host_root / "etc/element/config.json"
    if not packaged.is_file():
        packaged = host_root / "usr/lib/element/webapp/config.json"
    override = GLib.getenv("ELEMENT_DESKTOP_CONFIG_JSON")
    if override:
        targets = [(Path(override).expanduser(), packaged)]
    else:
        targets = []
        if native.parent.is_dir() or not element_flatpak.parent.is_dir():
            targets.append((native, packaged))
        if element_flatpak.parent.is_dir():
            targets.append((element_flatpak, None))

    if any(path.resolve() == output.resolve() for path, _ in targets):
        raise ValueError("Element configuration and Rewaita export must use different paths")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, theme)
    for path, defaults in targets:
        install_theme(path, theme, defaults)
    native_target = next((path.resolve() for path, _ in targets if path != element_flatpak), None)
    return theme, native_target
