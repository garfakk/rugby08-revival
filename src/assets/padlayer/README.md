# Pad layer (dinput.dll proxy)

Optional controller layer for Rugby 08 (Revival: Settings > Controller > Controller Mode "Pad Layer").
Every gamepad SDL2 knows (Xbox 360/One/Series, DualShock 3/4, DualSense,
Switch Pro, 8BitDo, Logitech, generic DirectInput pads...) is shown to the game
as one known pad, with a correct right stick, and every game button can be
reassigned.

## How it works

- `dinput.dll` next to `Rugby08.exe` (Wine: `DllOverrides dinput=native,builtin`)
  wraps the system DirectInput. Keyboard and mouse stay real.
- Real game controllers are hidden from the game. Instead it gets one virtual
  pad per physical pad, named `Logitech DualAction` so the game matches its
  controltypes.csv row: the mod's
  "Revival pad layer" row (backend/controller_fix.py LAYER_ROWS), above the
  stock `*Logitech*DualAction*` one. The stock row has "Map Buttons" = 0, and
  the game's fixed map for those has no Start and no Select.

  The proxy's button names are not all the game's (its source took L2, R1, R2,
  Start and Select for others). What each `[buttons]` name feeds with our row:

  | DI button | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | ini name | cross | square | triangle | circle | l1 | r2 | r1 | start | l2 | select | l3 | r3 |
  | game | Cross | Square | Triangle | Circle | L1 | R2 | R1 | Start | **L3** | **R3** | **L2** | **Select** |

  (the game always reads L3 and R3 on 9 and 10). backend/pad_layer.py SLOTS
  writes the ini accordingly, so in Settings every button is what it says.

  Internal state bits (device+0x138.., as the game's own label table 0x44eed4):
  Cross 0, Square 1, Start 2, Select 3, up/down/left/right 4..7, L1 8, L2 9,
  L3 10, R1 11, R2 12, R3 13, Triangle 14, Circle 15. Left stick device+8/+0xC,
  right stick +0x10/+0x14 (floats) = Z/Rz (DEVICE_CONF_DUAL). The game never
  reads the POV, so the D-pad also drives the left stick
  (`dpad_to_left_stick`).
- Physical pads are read with SDL2 (`SDL2.dll`, 32-bit, 2.24+) on a worker
  thread; pads SDL has no mapping for are read as raw joysticks (button i =
  game button i, as without the layer).
- Pads are numbered by a key the frontend computes too (XInput pads by slot,
  then `guid|path|name`), so PAD n on the Revival controller board = the
  game's n-th pad. A pad unplugged keeps its slot and comes back to it.

## Rumble

- The game's own rumble: Rugby 08 has console rumble (RumbleEventHandler
  0x6ab470, on while the profile's vibration bit +0x258 & 1 is set, the
  default) that plays presets (table 0x998dc8: per event, motor 2 and motor 3
  duration in ms and strength 0..65535) through the input device's virtual
  SetRumble(motor, ms, strength) (wrapper 0x630200). On PC that method is an
  empty stub (0x81c660), so the stock game never rumbles. The layer points the
  stub's slots in the two device vtables (0x90f0f4, 0x90f0c0; method 1, the
  pause stop 0x81b7b0, too) at its own code after checking their bytes; for a
  virtual pad it plays motor 2 on the big (low) motor and motor 3 on the small
  (high) one, any other device stays a no-op. Seen in game: tackles and hits
  give 300 ms at 30000 on both motors.
- DirectInput force feedback for any other caller: the virtual pads report
  FF with two actuators, `CreateEffect` gives working effects (constant,
  ramp, periodic, condition, custom), with gain, envelope, duration,
  iterations, start delay, `SendForceFeedbackCommand`. Short periodic effects
  (< 60 ms period) go to the small motor, the rest to the big one.
- `rumble=` scales everything (0 = no rumble, pads report no FF; 200 max).
  Sent through SDL (`SDL_GameControllerRumble`, else `SDL_JoystickRumble`).

## Lineout maul (rugby08patches.dll)

`[buttons] maul=` is not a game button: the export
`int R08PadExtraButtons(void)` returns bit 0 while that pad button is held on
any pad (-1 when the layer is not in use), and rugby08patches.dll's
lineout_jump reads its maul-or-pass button from it instead of the raw pads,
so the button follows the user's assignment.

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
rumble=100            ; % (0 off .. 200)
[buttons]             ; game button = pad button(s), comma separated, or none
cross=a
square=x
triangle=y
circle=b
l1=lb
r1=rb
l2=ls                 ; the game's L3 (table above)
r2=rt
start=start
select=rs             ; the game's R3
l3=lt                 ; the game's L2
r3=back               ; the game's Select
maul=rb               ; rugby08patches.dll lineout maul-or-pass (not a game button)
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
  Action Pad"), both sticks and the D-pad reach the game. Buttons: checked against the
  game's own row parser and mapper in an emulator, not yet played with our row. Not tested: native Windows, real DS4/DualSense.
- rumble: FF client (caps, 12 effect types, gain, constant/sine to big/small
  motor, STOPALL, unacquired Start refused) and in a match (game rumble
  events -> motor commands on the virtual X360 pad, on then off after 300 ms).
- maul: with `maul=lb`, rugby08patches.dll logs "pad layer yes" and "maul pad
  button down/up" on LB.
