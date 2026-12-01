# fm1buddy (`mlwilki/fm1buddy-old-CYD`)

This fork adds support for the **classic 2.8" CYD (`ESP32-2432S028R`, CH340 USB-C, 4 MB Flash, 0 PSRAM)** alongside the original `ESP32-S3` CYD targets from [`konsumer/fm1buddy`](https://github.com/konsumer/fm1buddy).

## Classic 2.8" CYD (`cyd-esp32`)

- **Hardware:** `ESP32-D0WD-V3`, `ILI9341_2` SPI2 LCD (`SCK=14, MISO=12, MOSI=13, CS=15, DC=2, BL=21`), `XPT2046` resistive touch (`CLK=25, MISO=39, MOSI=32, CS=33, IRQ=36`), `VSPI` microSD (`CS=5, SCK=18, MISO=19, MOSI=23`), active-low RGB LED (`R=4, G=16, B=17`).
- **Web Installer:** <https://mlwilki.github.io/fm1buddy-old-CYD/> (select **2.8" Classic CYD (ESP32)**)
- **Build & Flash:**
  ```sh
  pio run -e cyd-esp32 -t upload
  ```
- **USB-Serial MIDI Host Bridge (for FM-1 firmware installs & USB MIDI on Classic CYD):** Because the classic ESP32 lacks native USB OTG host silicon, plug both the CYD and the M-VAVE FM-1 (or USB MIDI controllers) into a Linux computer and run:
  ```sh
  python3 tools/cyd_bridge.py --port /dev/ttyUSB0
  ```
  Standalone features (Wi-Fi Firmware Hub downloads to SD, Bluetooth LE MIDI, Touch X/Y + 16-Pad controller, MIDI routing/clock/arp) work directly on the board without a computer.
- **Panel / screenshot CLI:** `PORT=/dev/ttyUSB0 python3 tools/s3.py shot screen.bmp` and `PORT=/dev/ttyUSB0 python3 tools/s3.py panel [st7789|ili9341|inv0|inv1|bgr0|bgr1|flip|save|reset]`.

---

[![video](https://img.youtube.com/vi/mT8rAArBcnE/hqdefault.jpg)](https://www.youtube.com/watch?v=mT8rAArBcnE)

All without a computer/phone/etc:

- Switch the M-VAVE FM-1's firmware, on the fly (from the SD card, or over Wi-Fi from [mutant.cloud](https://mutant.cloud/))
- Switch the M-VAVE SMK-37's firmware too (Pro, Elite, MKE-P37: the FM-1's chip in a keyboard), from the SD card or over Wi-Fi from [mutant.cloud](https://mutant.cloud/?device=smk37), and back to M-VAVE's stock firmware
- Play it from cheap USB-only (up to 4, on a hub) and Bluetooth MIDI devices, even if FM-1 firmware only supports USB MIDI
- touchscreen
- nice themed menus
- Backup flash/settings/presets/etc (from stock V15, or any firmware)
- Send/record sounds (.syx, like DX7 banks)
- MIDI-routing: Bluetooth & USB devices pass notes, clock & controls to each other, or map them with rules in `midimap.txt` on the SD card (say, several controllers each onto their own FM-1 channel). Add and delete rules by touch, split a keyboard at any key, transpose, and set or scale velocity. Or build the file on the web page's MIDI map tab, learning each control from the device.
- MIDI clock: lead at a tempo (tap tempo, start/stop) or follow a device's clock, with a light on each beat
- Arpeggiator (up, down, up-down, random, as played; 1/4 to 1/32; up to 4 octaves; hold) and chord memory, for any controller (the FM-1's own notes are left alone)
- Record the FM-1's audio to WAV files on the SD card, over USB, with level meters and a clip warning (firmware that sends USB audio: Felucca, and those built on it like SLOOP; any class-compliant USB mic or sound card works too)
- Touchscreen MIDI controller: a two-finger X/Y pad (each finger sends 2 CCs, and can play notes on a scale) and 16 velocity-sensitive pads. It's a controller like any other, so mapping rules, clock, arp and chords work on it
- Big Screen: show the FM-1's screen big (Manager > Big Screen). Only on firmware with the Big Screen feature (the [bigscreen tag](https://mutant.cloud/?tag=bigscreen) on mutant.cloud), not other firmware
- Choose what it starts on: firmware manager, MIDI hub, mapper, touch controller, or Big Screen
- USB MIDI for a computer: plugged straight into one, it's a class-compliant USB MIDI device (Settings > On a computer), so the touch controller, clock and Bluetooth MIDI devices reach your DAW, and the DAW can play them
- Warns before you install firmware with no backup of the FM-1 on the SD card, with a button to make one
- Sample-management (folders of WAV to its sample-banks, and back)
- SLOOP (2.3+, and Kitten Synths): back it up in SLOOP's own file (they open in its web editor, and its backups open here), restore one, load a single project from one, save its song as a .sloopsong (the loop, sections A-D and their order, as SLOOP's editor exports them) and load those back, and load folders of WAVs into its sample slots. The Manager page says what the firmware on the FM-1 can do, and what to install for more
- Sample slots on Felucca and the firmwares built on it that kept them (Skiff, JIANT, Melodee, ...): load a folder of WAVs (or one WAV) from `/sloop/samples` into USR1-3, for its SAMPLE engine. fomajam's drum kits load from setups
- Act as USB disk (to manage files on SD)
- MIDI-out, turn FM1 into a sequencer (on supported firmware, like [fomajam](https://github.com/konsumer/fomajam))
- FM1 Recover: write a firmware or backup to an FM-1 that won't start, like [FM-1-transporter](https://github.com/kurogedelic/FM-1-transporter) with no wiring needed (when people say "use RP2040")
- Automation options, great for LLM development: switch it into USB MIDI mode from the serial console (`tools/s3.py usbmidi`), and back with a "magic" SysEx message (`tools/s3.py serial`), and switch to USB-disk (`tools/s3.py disk`) or eject disk on host to go back to serial. This means tests can run on the real thing.

It should be useful for most firmware, depending on what it supports, but it has some extra stuff that is specific to [fomajam](https://github.com/konsumer/fomajam):

- load/save song
- load/save sample-banks quickly (for swapping sets at a live show)
- export as MIDI/WAV for use n other programs

No soldering or assembly needed, just get a cheap [Freenove ESP32-S3 2.8"](https://store.freenove.com/products/fnk0104?variant=45040270213318) (FNK0104B). The same board comes in 3.5" (FNK0104N) and 4" (FNK0104S), with bigger screens (both 480x320), and its own firmware here (the 3.5"'s, a different panel with its own pins, isn't tried on one yet). Other sizes and makes won't work: the firmware is made for these boards (their screen, touch and SD pins). You might additionally need a USB power-splitter and/or a small USB hub, depending on what you are doing.

**Install it, and how to set it up:** <https://konsumer.github.io/fm1buddy/>

**Update it:** Settings > Update > Check for update, over Wi-Fi (its size's release, through the SD card). Installing again from the page keeps its settings (Wi-Fi's too), unless you choose to erase it.

<table>
  <tr>
    <td><img src="docs/screens/firmware-hub.png" width="260" alt="The Firmware Hub's list" /></td>
    <td><img src="docs/screens/firmware-details.png" width="260" alt="A firmware's details" /></td>
    <td><img src="docs/screens/firmware-install.png" width="260" alt="Installing it on the FM-1" /></td>
  </tr>
  <tr>
    <td><img src="docs/screens/midi.png" width="260" alt="The MIDI devices on the hub" /></td>
    <td><img src="docs/screens/midi-bluetooth.png" width="260" alt="Bluetooth MIDI" /></td>
    <td><img src="docs/screens/themes.png" width="260" alt="The themes" /></td>
  </tr>
  <tr>
    <td><img src="docs/screens/sounds.png" width="260" alt="Manager: what the FM-1 speaks, recording, .syx files" /></td>
    <td><img src="docs/screens/sounds-bank.png" width="260" alt="A DX7 bank on the SD card" /></td>
    <td><img src="docs/screens/settings.png" width="260" alt="Settings" /></td>
  </tr>
</table>

## Development

With [PlatformIO](https://platformio.org), the board on the computer (it's a USB serial port there; on a hub, the USB
host):

```sh
pio run -e cyd-s3 -t upload     # the 2.8" (ILI9341)
pio run -e cyd-s3-35 -t upload  # the 3.5" (ST77922 on QSPI, and its own pins)
pio run -e cyd-s3-4 -t upload   # the 4" (ST7796)
```

The app also runs on the desktop (SDL2: `brew install sdl2`), with pretend Wi-Fi, an FM-1 and a keyboard. It runs
headless from a script too, for screenshots:

```sh
pio run -e sim && .pio/build/sim/program --fm1 --keys
pio run -e sim-4 && .pio/build/sim-4/program --fm1 --keys  # at the 4"'s (and the 3.5"'s) screen size
.pio/build/sim/program --headless --script "tap 24 142; wait 300; shot settings.bmp; quit"
```

`tools/unit-test.sh` runs the tests of the MIDI mapping's rules and SLOOP's formats (`test/`: a sample slot made from
.wav files must be the bytes SLOOP's own `tools/sampleio.py` makes). `--sloop` makes the simulator's FM-1 one running
SLOOP 2.8, `--felucca` one running Felucca 1.6.1 (its 3 sample slots), `--smk` an SMK-37 Elite on its stock firmware, `--bigscreen` one whose firmware sends its screen (Manager > Big Screen). `--theme NAME` shows it in one of the themes (WHITE, NEON, ...), to check a page in all of them. `--clock` gives the simulator's keyboard
MIDI clock to follow; `press X Y`, `release`, `finger2 X Y` and `lift2` in a script hold fingers down, for the touch
controller.

`tools/install-test.sh` installs a package on the pretend FM-1, cleanly and with faults (lost and repeated requests,
garbled answers, unplugged while writing), and checks it ends up exactly as the package. Each runs again with
`--lowmem`, as on a board with no PSRAM (cardbuddy's Cardputer): the package is read from the SD card as it goes.
`tools/recover-test.sh` backs up and recovers the pretend FM-1 (from a package, an FM-1's backup and an SMK-37's), with
and without `--lowmem` (the flash kept on the SD card: `FlashBuf`), and checks both leave the same flash and backup.

Each install on the board writes what went between it and the FM-1 to `fm1buddy/installs/N.txt` on the SD card (the
last 10 are kept): send one along with a report of an install gone wrong.

`tools/s3.py` (with `~/.platformio/penv/bin/python`) does the same on the board: `shot FILE`, `tap X Y`, `drag X1 Y1 X2 Y2`, `log` (what it
logged on the hub, also in `fm1buddy/log.txt` on its SD card), `host` (the USB host for 40 s, running an optional script of `tap X Y` and `wait MS` steps), and `usbmidi` / `serial`
(it restarts as a USB MIDI device for the computer, and back: `serial` sends it a SysEx of its own,
`F0 7D 66 6D 31 62 01 F7`, and needs `pip install python-rtmidi`), to test USB MIDI from a script. `disk` restarts it as a USB disk and prints
where its SD card is mounted; `eject` ejects it, and it comes back as the serial port by itself, so a script can copy
packages to it.

```
lib/fm1core/  the core, with no screen: the Hub's list, MIDI between devices, the FM-1's update protocol, sounds
              (SysEx), setups and fomajam's kits and MIDI files (sounds, kits, songmidi), backups (uboot); hal.h is
              what it needs from the board. A PlatformIO library, so other boards' apps (cardbuddy) can use it
src/app/   the app (LVGL 9): its pages
lib/fm1s3/    the ESP32-S3 side of hal.h: USB host (TinyUSB), the recovery key, Bluetooth MIDI (NimBLE), Wi-Fi, the
              log; port.h is what it needs from the board. Shared with cardbuddy, like fm1core
src/s3/    the CYD-S3 boards: screen, touch, and port.h (SD card, light, battery, LED)
src/sim/   the simulator
site/      the installer page (GitHub Pages, with the latest release)
case/      the 3D-printed case (OpenSCAD); tools/cases.sh makes its STLs
loader/    the flash loader that runs in the FM-1's RAM for backups and recovery, and draws on its screen
           (m-bootloader's, MIT): loader/build.sh builds it into lib/fm1core/src/mflr_loader.h, loader/test.sh tests it
```

## License

GPL-3.0-only. Credits and third-party parts: [LICENSING.md](LICENSING.md).
