"""
app/dinput_order.py — the game's pad order (Controller Mode "Fixed", Windows)
===========================================================================
The game numbers its pads in DirectInput's order (Rugby08.exe INPUT_init
0x890b70: DirectInput 7, EnumDevices(0, ALLDEVICES)). A pad slot is a device of
the joystick type: any other (the extra HID parts of keyboards, mice and
headsets, type 1) is dropped without taking a number, and so is anything named
"gaming keyboard" (0x81f847). The menus' controllers board
must use the same order, or PAD n there enables another device in the match.

game_pads() asks DirectInput the same way and gives each pad's vendor and
product ids and name; app/sdl_pads.py then reads each of them through SDL2
(which reads every kind of pad) and numbers them by this list.
"""
import ctypes
import sys

from shared.log import get_logger

log = get_logger(__name__)

_DIRECTINPUT_VERSION = 0x700
_DIDEVTYPE_MASK = 0xFF
_DIDEVTYPE_JOYSTICK = 4
_DIENUM_CONTINUE = 1
_DIEDFL_ALLDEVICES = 0


class _Guid(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_uint8 * 8)]


class _DeviceInstanceA(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("guidInstance", _Guid), ("guidProduct", _Guid),
                ("dwDevType", ctypes.c_uint32), ("tszInstanceName", ctypes.c_char * 260),
                ("tszProductName", ctypes.c_char * 260), ("guidFFDriver", _Guid),
                ("wUsagePage", ctypes.c_uint16), ("wUsage", ctypes.c_uint16)]


def vid_pid(guid_product):
    """(vendor, product) of a HID device's DirectInput product GUID
    ({PIDVID-0000-0000-0000-504944564944}), (0, 0) for any other."""
    if bytes(guid_product.Data4) != b"\x00\x00PIDVID":
        return 0, 0
    return guid_product.Data1 & 0xFFFF, guid_product.Data1 >> 16


def is_pad(dev_type, name):
    """Whether the game gives this DirectInput device a pad slot."""
    return dev_type & _DIDEVTYPE_MASK == _DIDEVTYPE_JOYSTICK and "gaming keyboard" not in name.lower()


def game_pads():
    """[(vendor, product, name)] of the pads the game will number, in its
    order; None when DirectInput can't be asked (not Windows, no dinput)."""
    if sys.platform != "win32":
        return None
    try:
        dll = ctypes.WinDLL("dinput")
        create = dll.DirectInputCreateA
    except (OSError, AttributeError) as e:
        log.warning(f"gamepad: DirectInput not usable ({e})")
        return None
    create.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    create.restype = ctypes.c_long
    hinstance = ctypes.windll.kernel32.GetModuleHandleW(None)
    di = ctypes.c_void_p()
    hr = create(ctypes.c_void_p(hinstance), _DIRECTINPUT_VERSION, ctypes.byref(di), None)
    if hr != 0 or not di.value:
        log.warning(f"gamepad: DirectInputCreate failed ({hr & 0xFFFFFFFF:#x})")
        return None
    vtable = ctypes.cast(ctypes.cast(di, ctypes.POINTER(ctypes.c_void_p))[0],
                         ctypes.POINTER(ctypes.c_void_p))
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(_DeviceInstanceA), ctypes.c_void_p)
    enum_devices = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint32, callback_type,
                                      ctypes.c_void_p, ctypes.c_uint32)(vtable[4])
    release = ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)(vtable[2])
    pads = []

    def found(instance, _ref):
        try:
            d = instance.contents
            name = d.tszInstanceName.decode("mbcs", errors="replace")
            if is_pad(d.dwDevType, name):
                pads.append((*vid_pid(d.guidProduct), name))
        except Exception as e:              # never let an exception cross the callback
            log.debug(f"gamepad: DirectInput device skipped ({e})")
        return _DIENUM_CONTINUE

    try:
        hr = enum_devices(di, 0, callback_type(found), None, _DIEDFL_ALLDEVICES)
    finally:
        release(di)
    if hr != 0:
        log.warning(f"gamepad: DirectInput EnumDevices failed ({hr & 0xFFFFFFFF:#x})")
        return None
    return pads[:32]


def match(game, sdl):
    """Which of the game's pads each SDL pad is: `game` = game_pads(), `sdl` =
    [(key, vendor, product, name)] in SDL's order -> {key: position in game}.
    Same vendor and product first (same model: in turn), then the same name,
    then whatever is left, in order."""
    free = list(range(len(game)))
    out = {}

    def take(key, test):
        for pos in free:
            if test(game[pos]):
                free.remove(pos)
                out[key] = pos
                return True
        return False

    left = []
    for key, vendor, product, name in sdl:
        if not (vendor or product) or not take(key, lambda g: (g[0], g[1]) == (vendor, product)):
            left.append((key, name))
    still = []
    for key, name in left:
        if not take(key, lambda g: name and g[2].strip().lower() == name.strip().lower()):
            still.append(key)
    for key in still:
        if free:
            out[key] = free.pop(0)
    return out
