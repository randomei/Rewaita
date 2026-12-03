# SPDX-License-Identifier: GPL-3.0-or-later

import fcntl
import json
import os
from pathlib import Path
import select
import shutil
from threading import Condition, Thread
import time


def element_is_running():
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            args = (process / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if any(arg.startswith(b"--type=") for arg in args):
            continue
        if Path(os.fsdecode(args[0])).name == "element-desktop" or any(
            arg.endswith((b"/element/app.asar", b"/Element/resources/app.asar")) for arg in args[1:]
        ):
            return True
    return False


class ElementConnection:
    """Talk to the Element process started by Rewaita through Chromium's private pipe."""

    def __init__(self, executable, config):
        self.sequence = 0
        self.buffer = bytearray()
        self.reader = self.writer = None
        handles = []
        try:
            browser_in, self.writer = os.pipe()
            handles.append(browser_in)
            self.reader, browser_out = os.pipe()
            handles.append(browser_out)
            handles.append(fcntl.fcntl(browser_in, fcntl.F_DUPFD_CLOEXEC, 5))
            handles.append(fcntl.fcntl(browser_out, fcntl.F_DUPFD_CLOEXEC, 5))
            actions = [(os.POSIX_SPAWN_OPEN, fd, "/dev/null", os.O_RDWR, 0) for fd in range(3)]
            actions.extend((os.POSIX_SPAWN_DUP2, source, fd) for fd, source in enumerate(handles[2:], 3))
            args = [executable, "--hidden", "--remote-debugging-pipe", "--config", str(config)]
            os.set_blocking(self.writer, False)
            self.pid = os.posix_spawn(executable, args, os.environ, file_actions=actions, setsid=True)
        except OSError:
            self.close()
            raise
        finally:
            for fd in handles:
                os.close(fd)

    def close(self):
        for fd in (self.reader, self.writer):
            if fd is not None:
                os.close(fd)
        self.reader = self.writer = None

    def exited(self):
        return bool(os.waitpid(self.pid, os.WNOHANG)[0])

    def call(self, method, params=None, session=None, timeout=4):
        self.sequence += 1
        request = {"id": self.sequence, "method": method, "params": params or {}}
        if session is not None:
            request["sessionId"] = session
        data = memoryview(json.dumps(request).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while data:
            remaining = max(0, deadline - time.monotonic())
            if not select.select([], [self.writer], [], remaining)[1]:
                raise TimeoutError(f"Element did not accept {method}")
            data = data[os.write(self.writer, data):]

        while True:
            end = self.buffer.find(b"\0")
            if end >= 0:
                message = json.loads(self.buffer[:end])
                del self.buffer[:end + 1]
                if message.get("id") != self.sequence:
                    continue
                if "error" in message:
                    raise RuntimeError(f"Element rejected {method}")
                return message["result"]
            remaining = max(0, deadline - time.monotonic())
            if not select.select([self.reader], [], [], remaining)[0]:
                raise TimeoutError(f"Element did not respond to {method}")
            chunk = os.read(self.reader, 65536)
            if not chunk:
                raise EOFError("Element closed its settings connection")
            self.buffer.extend(chunk)

    def evaluate(self, session, expression, timeout=4):
        result = self.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
        }, session, timeout)
        if "exceptionDetails" in result:
            raise RuntimeError("Element could not update its saved theme")
        return result["result"].get("value")

    def refresh_active_theme(self, session, theme):
        # Element watches changes to the selected theme name, so updating its
        # saved theme data alone does not refresh the colors already on screen.
        self.evaluate(session, f"""(() => {{
            const theme = {json.dumps(theme)};
            const store = window.mxSettingsStore;
            const compound = document.head.querySelector('style[title="custom-theme-compound"]');
            if (!compound || store.getValue('theme') !== 'custom-' + theme.name) return;

            const style = document.body.style;
            for (const [name, value] of Object.entries(theme.colors)) {{
                if (Array.isArray(value)) {{
                    value.forEach((color, index) => style.setProperty('--' + name + '_' + index, color));
                    continue;
                }}
                style.setProperty('--' + name, value);
                for (const [suffix, alpha] of [['0pct', '00'], ['15pct', '26'], ['50pct', '80']]) {{
                    style.setProperty('--' + name + '-' + suffix, value + alpha);
                }}
            }}
            const tokens = Object.entries(theme.compound).map(([name, value]) => name + ': ' + value + ';');
            compound.textContent = '@layer compound-tokens {{ :root, [class*="cpd-theme-"] {{ ' +
                tokens.join(' ') + ' }} }}';
        }})()""")

    def sync_theme(self, theme):
        deadline = time.monotonic() + 38
        session = None
        name = json.dumps(theme["name"])
        state_expression = f"""(() => {{
            const store = window.mxSettingsStore;
            if (!store) return null;
            const signedIn = Boolean(localStorage.getItem('mx_user_id')) &&
                localStorage.getItem('mx_is_guest') !== 'true';
            const sync = window.mxMatrixClientPeg?.get()?.getSyncState();
            return {{
                signedIn,
                ready: !signedIn || ['PREPARED', 'SYNCING'].includes(sync),
                current: store.getValue('custom_themes')?.find(item => item.name === {name}),
            }};
        }})()"""
        try:
            while time.monotonic() < deadline:
                if session is None:
                    targets = self.call("Target.getTargets")["targetInfos"]
                    target = next((target for target in targets if target["type"] == "page"
                                   and target["url"].startswith("vector://vector/")), None)
                    if target:
                        session = self.call("Target.attachToTarget", {
                            "targetId": target["targetId"], "flatten": True,
                        })["sessionId"]
                if session is not None:
                    state = self.evaluate(session, state_expression)
                    if state and state["ready"]:
                        break
                time.sleep(0.35)
            else:
                raise TimeoutError("Element did not finish loading its saved themes")

            if state.get("current") == theme:
                self.refresh_active_theme(session, theme)
                return

            self.evaluate(session, f"""(async () => {{
                const store = window.mxSettingsStore;
                const theme = {json.dumps(theme)};
                const themes = [...(store.getValue('custom_themes') || [])];
                const index = themes.findIndex(item => item.name === theme.name);
                if (index === -1) themes.push(theme);
                else themes[index] = theme;
                const device = store.getValueAt('device', 'custom_themes', null, true, true);
                const level = Array.isArray(device) || {json.dumps(not state["signedIn"])} ? 'device' : 'account';
                await store.setValue('custom_themes', null, level, themes);
            }})()""", timeout=15)
            for _ in range(12):
                state = self.evaluate(session, state_expression)
                if state and state.get("current") == theme:
                    self.refresh_active_theme(session, theme)
                    return
                time.sleep(0.25)
            raise RuntimeError("Element has not applied the saved theme update")
        finally:
            if session is not None:
                try:
                    self.call("Target.detachFromTarget", {"sessionId": session}, timeout=1)
                except (OSError, EOFError, RuntimeError):
                    pass


class ElementThemeSync:
    def __init__(self):
        self.condition = Condition()
        self.pending = None
        self.worker = None

    def submit(self, config, theme):
        executable = shutil.which("element-desktop")
        if not executable:
            return
        with self.condition:
            item = (executable, config, theme)
            if item == self.pending:
                return
            self.pending = item
            if self.worker is None:
                self.worker = Thread(target=self.run, name="element-theme-sync", daemon=True)
                self.worker.start()
            self.condition.notify()

    def cancel(self):
        with self.condition:
            self.pending = None
            self.condition.notify()

    def run(self):
        connection = None
        last_error = None
        while True:
            with self.condition:
                item = self.pending
                if item is None:
                    self.condition.wait(timeout=3)
            if connection is not None and connection.exited():
                connection.close()
                connection = None
            if item is None:
                continue
            executable, config, theme = item
            delay = 3
            try:
                if connection is None:
                    if not element_is_running():
                        connection = ElementConnection(executable, config)
                if connection is not None and connection.reader is not None:
                    connection.sync_theme(theme)
                    with self.condition:
                        if self.pending is item:
                            self.pending = None
                    last_error = None
                    continue
            except (OSError, EOFError, RuntimeError, ValueError) as error:
                if isinstance(error, (BrokenPipeError, EOFError)) and connection is not None:
                    connection.close()
                if str(error) != last_error:
                    print(f"Error syncing Element Desktop theme: {error}")
                    last_error = str(error)
                delay = 10
            with self.condition:
                if self.pending is item:
                    self.condition.wait(timeout=delay)
