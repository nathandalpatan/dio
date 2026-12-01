"""Regenerates DIO's README demo GIF and screenshots by driving the real app on Windows.

Usage (from the repository root):
    python -m pip install -r scripts/requirements-capture.txt
    $env:CARGO_TARGET_DIR="src-tauri/target/capture"
    pnpm tauri build --no-bundle --config scripts/demo/capture.conf.json
    python scripts/capture_demo.py --check     # preflight only, touches nothing
    python scripts/capture_demo.py             # capture docs/assets/*
    python scripts/capture_demo.py --cleanup   # remove leftovers of an interrupted run

Isolation: the capture build uses the identifier app.dio.capture, so its settings, database,
WebView2 data, single-instance lock and registry key are separate from an installed DIO, which
keeps running untouched. Its lookup shortcuts differ from DIO's defaults so the installed copy
is never triggered. Online dictionaries are blocked through an unreachable proxy, so every
definition comes from the bundled dictionary and the output is reproducible.

The script moves the real mouse and presses keys for about two minutes. Don't touch the mouse
or keyboard while it runs. Moving the mouse into a screen corner aborts it (PyAutoGUI fail-safe).
"""

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path

ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels everywhere, before UI imports

import imageio_ffmpeg  # noqa: E402
import mss  # noqa: E402
import pyautogui  # noqa: E402
import win32clipboard  # noqa: E402
import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402
import win32ui  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from pywinauto import Desktop  # noqa: E402
from pywinauto.uia_defines import IUIA, get_elem_interface  # noqa: E402
from win32com.shell import shell, shellcon  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "src-tauri" / "target" / "capture" / "release" / "dio.exe"
SAMPLE = ROOT / "scripts" / "demo" / "sample.html"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
IDENTIFIER = "app.dio.capture"
PRODUCTION = "app.dio.dictionary"
REGISTRY_KEY = rf"Software\{IDENTIFIER}"
MARKER = ".dio-capture-owned.json"
LOOKUP_KEYS = ("ctrl", "alt", "shift", "f9")
SETTINGS = {
    "shortcut": "Ctrl+Alt+Shift+F9",
    "readerShortcut": "Ctrl+Alt+Shift+F10",
    "keyboardEnabled": True,
    "middleClick": False,
    "theme": "dark",
    "size": "standard",
    "textSize": "standard",
    "expanded": False,
    "autoplay": False,
    "startup": False,
    "reducedMotion": False,
    "accent": "us",
    "ttsEnabled": True,
    "voice": "af_heart",
    "speed": 1.0,
    "volume": 1.0,
    "readerEnabled": True,
    "readerMaxChars": 2000,
    "popupCustom": None,
    "expandedCustom": None,
    "updateMode": "manual",
}
DEMO_WORD = "serendipity"
LIGHT_WORD = "luminous"
SAVED_WORDS = ["meticulous", "ephemeral", "candid", "eloquent", "resilient", "ubiquitous"]
EDGE_RECT = (160, 120, 1040, 760)  # x, y, width, height in physical pixels
FPS = 20
TIMEOUT = 15
IDLE_SECONDS = 20  # the desktop must be untouched this long before the script takes over


class CaptureError(Exception):
    pass


def known_folder(folder) -> Path:
    return Path(shell.SHGetKnownFolderPath(folder))


ROAMING = known_folder(shellcon.FOLDERID_RoamingAppData)
LOCAL = known_folder(shellcon.FOLDERID_LocalAppData)
DATA = ROAMING / IDENTIFIER
WEBVIEW = LOCAL / IDENTIFIER
PRODUCTION_DATA = ROAMING / PRODUCTION
PRODUCTION_FILES = ["settings.json", "update.json", "dio.sqlite3", "dio.sqlite3-wal"]


def log(message: str) -> None:
    print(f"[capture] {message}", flush=True)


def wait_until(predicate, what: str, timeout: float = TIMEOUT, interval: float = 0.1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
        except Exception:  # UI elements appear and disappear while the app renders
            value = None
        if value:
            return value
        time.sleep(interval)
    raise CaptureError(f"Timed out waiting for {what}.")


# ---------------------------------------------------------------- ownership and cleanup


def registry_exists() -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY))
        return True
    except FileNotFoundError:
        return False


def read_marker() -> dict | None:
    try:
        return json.loads((DATA / MARKER).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def owned(directory: Path) -> bool:
    return (directory / MARKER).exists()


def claim(directory: Path, state: dict) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    (directory / MARKER).write_text(json.dumps(state), encoding="utf-8")


def cleanup(processes: list[subprocess.Popen]) -> None:
    """Removes only what this script started or created."""
    for process in processes:
        if process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(timeout=10)
    state = read_marker() or {}
    for directory in (DATA, WEBVIEW):
        if not owned(directory):
            if directory.exists():
                log(f"Left {directory} alone: it has no capture marker.")
            continue
        for _ in range(50):  # WebView2 releases its files shortly after its processes exit
            try:
                shutil.rmtree(directory)
                break
            except OSError:
                time.sleep(0.2)
        else:
            log(f"Could not remove {directory}; run --cleanup again.")
    if state.get("registry_created") and registry_exists():
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY)
        log(f"Removed HKCU\\{REGISTRY_KEY}.")


# ---------------------------------------------------------------- preflight


def production_snapshot() -> dict:
    snapshot = {}
    for name in PRODUCTION_FILES:
        path = PRODUCTION_DATA / name
        snapshot[name] = (path.stat().st_size, path.stat().st_mtime_ns) if path.exists() else None
    return snapshot


def hotkey_free(vk: int) -> bool:
    modifiers = win32con.MOD_CONTROL | win32con.MOD_ALT | win32con.MOD_SHIFT | 0x4000
    if not ctypes.windll.user32.RegisterHotKey(None, 0xD10, modifiers, vk):
        return False
    ctypes.windll.user32.UnregisterHotKey(None, 0xD10)
    return True


def production_model() -> Path:
    candidates = [d for d in (PRODUCTION_DATA / "kokoro").glob("*") if (d / "model_quantized.onnx").exists()]
    if not candidates or not (candidates[0] / f"{SETTINGS['voice']}.bin").exists():
        raise CaptureError("The Kokoro voice model isn't installed in DIO, so Listen can't be shown.")
    return candidates[0]


def idle_seconds() -> float:
    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]

    info = LastInput(ctypes.sizeof(LastInput), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


def foreground_is_fullscreen() -> bool:
    window = win32gui.GetForegroundWindow()
    if not window or win32gui.GetClassName(window) in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False
    left, top, right, bottom = win32gui.GetWindowRect(window)
    width, height = pyautogui.size()
    return left <= 0 and top <= 0 and right >= width and bottom >= height


def preflight(interactive: bool = True) -> dict:
    problems = []
    report = {}

    def check(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    check(sys.platform == "win32", "Windows is required.")
    check(EXE.exists() and (EXE.parent / "resources" / "english.sqlite3").exists(),
          f"Capture build missing: {EXE}. Build it as shown in this script's docstring.")
    check(Path(imageio_ffmpeg.get_ffmpeg_exe()).exists(), "FFmpeg binary from imageio-ffmpeg is missing.")
    check(EDGE.exists(), f"Microsoft Edge not found at {EDGE}.")
    check(SAMPLE.exists(), f"Sample page missing: {SAMPLE}.")
    for directory in (DATA, WEBVIEW):
        check(not directory.exists() or owned(directory),
              f"{directory} exists and wasn't created by this script. Not touching it.")
    marker = read_marker()
    check(not registry_exists() or bool(marker and marker.get("registry_created")),
          f"HKCU\\{REGISTRY_KEY} exists and wasn't created by this script.")
    check(DATA.exists() is False and WEBVIEW.exists() is False,
          "Leftovers from an earlier run exist. Run with --cleanup first.")
    running = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq dio.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True
    ).stdout
    report["installed DIO running"] = "dio.exe" in running
    try:
        production = json.loads((PRODUCTION_DATA / "settings.json").read_text(encoding="utf-8"))
        ours = {SETTINGS["shortcut"].lower(), SETTINGS["readerShortcut"].lower()}
        clash = {str(production.get(k, "")).lower() for k in ("shortcut", "readerShortcut")} & ours
        check(not clash, f"The installed DIO uses {clash}; the capture shortcuts must differ.")
    except FileNotFoundError:
        pass
    check(hotkey_free(win32con.VK_F9) and hotkey_free(win32con.VK_F10),
          "Ctrl+Alt+Shift+F9/F10 is registered by another app.")
    try:
        report["voice model"] = str(production_model())
    except CaptureError as error:
        problems.append(str(error))
    width, height = pyautogui.size()
    x, y, w, h = EDGE_RECT
    check(x + w <= width and y + h <= height, f"The screen ({width}x{height}) is too small for the sample window.")
    report["screen"] = f"{width}x{height} at {ctypes.windll.user32.GetDpiForSystem()} dpi"
    stale = [p for p in (ROOT / "src-tauri" / "src").rglob("*.rs") if p.stat().st_mtime > EXE.stat().st_mtime] if EXE.exists() else []
    report["capture build current"] = not stale
    report["production files"] = production_snapshot()
    report["clipboard sequence"] = win32clipboard.GetClipboardSequenceNumber()
    if interactive:
        check(idle_seconds() >= IDLE_SECONDS,
              f"The mouse or keyboard was used in the last {IDLE_SECONDS} s. Start the script and step away.")
        check(not foreground_is_fullscreen(), "A full-screen app (such as a game) is in front. Close or minimise it.")
    for key, value in report.items():
        log(f"preflight: {key}: {value}")
    if problems:
        raise CaptureError("Preflight failed:\n  - " + "\n  - ".join(problems))
    log("preflight: passed")
    return report


# ---------------------------------------------------------------- app control


class Session:
    """One running copy of the isolated capture build plus the sample page in Edge."""

    def __init__(self, processes: list[subprocess.Popen]):
        self.processes = processes
        self.dio = None
        self.edge = None
        self.env = dict(os.environ, HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9",
                        NO_PROXY="")

    def start_dio(self, theme: str) -> None:
        if self.dio and self.dio.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.dio.pid), "/T", "/F"], capture_output=True)
            self.dio.wait(timeout=10)
        (DATA / "settings.json").write_text(json.dumps({**SETTINGS, "theme": theme}, indent=2), encoding="utf-8")
        self.dio = subprocess.Popen([str(EXE)], env=self.env)
        self.processes.append(self.dio)
        OWNED_PIDS.add(self.dio.pid)
        wait_until(lambda: (DATA / "dio.sqlite3").exists(), "the capture DIO to open its own database")
        wait_until(lambda: (WEBVIEW / "EBWebView").exists(), "the capture DIO's own WebView2 folder")
        time.sleep(1.5)  # global shortcuts register after the webviews load

    def start_edge(self) -> None:
        x, y, w, h = EDGE_RECT
        self.edge = subprocess.Popen([
            str(EDGE), f"--user-data-dir={WEBVIEW / 'edge-profile'}", f"--app={SAMPLE.as_uri()}",
            f"--window-position={x},{y}", f"--window-size={w},{h}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--disable-features=Translate,msEdgeTranslate",
        ])
        self.processes.append(self.edge)
        OWNED_PIDS.add(self.edge.pid)
        window = wait_until(lambda: self.edge_window(), "the sample page window", timeout=30)
        win32gui.SetWindowPos(window.wrapper_object().handle, None, x, y, w, h, win32con.SWP_NOZORDER)
        wait_until(lambda: self.word_rect(DEMO_WORD), "the sample text to be readable through UI Automation")

    def edge_window(self):
        for window in Desktop(backend="uia").windows(title="DIO capture sample", process=self.edge.pid):
            return spec(window)
        return None

    def document(self):
        return self.edge_window().child_window(control_type="Document", found_index=0).wrapper_object()

    def content_rect(self) -> tuple[int, int, int, int]:
        r = self.document().rectangle()
        return r.left, r.top, r.right, r.bottom

    def word_rect(self, word: str):
        text = get_elem_interface(self.document().element_info.element, "Text")
        found = text.DocumentRange.FindText(word, False, False)
        if not found:
            return None
        values = found.GetBoundingRectangles()
        if not values:
            return None
        left, top, width, height = values[:4]
        return int(left), int(top), int(left + width), int(top + height)

    def popup(self):
        for window in Desktop(backend="uia").windows(process=self.dio.pid, title="DIO"):
            return spec(window)
        return None

    def popup_names(self) -> list[str]:
        popup = self.popup()
        return [item.window_text() for item in popup.wrapper_object().descendants()] if popup else []

    def button(self, window, name: str):
        return window.child_window(title=name, control_type="Button").wrapper_object()


def spec(wrapper):
    """A searchable pywinauto window specification for a found window."""
    return Desktop(backend="uia").window(handle=wrapper.handle)


OWNED_PIDS: set[int] = set()


def guard() -> None:
    """Refuses to send input unless one of the script's own windows is in front."""
    _, pid = win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())
    if pid not in OWNED_PIDS:
        raise CaptureError(f"Another app (pid {pid}) is in front; stopped before sending any input to it.")


def move_to(x: int, y: int, duration: float = 0.7) -> None:
    pyautogui.moveTo(x, y, duration=duration, tween=pyautogui.easeInOutQuad)


def click_button(session: Session, window, name: str, move: float = 0.6) -> None:
    r = session.button(window, name).rectangle()
    move_to((r.left + r.right) // 2, (r.top + r.bottom) // 2, move)
    guard()
    pyautogui.click()


def focused_selection() -> str:
    """What DIO's first capture path reads: the focused element's UI Automation selection."""
    automation = IUIA().iuia
    element = automation.GetFocusedElement()
    walker = automation.ControlViewWalker
    for _ in range(6):
        try:
            pattern = get_elem_interface(element, "Text")
            ranges = pattern.GetSelection()
            if ranges.Length == 1:
                return ranges.GetElement(0).GetText(200)
        except Exception:
            pass
        element = walker.GetParentElement(element)
        if not element:
            break
    return ""


def look_up(session: Session, word: str, natural: bool = False) -> None:
    """Selects `word`, verifies UI Automation exposes it, presses the shortcut and waits for the entry."""
    edge = session.edge_window().wrapper_object()
    if win32gui.GetForegroundWindow() != edge.handle:
        edge.set_focus()
        wait_until(lambda: win32gui.GetForegroundWindow() == edge.handle, "the sample page to come to the front", 5)
    left, top, right, bottom = session.word_rect(word)
    move_to((left + right) // 2, (top + bottom) // 2, 0.9 if natural else 0.25)
    guard()
    pyautogui.doubleClick()
    wait_until(lambda: focused_selection().strip() == word, f"UI Automation to expose the selection '{word}'")
    time.sleep(0.45 if natural else 0.1)
    sequence = win32clipboard.GetClipboardSequenceNumber()
    guard()
    pyautogui.hotkey(*LOOKUP_KEYS)
    wait_until(lambda: lookup_ready(session, word), f"the definition of '{word}'")
    if win32clipboard.GetClipboardSequenceNumber() != sequence:
        raise CaptureError("The clipboard changed, so DIO fell back to copying instead of UI Automation.")
    capture_log = DATA / "capture.log"
    if capture_log.exists():
        raise CaptureError(f"DIO logged a capture failure: {capture_log.read_text(encoding='utf-8')}")
    wait_stable(session)


def lookup_ready(session: Session, word: str) -> bool:
    names = session.popup_names()
    if any("Couldn't" in name or "Try again" in name for name in names):
        raise CaptureError(f"DIO showed an error: {names}")
    return word in names and "Expand" in names


def wait_stable(session: Session, quiet: float = 1.0) -> None:
    last, since = None, time.monotonic()
    deadline = since + TIMEOUT
    while time.monotonic() < deadline:
        names = session.popup_names()
        if names != last:
            last, since = names, time.monotonic()
        elif time.monotonic() - since >= quiet:
            return
        time.sleep(0.1)
    raise CaptureError("The popup kept changing.")


def close_popup(session: Session) -> None:
    popup = session.popup()
    if popup:
        guard()
        session.button(popup, "Close").click_input()
        wait_until(lambda: session.popup() is None, "the popup to close")


# ---------------------------------------------------------------- recording


class CursorPainter:
    """Renders the live cursor into frames, since screen grabs leave it out."""

    def __init__(self):
        self.cache = {}

    def sprite(self, handle):
        if handle in self.cache:
            return self.cache[handle]
        _, hot_x, hot_y, mask, color = win32gui.GetIconInfo(handle)
        for bitmap in (mask, color):
            if bitmap:
                win32gui.DeleteObject(bitmap)
        size = 64
        screen = win32ui.CreateDCFromHandle(win32gui.GetDC(0))
        memory = screen.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(screen, size, size)
        memory.SelectObject(bitmap)
        renders = []
        for background in (0x000000, 0xFFFFFF):
            memory.FillSolidRect((0, 0, size, size), background)
            win32gui.DrawIconEx(memory.GetSafeHdc(), 0, 0, handle, 0, 0, 0, None, win32con.DI_NORMAL)
            renders.append(Image.frombuffer("RGB", (size, size), bitmap.GetBitmapBits(True), "raw", "BGRX", 0, 1))
        memory.DeleteDC()
        win32gui.DeleteObject(bitmap.GetHandle())
        on_black, on_white = renders
        alpha = ImageChops.invert(ImageChops.subtract(on_white, on_black).convert("L"))
        inverted = ImageChops.subtract(on_black, on_white).convert("L")  # XOR cursors such as the I-beam
        sprite = on_black.copy()
        dark = Image.new("RGB", (size, size), (29, 35, 43))
        sprite.paste(dark, mask=inverted.point(lambda v: 255 if v > 128 else 0))
        alpha = ImageChops.lighter(alpha.point(lambda v: 0 if v < 8 else v), inverted.point(lambda v: 255 if v > 128 else 0))
        sprite.putalpha(alpha)
        self.cache[handle] = (sprite, hot_x, hot_y)
        return self.cache[handle]

    def paint(self, frame: Image.Image, region: tuple[int, int, int, int]) -> None:
        flags, handle, (x, y) = win32gui.GetCursorInfo()
        if not flags or not handle:
            return
        sprite, hot_x, hot_y = self.sprite(handle)
        frame.paste(sprite, (x - region[0] - hot_x, y - region[1] - hot_y), sprite)


class Recorder:
    def __init__(self, region: tuple[int, int, int, int], target: Path):
        self.region = region
        left, top, right, bottom = region
        self.size = (right - left, bottom - top)
        self.ffmpeg = subprocess.Popen([
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{self.size[0]}x{self.size[1]}", "-r", str(FPS), "-i", "-", "-c:v", "ffv1", str(target),
        ], stdin=subprocess.PIPE)
        self.stop_event = threading.Event()
        self.frames = 0
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self) -> None:
        painter = CursorPainter()
        left, top, _, _ = self.region
        start = time.perf_counter()
        with mss.MSS() as grabber:
            while not self.stop_event.is_set():
                shot = grabber.grab({"left": left, "top": top, "width": self.size[0], "height": self.size[1]})
                frame = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                painter.paint(frame, self.region)
                data = frame.tobytes()
                due = int((time.perf_counter() - start) * FPS) + 1
                while self.frames < due:  # repeat a frame when grabbing fell behind, so timing stays real
                    self.ffmpeg.stdin.write(data)
                    self.frames += 1
                time.sleep(max(0.0, start + self.frames / FPS - time.perf_counter()))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop_event.set()
        self.thread.join()
        self.ffmpeg.stdin.close()
        self.ffmpeg.wait()


def encode_gif(source: Path, target: Path) -> None:
    for colors, dither in ((192, "sierra2_4a"), (128, "bayer:bayer_scale=4")):
        subprocess.run([
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(source), "-vf",
            f"fps=12,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
            f"[b][p]paletteuse=dither={dither}:diff_mode=rectangle", "-loop", "0", str(target),
        ], check=True)
        if target.stat().st_size <= 3_000_000:
            return
    log(f"demo.gif is {target.stat().st_size // 1024} KB; consider a smaller capture region.")


def grab(rect: tuple[int, int, int, int], target: Path) -> None:
    left, top, right, bottom = rect
    with mss.MSS() as grabber:
        shot = grabber.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
    Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX").save(target, optimize=True)


def rect_of(window) -> tuple[int, int, int, int]:
    r = window.rectangle()
    return r.left, r.top, r.right, r.bottom


def inside(inner, outer) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


# ---------------------------------------------------------------- scenes


def record_demo(session: Session, out: Path, work: Path) -> None:
    region = session.content_rect()
    video = work / "demo.mkv"
    with Recorder(region, video) as recorder:
        time.sleep(0.6)
        look_up(session, DEMO_WORD, natural=True)
        time.sleep(1.4)
        popup = session.popup()
        click_button(session, popup, "Expand")
        wait_until(lambda: "Collapse" in session.popup_names(), "the expanded popup")
        wait_stable(session, 0.5)
        names = session.popup_names()
        if not any("WordNet" in name for name in names):
            raise CaptureError(f"The entry didn't come from the bundled dictionary: {names}")
        time.sleep(1.2)
        click_button(session, session.popup(), "Read definition aloud")
        wait_until(lambda: {"Pause speech", "Stop speech"} & set(session.popup_names()), "speech to start")
        time.sleep(1.8)
        popup_rect = rect_of(session.popup().wrapper_object())
    seconds = recorder.frames / FPS
    if not inside(popup_rect, region):
        raise CaptureError(f"The popup {popup_rect} extends outside the recorded area {region}.")
    if not 6 <= seconds <= 10:
        raise CaptureError(f"The recording is {seconds:.1f} s; it should be 6-10 s.")
    stop = session.popup()
    if stop and "Stop speech" in session.popup_names():
        guard()
        session.button(stop, "Stop speech").click_input()
    close_popup(session)
    encode_gif(video, out / "demo.gif")
    log(f"demo.gif: {seconds:.1f} s, {(out / 'demo.gif').stat().st_size // 1024} KB")


def capture_light_popup(session: Session, out: Path) -> None:
    look_up(session, LIGHT_WORD)
    left, top, _, _ = session.content_rect()
    move_to(left + 20, top + 20, 0.2)  # keep the cursor off the popup
    time.sleep(0.6)  # hover states fade out
    grab(rect_of(session.popup().wrapper_object()), out / "popup-light.png")
    close_popup(session)
    log("popup-light.png captured")


def capture_saved_words(session: Session, out: Path) -> None:
    for word in SAVED_WORDS:
        look_up(session, word)
        guard()
        session.button(session.popup(), "Save word").click_input()
        wait_until(lambda: "Remove saved word" in session.popup_names(), f"'{word}' to be saved")
        close_popup(session)
    subprocess.Popen([str(EXE)], env=session.env).wait(timeout=20)  # a second launch opens Settings
    settings = wait_until(
        lambda: next(iter(Desktop(backend="uia").windows(process=session.dio.pid, title="DIO Settings")), None),
        "the Settings window",
    )
    settings = spec(settings)
    guard()
    settings.child_window(title="Saved words", control_type="TabItem").wrapper_object().click_input()
    wait_until(lambda: all(settings.child_window(title=w, control_type="Button").exists(timeout=0) for w in SAVED_WORDS),
               "the saved words list")
    pyautogui.moveTo(5, pyautogui.size()[1] // 2)  # keep the cursor out of the shot
    time.sleep(0.6)
    grab(rect_of(settings.wrapper_object()), out / "saved-words.png")
    settings.wrapper_object().close()
    log("saved-words.png captured")


def verify_isolation(before: dict) -> None:
    after = production_snapshot()
    changed = [name for name in PRODUCTION_FILES if before[name] != after[name]]
    if changed:
        log(f"WARNING: installed DIO files changed during the run: {changed}. The installed DIO may have "
            "written them itself (it keeps running); the capture build only uses " + str(DATA))
    else:
        log("isolation: installed DIO's settings and database are unchanged")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="run the preflight checks only")
    parser.add_argument("--cleanup", action="store_true", help="remove leftovers of an interrupted run")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "assets")
    parser.add_argument("--work", type=Path, default=Path(os.environ.get("TEMP", ".")) / "dio-capture")
    args = parser.parse_args()
    if args.cleanup:
        cleanup([])
        return 0
    try:
        report = preflight(interactive=not args.check)
    except CaptureError as error:
        log(str(error))
        return 1
    if args.check:
        return 0
    processes: list[subprocess.Popen] = []
    try:
        claim(DATA, {"registry_created": not registry_exists()})
        claim(WEBVIEW, {})
        shutil.copytree(production_model(), DATA / "kokoro" / production_model().name)
        args.out.mkdir(parents=True, exist_ok=True)
        args.work.mkdir(parents=True, exist_ok=True)
        session = Session(processes)
        session.start_dio("dark")
        verify_isolation(report["production files"])
        log(f"isolation: capture DIO (pid {session.dio.pid}) uses {DATA} and {WEBVIEW}")
        session.start_edge()
        record_demo(session, args.out, args.work)
        session.start_dio("light")
        capture_light_popup(session, args.out)
        capture_saved_words(session, args.out)
        verify_isolation(report["production files"])
        if win32clipboard.GetClipboardSequenceNumber() != report["clipboard sequence"]:
            log("WARNING: the clipboard changed during the run.")
        else:
            log("clipboard: unchanged")
        return 0
    except (CaptureError, pyautogui.FailSafeException) as error:
        log(f"FAILED: {error}")
        try:
            pyautogui.screenshot(str(args.work / "failure.png"))
            log(f"Screen at failure: {args.work / 'failure.png'}")
        except Exception:
            pass
        return 1
    finally:
        cleanup(processes)


if __name__ == "__main__":
    sys.exit(main())
