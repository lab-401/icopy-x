## iCopy-X Open {tag}

### Card detection and update reliability

- Flash restores detection of M1-4b L3 cards at contact. In [independent RC1 testing](https://github.com/lab-401/icopy-x/issues/138#issuecomment-7941143795), HF scanning also remained available after LF scans.
- Scan Tag now lets slower LF searches finish. A complete negative scan can take about 22 seconds. A stalled T55 command stops the scan instead of starting more probes.
- The updater checks fresh battery and charger readings. The reported GD32 error did not recur on the tester's upgrade.
- **LF detection remains incomplete.** Scan Tag still reported "No tag found" for two LF cards that factory 1.0.90 detected. We are tracking these cases in [issue 138](https://github.com/lab-401/icopy-x/issues/138).

### Choose one IPK

| Reader | Package | PC client |
| --- | --- | --- |
| Open v1.1.8 Flash or RC1 on the supported FPGA | `icopy-x-flash.ipk` | `clients-flash.zip` |
| Factory Proxmark firmware, keeping it unchanged | `icopy-x-noflash.ipk` | `clients-noflash.zip` |

Flash includes the tested {pm3_tag} Proxmark application, factory 1.0.90 FPGA configuration and updated device client. No Flash leaves the Proxmark unchanged and cannot roll back a Flash installation.

### Installation

1. For Flash, check `hw version` before upgrading. Expect {pm3_tag} with `30-11-2026 07:58:17` or `I138-A FACTORY 50ms`. Stop on any other marker. For a first migration from factory 1.0.90 to Flash, install [v1.1.8 Flash](https://github.com/lab-401/icopy-x/releases/tag/v1.1.8) first and verify the November marker.
2. Back up custom Lua files. Charge above 50%. In PC Mode move older IPKs off the SD card and copy just one IPK to its root. Safely eject, leave PC Mode and connect the charger.
3. Install via **About > Update**. Keep power connected through the restarts. The November FPGA should prompt for **FW Update**. Choose **Install**, follow the instructions and press **Start** once. RC1 readers already on the target FPGA should skip this step. Never unlock or update either bootloader.
4. Confirm **About** shows `{tag}`. For Flash verify the FPGA marker `I138-A FACTORY 50ms` in PC Mode. If a power check fails, stop and report the message.

## Companion PM3 Clients (for PC-Mode)

Connect to your iCopy-X's Proxmark module directly from your computer.

| File | PM3 version | Contents |
|------|------------|----------|
| `clients-flash.zip` | RRG/Iceman {pm3_tag} | Linux x86_64 + macOS + Windows CLI clients |
| `clients-noflash.zip` | Factory (iCopy-X original) | Linux, macOS and Windows factory clients |

### Using the companion client

1. Download the matching `clients-[flash|noflash].zip` for your IPK variant
2. Extract to a folder on your computer
3. Put your iCopy-X into PC-Mode
4. Connect via USB
5. Run: `proxmark3 /dev/ttyACM0` (Linux/macOS), `proxmark3.exe COMx` (Windows flash client), or `client.exe COMx` (Windows factory/no-flash client).
Adjust `ttyACM0` and `COMx` according to the real port assigned to your iCopy-X.
