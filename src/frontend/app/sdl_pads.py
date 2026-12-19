"""
app/sdl_pads.py — the menus' pads read like the game's Controller Fix does
==========================================================================
With Settings > Controller Fix on, the game reads its pads through the pad
layer (backend/pad_layer.py: dinput.dll + SDL2), which sees every kind of pad
(Xbox, PlayStation, Switch, generic) and numbers them in its own order. On
Windows the menus then read the pads the same way, with the 64-bit SDL2
shipped next to the pad layer (assets/padlayer/x64/SDL2.dll), so every pad
gets an icon on the controllers board and PAD n there is the game's n-th pad.

The order must stay the pad layer's (reR08 patches_dll/padlayer/dinput.cpp
DeviceKey/Eligible): XInput pads first by slot, then by GUID, path, name;
wheels, flight sticks and throttles left out. Same SDL hints too.
"""
import ctypes
import os
import sys

from shared.log import get_logger

log = get_logger(__name__)

_INIT_JOYSTICK, _INIT_GAMECONTROLLER, _INIT_EVENTS = 0x200, 0x2000, 0x4000
_TYPE_WHEEL, _TYPE_FLIGHT_STICK, _TYPE_THROTTLE = 2, 4, 9
# SDL_GameControllerButton -> app.gamepad button names
_BUTTONS = {0: "a", 1: "b", 2: "x", 3: "y", 4: "select", 6: "start", 9: "lb", 10: "rb",
            11: "up", 12: "down", 13: "left", 14: "right"}
_HINTS = (
    (b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1"),
    (b"SDL_GAMECONTROLLER_USE_BUTTON_LABELS", b"0"),
    (b"SDL_JOYSTICK_THREAD", b"1"),
    (b"SDL_NO_SIGNAL_HANDLERS", b"1"),
    (b"SDL_JOYSTICK_HIDAPI_PS4_RUMBLE", b"0"),
    (b"SDL_JOYSTICK_HIDAPI_PS5_RUMBLE", b"0"),
)


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_uint8 * 16)]


def device_key(path, guid, name):
    """The pad layer's sort key of a pad (dinput.cpp DeviceKey)."""
    if path and path.startswith("XInput#"):
        digits = "".join(ch for ch in path[7:] if ch.isdigit())
        return f"0|{int(digits or 0):02d}"
    return f"1|{guid}|{path or ''}|{name or ''}"


def sdl_dll_path():
    from shared.config import config
    base = getattr(config, "pad_layer_directory", "") or os.path.join(
        config.mod_src_directory, "assets", "padlayer")
    return os.path.join(base, "x64" if sys.maxsize > 2**32 else "", "SDL2.dll")


class SdlPadSource:
    """Every pad SDL2 sees, as {index: buttons pressed}, index = the pad
    layer's order of the pads connected now."""

    def __init__(self, dll_path=None):
        from app.gamepad import stick_directions
        self._stick_directions = stick_directions
        path = dll_path or sdl_dll_path()
        try:
            self._sdl = ctypes.CDLL(path)
        except OSError as e:
            raise OSError(f"SDL2 not loaded from {path}: {e}")
        s = self._sdl
        s.SDL_SetHint.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        s.SDL_GetError.restype = ctypes.c_char_p
        s.SDL_JoystickNameForIndex.restype = ctypes.c_char_p
        s.SDL_JoystickNameForIndex.argtypes = [ctypes.c_int]
        self._path_fn = getattr(s, "SDL_JoystickPathForIndex", None)
        if self._path_fn is not None:
            self._path_fn.restype = ctypes.c_char_p
            self._path_fn.argtypes = [ctypes.c_int]
        self._type_fn = getattr(s, "SDL_JoystickGetDeviceType", None)
        s.SDL_JoystickGetDeviceGUID.restype = _Guid
        s.SDL_JoystickGetDeviceGUID.argtypes = [ctypes.c_int]
        s.SDL_JoystickGetGUIDString.argtypes = [_Guid, ctypes.c_char_p, ctypes.c_int]
        s.SDL_GameControllerOpen.restype = ctypes.c_void_p
        s.SDL_GameControllerOpen.argtypes = [ctypes.c_int]
        s.SDL_GameControllerClose.argtypes = [ctypes.c_void_p]
        s.SDL_GameControllerGetAttached.argtypes = [ctypes.c_void_p]
        s.SDL_GameControllerGetButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
        s.SDL_GameControllerGetAxis.argtypes = [ctypes.c_void_p, ctypes.c_int]
        s.SDL_GameControllerGetAxis.restype = ctypes.c_int16
        s.SDL_JoystickOpen.restype = ctypes.c_void_p
        s.SDL_JoystickOpen.argtypes = [ctypes.c_int]
        s.SDL_JoystickClose.argtypes = [ctypes.c_void_p]
        s.SDL_JoystickGetAttached.argtypes = [ctypes.c_void_p]
        s.SDL_JoystickNumButtons.argtypes = [ctypes.c_void_p]
        s.SDL_JoystickNumAxes.argtypes = [ctypes.c_void_p]
        s.SDL_JoystickNumHats.argtypes = [ctypes.c_void_p]
        s.SDL_JoystickGetButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
        s.SDL_JoystickGetAxis.argtypes = [ctypes.c_void_p, ctypes.c_int]
        s.SDL_JoystickGetAxis.restype = ctypes.c_int16
        s.SDL_JoystickGetHat.argtypes = [ctypes.c_void_p, ctypes.c_int]
        s.SDL_JoystickGetHat.restype = ctypes.c_uint8
        s.SDL_FlushEvents.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        for name, value in _HINTS:
            s.SDL_SetHint(name, value)
        if s.SDL_Init(_INIT_GAMECONTROLLER | _INIT_JOYSTICK | _INIT_EVENTS) != 0:
            raise OSError(f"SDL_Init failed: {s.SDL_GetError().decode(errors='replace')}")
        self._open = {}             # instance id: (key, controller or None, joystick or None)
        self._stick_held = {}
        self._ignored = set()
        log.info("gamepad: SDL2 (Controller Fix order)")

    def _eligible(self, index):
        if self._sdl.SDL_IsGameController(index):
            return True
        if self._type_fn is not None:
            return self._type_fn(index) not in (_TYPE_WHEEL, _TYPE_FLIGHT_STICK, _TYPE_THROTTLE)
        return True

    def _key(self, index):
        s = self._sdl
        raw = self._path_fn(index) if self._path_fn is not None else None
        path = raw.decode(errors="replace") if raw else ""
        name = (s.SDL_JoystickNameForIndex(index) or b"").decode(errors="replace")
        buf = ctypes.create_string_buffer(40)
        s.SDL_JoystickGetGUIDString(s.SDL_JoystickGetDeviceGUID(index), buf, 40)
        return device_key(path, buf.value.decode(), name)

    def _scan(self):
        s = self._sdl
        for iid, (_key, gc, js) in list(self._open.items()):
            attached = s.SDL_GameControllerGetAttached(gc) if gc else s.SDL_JoystickGetAttached(js)
            if not attached:
                if gc:
                    s.SDL_GameControllerClose(gc)
                else:
                    s.SDL_JoystickClose(js)
                del self._open[iid]
                self._stick_held.pop(iid, None)
        for index in range(s.SDL_NumJoysticks()):
            iid = s.SDL_JoystickGetDeviceInstanceID(index)
            if iid < 0 or iid in self._open or iid in self._ignored:
                continue
            if not self._eligible(index):
                self._ignored.add(iid)
                continue
            key = self._key(index)
            gc = s.SDL_GameControllerOpen(index) if s.SDL_IsGameController(index) else None
            js = None if gc else s.SDL_JoystickOpen(index)
            if not gc and not js:
                self._ignored.add(iid)
                continue
            self._open[iid] = (key, gc, js)

    def _read(self, iid, gc, js):
        s = self._sdl
        pressed = set()
        if gc:
            for button, name in _BUTTONS.items():
                if s.SDL_GameControllerGetButton(gc, button):
                    pressed.add(name)
            x = s.SDL_GameControllerGetAxis(gc, 0) / 32767
            y = -s.SDL_GameControllerGetAxis(gc, 1) / 32767
        else:
            # raw button i = the game's button i, as the pad layer reads such
            # a pad (Cross, Square, Triangle, Circle, L1, R2, R1, Start, L2, Select)
            names = ("a", "x", "y", "b", "lb", None, "rb", "start", None, "select")
            for b, name in enumerate(names[:s.SDL_JoystickNumButtons(js)]):
                if name and s.SDL_JoystickGetButton(js, b):
                    pressed.add(name)
            x = y = 0.0
            if s.SDL_JoystickNumAxes(js) >= 2:
                x = s.SDL_JoystickGetAxis(js, 0) / 32767
                y = -s.SDL_JoystickGetAxis(js, 1) / 32767
            if s.SDL_JoystickNumHats(js) > 0:
                hat = s.SDL_JoystickGetHat(js, 0)
                pressed |= {n for bit, n in ((1, "up"), (2, "right"), (4, "down"), (8, "left")) if hat & bit}
        sticks = self._stick_directions(x, y, self._stick_held.get(iid, set()))
        self._stick_held[iid] = sticks
        return pressed | sticks

    def pads(self):
        s = self._sdl
        s.SDL_PumpEvents()
        s.SDL_FlushEvents(0, 0xFFFF)
        self._scan()
        ordered = sorted(self._open.items(), key=lambda item: item[1][0])
        return {i: self._read(iid, gc, js) for i, (iid, (_key, gc, js)) in enumerate(ordered)}

    def pressed(self):
        return set().union(*self.pads().values())
