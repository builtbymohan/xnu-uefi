# Testing on a Samsung or a Pixel

HakiOS has no kernel platform for Samsung's Exynos or Google's Tensor, so these phones are not booted. They are
**read and reported**: OpenCore dumps the phone, names its chip, checks it against what HakiOS needs, and writes
`REPORT.md`. That is the test, and it is what makes a port possible later.

| Phone | What runs | Result |
| --- | --- | --- |
| Pixel 1 to 5 (Snapdragon) | everything: dump, build, boot from RAM with `fastboot boot` | as any Snapdragon phone ([Install](Install.md)) |
| Pixel 6 and later (Tensor) | dump, build of a draft folder, the report. Its bootloader has `fastboot boot`, but the kernel has no Tensor platform, so booting is not attempted | `REPORT.md` |
| Samsung with an Exynos | dump, the report | `REPORT.md` |
| Samsung with a Snapdragon (US, China, Japan models) | dump, build, the report. No RAM boot: Samsung's bootloader has no fastboot, and a boot image there goes into the `boot` partition (Download mode, Odin), which OpenCore never does | `REPORT.md` |

## How

1. Python 3.9 or newer and Google's [platform-tools](https://developer.android.com/tools/releases/platform-tools).
2. On the phone: Settings > About phone > tap the build number 7 times; Developer options > USB debugging on.
3. Plug it in, tap "Allow" on the phone, then:

```sh
./opencore doctor                       # what this computer lacks
./opencore                              # finds the phone, dumps it, builds the draft, prints the checklist
```

Or step by step: `./opencore dump` (add `--root` if the phone has root: the live device tree and the stock boot image are
read, read only), `./opencore info out/NAME/dump`, `./opencore build out/NAME/dump`. The checklist says `MISSING` for
what stops a boot and `NOTE` for what a boot would do without.

## What to send

**`out/NAME/REPORT.md`** and nothing else of `out/`. It holds the maker, model, codename, chip, Android version and the
checklist. It holds no serial number, IMEI, radio or Wi-Fi address, and not the name you gave the phone.

The dump next to it (`out/NAME/dump`) holds the maker's files (firmware, the stock device trees): keep it to yourself.
If a developer asks for more, they will say which file.

Nothing is written to the phone: the dump only reads, and root, when you give it, is used only to read.
