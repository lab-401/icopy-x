# iCopy-X Open
An Open-Source version of the iCopy-X RFID Cloner device.

## What this is:

 - Usable: A **complete** rebuild of the iCopy-X device. All device functions are included.
 - Jailbroken: Installable without needing to build individual IPKs
 - Proxmark support for the factory client and a tested Iceman build
 - Flexible: Complete plugin system + Simplified JSON-based UI system

## What this is not:

 - It's not built on the original author's IP. All code written from scratch.
 - It's (Probably not) Bug-Free. This was a massive task. Despite thousands of UI, Functional and Regression tests, there's going to be gaps.
 - It's not useable commercially. This software cannot be used in a commercial context. See LICENCE for more information.

## What's new?
 - Full access to everything!
 - Plugin architecture - allows for building UI apps that interact with the proxmark or linux sub-system just from JSON. Also allows a "full-screen" mode for running other binaries (ie DOOM)
 - Screen mirroring: Allows the screen to be streamed to a device via USB. Can't be used at the same time as PC-Mode: Disable / Enable in settings.
 - [ICS Decoder](ICSDecoder.md): Support for an external USB credential decoder accessory.
 - Audio Off now applies to application sound playback.

# Installation
Choose the package that matches your Proxmark firmware. Use the matching PC client archive from the same [release](https://github.com/lab-401/icopy-x/releases/latest).

- **Flash** (`icopy-x-flash.ipk`) includes the Proxmark application and FPGA. For v1.2.0 the supported starting points are Open v1.1.8 Flash with the November FPGA or a reader already on the tested RC1 FPGA. Check `hw version` in PC Mode for `v4.23346` and the marker below. To migrate from factory 1.0.90 to Flash, follow the [v1.1.8 Flash installation](https://github.com/lab-401/icopy-x/releases/tag/v1.1.8) first and confirm the November marker.
- **No Flash** (`icopy-x-noflash.ipk`) uses the factory client and leaves the factory Proxmark firmware unchanged. It does not install the FPGA fix or reverse a Flash installation.

### Installing v1.2.0

1. Back up any custom Lua scripts and libraries. Charge above 50% and use a working charger for the update.
2. In PC Mode move older IPKs off the SD card and copy only your chosen IPK to the root. Safely eject the drive, leave PC Mode and connect the charger.
3. Open **About > Update** and follow the prompts. Keep the charger connected throughout the restart.
4. With Flash, a reader reporting `30-11-2026 07:58:17` should offer **FW Update**. Select **Install**, read the screens and press **Start** once. Wait for the menu. Readers on `I138-A FACTORY 50ms` already have the fix and should skip this step. Stop on any other starting marker or a failed power check. Never unlock or update either bootloader.
5. Verify **About** shows `v1.2.0`. For Flash, also verify `I138-A FACTORY 50ms` in `hw version`. The app version alone cannot confirm the FPGA update.

## I've installed it - everything looks the same

The upgrade is designed to be seamless: visually and functionally.
A good way to tell if the update worked is if your battery indicator is coloured, or if you see the "Plugins" option on the menu.

## The Plugins don't do anything (useful).

The plugins are designed as examples for developers : how to use the JSON UI framework, how to send commands to the proxmark, how to chain screens, etc.
Try DOOM for a "working" plugin.

## Translating plugins

Plugins are written in English. To show a plugin in another language, ship a translation pack next to it: `plugins/<name>/lang/<code>.json`, a flat JSON object mapping each English string the plugin shows to its translation. `<code>` matches a core language file in `data/lang/` (`fr`, `zh`, ...). Anything a pack does not cover falls back to the core pack (common labels such as "Back" or "Again" need no per-plugin entry) and then to English.

```
python tools/plugin_i18n.py extract my_plugin          # writes lang/en.json: every string the plugin shows
python tools/plugin_i18n.py fill my_plugin --lang fr   # scaffolds lang/fr.json with empty values to translate
python tools/plugin_i18n.py check my_plugin            # verifies coverage and placeholders
```

 - Keys are the exact English text from `manifest.json` (`name`), `ui.json` and the literals handed to `host.set_var()`, `host.show_toast()` and `host.set_progress()`. Keep `{placeholders}` and `%s` markers verbatim in the translation; text is translated before they are filled in.
 - A string built at runtime must go through `self.host.tr('template %s') % value`, so the template can be looked up before formatting.
 - The bundled plugins ship French and Chinese packs; `tools/plugin_i18n.py check --require` is the CI contract that keeps them complete.

## Companion PM3 Clients (for PC-Mode)

When your iCopy-X is in "PC-Mode", you can connect to your iCopy-X's Proxmark module directly from your computer.
Each release contains multi-platform binaries, compiled to match your device's version:
 - `clients-noflash.zip` : Contains windows, linux and macos clients for the "factory firmware" / "no flash" version
 - `clients-flash.zip` : Contains windows, linux and macos clients for the latest iceman / "flash" version.

### Using the companion client

1. Download the matching `clients-[flash|noflash].zip` for your IPK variant
2. Extract to a folder on your computer
3. Put your iCopy-X into PC-Mode
4. Connect via USB
5. Run: `proxmark3 /dev/ttyACM0` (Linux/macOS) or `proxmark3.exe COMx` (Windows)
Adjust `ttyACM0` and `COMx` according to the real port assigned to your iCopy-X.

## Screen Mirroring?

1) On your device, go to "Settings" and enable "Screen Mirror"
2) Reboot your iCopy-X (__important__)

On your computer:
1) Grab the `tools/screen_mirror/` tool from the repository.
2) Run: `python -m pip install -r requirements.txt`
3) Then: `python mirror_client.py`

And everything should work.

# Technical Bits

## Why
The last official iCopy-X update was in 2022. Without updates, for many users the device is an expensive paperweight.
Open-Sourcing the device gives new life to a very capable, well-made portable RFID tool.

## How

Over 350 hours of work. A 48-core, 96GB RAM QEMU testing environment.

The project was actually multiple projects in one, each one as complex and time-consuming as the other.

 - Reliable jailbreak + proof of concept
 - Mapping & Testing: Building exhaustive testing for every function, every logic branch down to the leaf
 - Replacing the UI layer, iterating against tests until complete
 - Building the middleware, iterating against tests until complete
 - Adding support for iceman fork (requires stable upgrade + flash mechanisms)
 - Rebuilding middleware to match iceman fork (or specifically, a compatibility layer)

### Great, but how?

After multiple PoCs, attempts, and failed iterations, the winning strategy was TDD - test driven design.

Despite its enormous complexity, the iCopy-X has a very well defined inputs and outputs - which is the core of TDD.

Based on the UI and possible proxmark outcomes, the entire logic tree was derived.

The iCopy-X was mocked entirely in QEMU, and exhaustive "flow" tests were built against every function. The branches were triggered by building thousands of
mocked RFID fixtures that would trigger Proxmark behavior.

Once the tests were functional, the UI layer was built and tested against the emulated flows.

When the UI was functional, the middleware was built, flow by flow.

When all flows were passing tests, real-device testing began, with thousands of traces being taken to replace the mocked behavior and confirm real behavior.

This process was then repeated across all phases: prototyping, "no flash", and finally "flash" versions.

The Github CI/CD pipelines and tooling evolved along the way to allow anyone to be able to compile without needing to build an environment locally.

## Who?

https://github.com/quantum-x from https://www.lab401.com

## I flashed my device and I don't like it and I want to go back to vanilla...

### Via the UI
Add a factory pm3 firmware image (found in an original .IPK archive:  `res/firmware/pm3/fullimage.elf`) inside the `res/firmware/pm3` folder of a "flash". Copy to your device, install and flash. Then, install the "noflash.ipk" on your device. __or__

### Via SSH
1) Connect to your device via SSH (You'll need USB-C Ethernet connector/hub): login: root/fa
2) Transfer the factory pm3 firmware image (found in an original .IPK archive:  `res/firmware/pm3/fullimage.elf`) to the icopy-x.
3) `systemctl stop icopy`
4) `/home/pi/ipk_app_main/pm3/proxmark3 /dev/ttyACM0 --flash --force --image /path/to/fullimage.elf`
5) Reboot your device, install "noflash.ipk"

### Via PC-Mode
1) Place your iCopy-X in PC-Mode
2) Use the latest proxmark3 client to flash your device: proxmark3 /dev/ttyACM0 --flash --force --image fullimage.elf

## Does this solve the "Boot Timeout" problem?
Not directly. "Boot Timeout" means that the GD32 (Microcontroller, that controls that hardware) hasn't received the signal to handoff the screen to the linux device / UI. There are multiple things that can cause this - but the fasted solution is: reflash the microSD card.

Please see the following page for more information, and factory images to reflash your microSD!
https://lab401.com/blogs/academy/icopy-xs-fixing-the-boot-timeout-problem

Once your device is reflashed and booting, you can apply the Open Source IPKs.

## Known issues

- Only tested on the iCopy-XS - other versions __probably__ will work with the no-flash version.
- External Auto-Hardnested UI tool: Out of scope, marked as non-critical
- On iceman firmware, issues with specific chipsets. These weren't detected by the module - it's a PM3 issue (or a problem with our testing fixtures)
  - GproxII
  - NexWatch
  - IDTek
  - Noralsy
- v1.2.0 Flash improves M1-4b L3 detection at contact and restores HF scanning after LF misses. Some T5577 cards still give no result in Scan Tag. See [issue 138](https://github.com/lab-401/icopy-x/issues/138#issuecomment-7941143795).
- v1.2.0 Flash uses the tested Iceman v4.23346 device client and PM3 application with the FPGA configuration from factory 1.0.90. See the [build notes](docs/RELEASE_PIPELINE.md#v120-device-components).
- The large legacy "Flow Tests" inventory still needs case-by-case rehabilitation. Current PRs are gated by maintained host tests and exact-package QEMU critical flows for both firmware profiles; those do not imply the entire legacy inventory passes. See [validation boundaries](docs/HOST_TESTS.md) and [QEMU CI](docs/QEMU_CI.md).
- **ICS Decoder**: See [accessory requirements and limitations](ICSDecoder.md#compatibility-and-limitations).

## Disclaimer

There are multiple hardware revisions of the iCopy-X.
Testing was performed against the first revision, but should work on all revisions.

For current development, see [contributor checks and review policy](CONTRIBUTING.md),
[maintainer physical testing](docs/PHYSICAL_TESTING.md), and the
[validated release pipeline](docs/RELEASE_PIPELINE.md). Physical hardware and
accessory coverage is recorded separately from host/QEMU results.

## Wait! There's a .so file! You said there's no closed source!
This is the jailbreak - the vanilla firmware requires a valid `version.so` to process an IPK.

# What's next

The goal of this project was to open-source the iCopy-X. The future maintenance is beyond the scope of the original project, but we hope that the community will appreciate the value of this project and keep it alive!

Some suggestions would be:

  - Integrate 4+ years of iceman repo functions, tag types and progress into the UI
  - Integrate new magic cards
  - Add support for additional LF/HF card types

# Licence

This code is distributed under PolyForm Noncommercial License 1.0.0.
Why this licence? When we'd discussed open-source with the original manufacturers they had concerns about cloning. Out of respect for the genuinely incredible hard work that they put into the iCopy-X - we do not want to be an avenue for cloners.

This code is intended for pentesters and RFID enthusiasts. It is intended to open a closed device to progress and provoke community evolution - not for profit.
If you plan on selling the code, selling an SD card with the code, or embedding the code or its derivatives in a device and selling the device: this is NOT permitted.