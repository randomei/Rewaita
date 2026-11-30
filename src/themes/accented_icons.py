# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re
from pathlib import Path

from gi.repository import Gdk, GLib


THEME_NAME = "Rewaita-Accent"
ADWAITA_FOLDER_SHADES = {
    "#438de6": -0.18,
    "#62a0ea": 0.0,
    "#a4caee": 0.44,
    "#afd4ff": 0.61,
    "#c0d5ea": 0.67,
}
HEX_COLOR = re.compile(r"#[0-9a-f]{6}\b", re.IGNORECASE)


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

    directories = sorted({path.parent.as_posix() for path in icon_files})
    index = (
        "[Icon Theme]\n"
        "Name=Rewaita Accent\n"
        "Comment=Adwaita folders tinted with the Rewaita accent\n"
        "Inherits=Adwaita,hicolor\n"
        "Example=folder\n"
        f"Directories={','.join(directories)}\n"
    )
    for directory in directories:
        context = directory.rsplit("/", 1)[1].capitalize()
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
    if changed:
        # GTK checks the theme root for changes, including updates to existing icons.
        os.utime(theme_dir)
