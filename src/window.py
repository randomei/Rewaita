# window.py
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

import os, gi
from pathlib import Path
from xml.etree.ElementTree import ParseError
gi.require_version('Xdp', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Xdp
from .utils import *
from .accented_icons import generate_accented_icon_theme, refresh_gnome_icon_theme
from .element_sync import ElementThemeSync
from .element_theme import generate_element_theme
from .kvantum_theme import generate_kvantum_theme, has_kvantum_engine, theme_destination
from .custom_theme_page import CustomPage
from .theme_page import ThemePage
from .pref_page import PrefPage
from .window_control_box import WindowControlBox

def read_color_scheme(settings):
    try:
        return settings.read_uint("org.freedesktop.appearance", "color-scheme")
    except:
        return 1

if("GNOME" in (GLib.getenv("XDG_CURRENT_DESKTOP") or "")):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    proxy = Gio.DBusProxy.new_sync(
        bus,
        Gio.DBusProxyFlags.NONE,
        None,
        'org.gnome.Shell.Extensions',
        '/org/gnome/Shell/Extensions',
        'org.gnome.Shell.Extensions'
    )

if("Cinnamon" in (GLib.getenv("XDG_CURRENT_DESKTOP") or "")):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    proxy = Gio.DBusProxy.new_sync(
        bus,
        Gio.DBusProxyFlags.NONE,
        None,
        'org.Cinnamon',
        '/org/Cinnamon',
        'org.Cinnamon'
    )

def reset_gnome_shell():
    proxy.call_sync("DisableExtension",
        GLib.Variant("(s)", ("user-theme@gnome-shell-extensions.gcampax.github.com",)),
        Gio.DBusCallFlags.NONE, -1, None)

    proxy.call_sync("EnableExtension",
        GLib.Variant("(s)", ("user-theme@gnome-shell-extensions.gcampax.github.com",)),
        Gio.DBusCallFlags.NONE, -1, None)

def reset_cinnamon():
    proxy.call_sync(
        "RestartCinnamon",
        GLib.Variant("(b)", (True,)),
        Gio.DBusCallFlags.NONE,
        -1,
        None
    )

gnome_shell_dir = os.path.join(GLib.getenv("HOME"), ".local", "share", "themes")

@Gtk.Template(resource_path='/io/github/swordpuffin/rewaita/window.ui')
class RewaitaWindow(Adw.ApplicationWindow):
    __gtype_name__ = 'RewaitaWindow'

    main_box = Gtk.Template.Child()
    switcher = Gtk.Template.Child()
    toast_overlay = Gtk.Template.Child()
    delete_button = Gtk.Template.Child()
    edit_button = Gtk.Template.Child()
    endbox = Gtk.Template.Child()
    extra_css = set()

    window_control_css = ""
    light_theme = ""
    dark_theme = ""
    pref = 0
    data_dir = GLib.get_user_data_dir()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "styles.css"), "r") as f:
            base_css_provider = Gtk.CssProvider()
            base_css_provider.load_from_data(f.read())
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), base_css_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )

        # Makes necessary directories
        for path in [gtk3_config_dir, gtk4_config_dir, gnome_shell_dir]:
            os.makedirs(path, exist_ok=True)

        if(self.window_control != "default"):
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "window-controls", "gtk4", f"{self.window_control}.css"), "r") as f:
                self.window_control_css = f.read()

        self.portal = Xdp.Portal()
        self.settings = self.portal.get_settings()
        self.pref = read_color_scheme(self.settings)
        self.kvantum_available = has_kvantum_engine(self.portal.running_under_flatpak())
        self.element_theme_sync = ElementThemeSync()

        scroll_box = Gtk.ScrolledWindow(hexpand=True)
        self.main_box.append(scroll_box)

        self.controls = self.endbox.get_parent().get_last_child() #Gets the window controls
        self.theme_page = ThemePage(self)
        self.theme_page.append(WindowControlBox(self, self.window_control))
        self.custom_page = CustomPage(self)

        stack = Adw.ViewStack(enable_transitions=True, vhomogeneous=False)
        stack.connect("notify::visible-child", self.on_page_changed)
        self.switcher.set_stack(stack)
        stack.add_titled_with_icon(self.theme_page, "theming", _("Theming"), "brush-symbolic")
        stack.add_titled_with_icon(Adw.Clamp(child=self.custom_page, maximum_size=850), "custom", _("Custom"), "hammer-symbolic")
        self.pref_page = PrefPage(self)
        stack.add_titled_with_icon(Adw.Clamp(child=self.pref_page, maximum_size=850), "pref", _("Fine Tune"), "emblem-system-symbolic")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(stack)
        scroll_box.set_child(box)

        delete = Gio.SimpleAction.new(name="trash")
        delete.connect("activate", delete_items, self.delete_button, self)
        self.add_action(delete)

        edit = Gio.SimpleAction.new(name="edit")
        edit.connect("activate", edit_items, self.edit_button, self, stack)
        self.add_action(edit)

        try:
            gtk_css = self.read_theme_css(*self.get_active_theme())
        except OSError:
            gtk_css = ""
        self.pref_page.accent_box.refresh(parse_theme_colors(gtk_css))
        self.update_accented_icons()
        self.update_kvantum_theme()
        self.update_element_theme()

    def on_page_changed(self, stack, _):
        if(stack.get_visible_child_name() != "theming"):
            self.delete_button.set_visible(False)
            self.edit_button.set_visible(False)
        else:
            self.delete_button.set_visible(True)
            self.edit_button.set_visible(True)

    def get_active_theme(self):
        self.pref = read_color_scheme(self.settings)
        if self.pref == 1:
            return "dark", self.dark_theme
        return "light", self.light_theme

    def read_theme_css(self, theme_type, theme_name):
        if theme_name == "default":
            return ""
        return Path(self.data_dir, theme_type, theme_name).read_text(encoding="utf-8")

    def read_default_palette(self, theme_type):
        theme = Path(__file__).with_name(theme_type) / "Adwaita 👣.css"
        return parse_theme_colors(theme.read_text(encoding="utf-8"))

    def update_accented_icons(self, accent_color=None):
        if not self.accented_icons:
            return

        try:
            if accent_color is None:
                colors = parse_theme_colors(self.read_theme_css(*self.get_active_theme()))
                accent_color, _accent_fg = get_accent_color(colors, self)

            if self.portal.running_under_flatpak():
                icons_dir = Path(GLib.get_home_dir(), ".local", "share", "icons")
            else:
                icons_dir = Path(GLib.get_user_data_dir(), "icons")
            changed = generate_accented_icon_theme(accent_color, icons_dir)
            if changed and "GNOME" in (GLib.getenv("XDG_CURRENT_DESKTOP") or ""):
                refresh_gnome_icon_theme(icons_dir)
        except (OSError, GLib.Error, ValueError) as error:
            print(f"Error updating accented icon theme: {error}")
            open_toast(self, _("Could not update the accented icon theme"))

    def on_theme_selected(self):
        theme_type, theme_name = self.get_active_theme()

        self.save_prefs()
        self.update_kvantum_theme()

        try:
            gtk_css = self.read_theme_css(theme_type, theme_name)
        except FileNotFoundError:
            self.pref_page.accent_box.refresh({})
            print("Theme not found")
            return

        colors = parse_theme_colors(gtk_css)
        self.pref_page.accent_box.refresh(colors)
        accent_color, accent_fg = get_accent_color(colors, self)
        self.update_accented_icons(accent_color)
        self.update_element_theme(theme_type, colors)
        accent_css = accent_stylesheet(accent_color, accent_fg, override=self.accent_source != "auto")

        if theme_name == "default":
            set_to_default(reset_gnome_shell, reset_cinnamon, accent_css if self.accent_source != "auto" else "")
            hot_reload()
            open_toast(self, _("Theme has been reset to default"))
            return

        self.controls.set_css_classes([self.window_control])
        open_toast(self, _("Active Theme Set To: ") + theme_name.replace(".css", ""))

        colors["accent-color"] = accent_color
        colors["accent-fg-color"] = accent_fg
        gtk_css += self.window_control_css + "".join(self.extra_css) + accent_css

        if(self.window_control == "breeze"):
            with open(os.path.join(gtk4_config_dir, "minimize-symbolic.svg"), "w") as f:
                f.write("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"16\" height=\"16\" viewBox=\"0 0 16 16\"> <path fill=\"#bebebe\" d=\"M2.8 6.4 3.9 5.3 8 9.4 12.1 5.3 13.2 6.4 8 11.6z\"/></svg>")
            with open(os.path.join(gtk4_config_dir, "maximize-symbolic.svg"), "w") as f:
                f.write("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"16\" height=\"16\" viewBox=\"0 0 16 16\"> <path fill=\"#bebebe\" d=\"M2.8 9.6 3.9 10.7 8 6.6 12.1 10.7 13.2 9.6 8 4.4z\"/></svg>")

        try:
            main_file = os.path.join(gtk4_config_dir, "gtk.css")
            create_companion_file(main_file, gtk_css)
        except Exception as e:
            print(f"Error moving file: {e}")

        add_css_provider(gtk_css)
        parse_gtk_theme(
            colors,
            self.window_control,
            reset_gnome_shell,
            reset_cinnamon
        )

        hot_reload()

    def update_kvantum_theme(self):
        if not self.kvantum_available or not self.kvantum_theme:
            return

        try:
            palettes = {}
            for mode, theme_name in (("light", self.light_theme), ("dark", self.dark_theme)):
                palette = self.read_default_palette(mode)
                selected_file = Path(self.data_dir, mode, theme_name)
                selected_palette = {}
                if theme_name != "default" and selected_file.is_file():
                    selected_palette = parse_theme_colors(selected_file.read_text(encoding="utf-8"))
                accent, accent_fg = get_accent_color(selected_palette, self, pref=1 if mode == "dark" else 2)
                palettes[mode] = (palette | selected_palette, accent, accent_fg)

            output = theme_destination(self.portal.running_under_flatpak())
            generate_kvantum_theme(output, palettes)
        except (OSError, GLib.Error, ParseError, ValueError) as error:
            print(f"Error generating Kvantum theme: {error}")
            open_toast(self, _("Could not generate the Kvantum theme"))

    def update_element_theme(self, theme_type=None, palette=None):
        if not self.element_theme:
            self.element_theme_sync.cancel()
            return

        try:
            if palette is None:
                theme_type, theme_name = self.get_active_theme()
                palette = parse_theme_colors(self.read_theme_css(theme_type, theme_name))
            accent, _foreground = get_accent_color(palette, self)
            flatpak = self.portal.running_under_flatpak()
            theme, config = generate_element_theme(
                self.read_default_palette(theme_type) | palette,
                accent,
                theme_type == "dark",
                flatpak=flatpak,
            )
            if not flatpak and config is not None:
                self.element_theme_sync.submit(config, theme)
        except (OSError, GLib.Error, ValueError) as error:
            print(f"Error generating Element Desktop theme: {error}")
            open_toast(self, _("Could not generate the Element Desktop theme"))

    def on_window_control_clicked(self, button, control_file, window, flowbox):
        if(control_file != "default"):
            self.window_control_css = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "window-controls", "gtk4", f"{control_file}.css")).read()
        else:
            self.window_control_css = ""
        for control in flowbox:
            control_button = control.get_first_child()
            control_button.remove_css_class("active-scheme")

        self.window_control = control_file
        button.add_css_class("active-scheme")
        self.on_theme_selected()

    def on_theme_button_clicked(self, button, theme_name, theme_type):
        if(theme_type == "dark" and theme_name != "Default"):
            self.dark_theme = theme_name
        elif(theme_type == "light" and theme_name != "Default"):
            self.light_theme = theme_name
        elif(theme_type == "dark" and theme_name == "Default"):
            self.dark_theme = "default"
        elif(theme_type == "light" and theme_name == "Default"):
            self.light_theme = "default"

        if(theme_type == "light" and self.pref in [0, 2] or theme_type == "dark" and self.pref == 1):
            self.on_theme_selected()
        else:
            self.save_prefs()
            open_toast(self, (_(f"{theme_type.capitalize()} Theme Set To: " + theme_name.replace('.css', ''))))
            self.update_kvantum_theme()

        if(theme_type == "dark"):
            flowbox_type = self.dark_flowbox
        elif(theme_type == "light"):
            flowbox_type = self.light_flowbox

        for flowbox in flowbox_type:
            for theme in flowbox:
                theme.remove_css_class("active-scheme")

        if(not button):
            return
        if(button.get_icon_name() != "reload-symbolic"):
            button.add_css_class("active-scheme")

    def save_prefs(self):
        values = {
            "light-theme": self.light_theme,
            "dark-theme": self.dark_theme,
            "window-controls": self.window_control,
            "modify-gtk3-theme": self.modify_gtk3_theme,
            "modify-gnome-shell": self.modify_gnome_shell,
            "modify-cinnamon-shell": self.modify_gnome_shell,
            "accented-icons": self.accented_icons,
            "kvantum-theme": self.kvantum_theme,
            "element-theme": self.element_theme,
            "run-in-background": self.run_in_background,
            "transparency": self.transparency,
            "window": self.borders,
            "sharp": self.sharp,
            "accent-fg": self.accent_fg,
            "accent-tabs": self.accent_tabs,
            "firefox-theme": self.firefox_theme,
            "blur": self.blur,
            "light-text": self.light_text,
            "dark-panel": self.dark_panel,
            "trans-panel": self.trans_panel,
            "no-pills": self.no_pills,
            "accent": self.accent,
            "accent-source": self.accent_source,
        }

        prefs = Preferences()
        prefs.save(values)
