# Contributing

Thank you. Three kinds of work are wanted, and each has a place to start.

| You have | Start here |
| --- | --- |
| a phone | `boot/opencore/Docs/AddingYourPhone.md` (Russian: `AddingYourPhone.ru.md`), then `boot/opencore/Docs/Adapting.md` |
| a kernel driver or a GPU | not here: [hackios-xnu-kernel](https://github.com/oosexgang/hackios-xnu-kernel) |
| a phone we cannot boot yet (Samsung, Pixel) | `boot/opencore/Docs/Testing.md`: read the phone and send the report |

## Before you open a pull request

```sh
python3 tools/boards.py check            # every phone's package is consistent
bash tools/check-publishable.sh          # nothing that must not be published
(cd boot/opencore && python3 -m unittest discover -s Utilities/tests)   # no phone needed
```

GitHub runs the same on every pull request.

## What never goes in

Vendor firmware (`*.bin`, `*.mbn`, `*_fw.h`), a device tree as a binary, any file of Apple's (an IPSW, an image, an
identity blob), your SMBIOS seed, keys. `tools/check-publishable.sh` looks for these. Darwin does not distribute
Apple's software and a pull request is not the place to start.

## Rules of the house

- One change, one pull request; say which phone you tried it on.
- A chip or a phone is "working" only after it ran on that hardware. A log of a failed boot is welcome and is not a failure.
- Do not weaken the guards of the validator (`AllowFlashWrite` and the write checks): OpenCore never writes a phone's
  storage, and a change that makes it do so will not be merged.
- By sending a change you agree it goes under the licence of the directory it lands in (`NOTICE.md`).

Talk to the developers: https://t.me/+IyKi1Hx3vdRlMTRi
