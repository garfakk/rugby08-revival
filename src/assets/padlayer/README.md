# Pad layer (dinput.dll proxy)

Optional controller layer for Rugby 08 (Revival: Settings > Gameplay > Controller Fix).
Every gamepad SDL2 knows (Xbox 360/One/Series, DualShock 3/4, DualSense,
Switch Pro, 8BitDo, Logitech, generic DirectInput pads...) is shown to the game
as one known pad, with a correct right stick, and every game button can be
reassigned.

## How it works

- `dinput.dll` next to `Rugby08.exe` (Wine: `DllOverrides dinput=native,builtin`)
  wraps the system DirectInput. Keyboard and mouse stay real.
- Real game controllers are hidden from the game. Instead it gets one virtual
  pad per physical pad, named `Logitech DualAction` so the game matches its
  controltypes.csv row `*Logitech*DualAction*` (tag DEVICE_CONF_DUAL: right
  stick = Z/Rz, see source/game_sa/input/PCControl.h). That row has
  "Map Buttons" = 0, so the game uses its built-in button map (0x821af0):

  | DI button | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | game | Cross | Square | Triangle | Circle | L1 | R2 | R1 | Start | L2 | Select | (L3) | (R3) |

  Internal state bits seen in game (device+4): Square 0, Cross 1, L1 8, R1 9,
  L2 10, R2 11, Start 12, Select 13, Circle 14, Triangle 15. Left stick
  device+8/+0xC, right stick +0x10/+0x14 (floats). The game never reads the
  POV, so the D-pad also drives the left stick (`dpad_to_left_stick`).
- Physical pads are read with SDL2 (`SDL2.dll`, 32-bit, 2.24+) on a worker
  thread; pads SDL has no mapping for are read as raw joysticks (button i =
  game button i, as without the layer).
- Pads are numbered by a key the frontend computes too (XInput pads by slot,
  then `guid|path|name`), so PAD n on the Revival controller board = the
  game's n-th pad. A pad unplugged keeps its slot and comes back to it.

## Fail-safe

Pass-through (the game exactly as without the proxy) when: `r08pad.ini`
`enabled=0`, SDL2.dll missing or lacking functions, SDL_Init failing, SDL not
ready within `start_wait_ms` + 3 s, or no pad found at start (and `min_pads=0`).

## r08pad.ini

```ini
[pad]
enabled=1
log=1                 ; 0 off, 1 normal, 2 + every button change -> r08pad.log
min_pads=0            ; virtual pads listed even with fewer pads plugged (hot-plug)
max_pads=4
deadzone=0.15         ; sticks, radial
trigger=0.35          ; trigger press point
swap_sticks=0
invert_left_y=0
invert_right_y=0
dpad_to_left_stick=1
start_wait_ms=1500
[buttons]             ; game button = pad button(s), comma separated, or none
cross=a
square=x
triangle=y
circle=b
l1=lb
r1=rb
l2=lt
r2=rt
start=start
select=back
l3=ls
r3=rs
[sdl_hints]           ; optional, passed to SDL_SetHint (troubleshooting)
; SDL_JOYSTICK_HIDAPI=0
```

Pad button names: a b x y back guide start ls rs lb rb dpup dpdown dpleft
dpright misc1 paddle1..4 touchpad lt rt. A `gamecontrollerdb.txt` next to the
exe adds SDL mappings.

## Tests done (Wine 9, virtual uinput pads)

- standalone client (EnumDevices/CreateDevice/c_dfDIJoystick/GetDeviceState):
  every button, triggers, D-pad, sticks, remap, hot-plug, unplug/replug,
  missing SDL2.dll, no pad, min_pads.
- in game (harness): CSV row matched (conf 8 DUAL, record "Logitech Dual
  Action Pad"), each button lands on the expected game bit, both sticks and
  the D-pad reach the game. Not tested: native Windows, real DS4/DualSense.
