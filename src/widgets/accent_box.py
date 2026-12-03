# accent_box.py
#
# Copyright 2026 Nathan Perlman
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk

from .utils import ACCENT_COLORS, get_accent_name, get_theme_accents


class AccentBox(Gtk.Box):
    def __init__(self, parent):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER)
        self.parent_window = parent
        self.theme_colors = {}
        self.theme_buttons = {}
        self.color_names = {
            "'blue'": _("Blue"), "'teal'": _("Teal"), "'green'": _("Green"),
            "'yellow'": _("Yellow"), "'orange'": _("Orange"), "'red'": _("Red"),
            "'pink'": _("Pink"), "'purple'": _("Purple"), "'slate'": _("Slate"),
        }

        header = Gtk.Box(spacing=8)
        title = Gtk.Label(label=_("Accent Colors"), xalign=0, hexpand=True)
        title.add_css_class("heading")
        header.append(title)
        self.reset = Gtk.Button(
            icon_name="edit-undo-symbolic",
            tooltip_text=_("Use Automatic Accent"),
            css_classes=["flat", "circular"],
        )
        self.reset.connect("clicked", self.on_clicked, "auto", None)
        header.append(self.reset)
        self.append(header)

        default_row, default_swatches = self.make_row(_("Default Colors"))
        self.append(default_row)
        self.default_buttons = self.add_swatches(default_swatches, ACCENT_COLORS, "default")
        self.theme_row, self.theme_swatches = self.make_row(_("Theme Colors"))
        self.append(self.theme_row)

    def make_row(self, label):
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        row.append(Gtk.Label(label=label, xalign=0, css_classes=["dim-label"]))
        swatches = Gtk.Box(css_classes=["card"])
        row.append(swatches)
        return row, swatches

    def add_swatches(self, row, colors, source):
        buttons = {}
        for name, color in colors.items():
            label = self.color_names[name]
            button = Gtk.ToggleButton(
                width_request=24, height_request=24,
                margin_start=6, margin_end=6, margin_top=10, margin_bottom=10,
                tooltip_text=f"{label} ({color})",
                css_classes=["accent-swatch", "circular"],
            )
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            if source == "theme":
                button.set_group(self.default_buttons[name])
            elif buttons:
                button.set_group(next(iter(buttons.values())))

            provider = Gtk.CssProvider()
            provider.load_from_string(
                f"button {{ min-width: 0; min-height: 0; padding: 0; background-color: {color}; }}"
            )
            button.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            button.connect("clicked", self.on_clicked, source, name)
            row.append(button)
            buttons[name] = button
        return buttons

    def refresh(self, palette):
        theme_colors = get_theme_accents(palette)
        if theme_colors != self.theme_colors:
            for button in self.theme_buttons.values():
                self.theme_swatches.remove(button)
            self.theme_colors = theme_colors
            self.theme_buttons = self.add_swatches(self.theme_swatches, theme_colors, "theme")
        self.theme_row.set_visible(bool(theme_colors))

        name = get_accent_name(self.parent_window)
        source = self.parent_window.accent_source
        selected = self.default_buttons[name]
        if source != "default":
            selected = self.theme_buttons.get(name, selected)
        selected.set_active(True)
        self.reset.set_sensitive(source != "auto")

    def on_clicked(self, _button, source, name):
        if name is not None:
            self.parent_window.accent = name
        self.parent_window.accent_source = source
        self.parent_window.on_theme_selected()
