# Adding your phone

Two small folders, sent as a pull request. No kernel code is needed for a phone whose SoC we already know.

## 1. Name it properly

- The vendor folder is the maker in lowercase, no spaces: `xiaomi`, `oneplus`, `nothing`, `motorola`, `sony`, `asus`.
- The codename is Android's internal name, not the marketing name: `adb shell getprop ro.product.device`.

```
device/xiaomi/redwood/       POCO X5 Pro (what we started with)
device/oneplus/salami/       OnePlus 11 (not oneplus/11)
```

If two models share a codename, say so in the README of your package.

## 2. Make the starting files

```sh
./opencore init-device salami --soc sm8550 --vendor oneplus --title "OnePlus 11"
python3 tools/boards.py new salami --soc sm8550 --dts your-phone.dts
```

The first writes `device/oneplus/salami/` (`product.json`, `board.mk`, `darwin_salami.mk`). The second writes the board's
description in `arch/arm64/boot/dts/salami/` (`board.dts`, `soc.dtsi`); with `--dts` it fills in what it can read from
your phone's Android device tree. `arch/arm64/boot/dts/_template/board.dts` explains every key.

## 3. What differs between makers

Check these against `./opencore dump`; do not copy Xiaomi's values.

- Screen size and framebuffer address: from the dump, not the spec sheet.
- Boot image: header version, page size, A/B, dynamic partitions. Newer OnePlus and Oppo phones often use a newer header
  and a separate `vendor_boot`; if `./opencore info` complains, look there first.
- Unlocking: OnePlus, Oppo and Realme have their own steps. Unlock first and check `fastboot boot` works on a stock image.
- `fastboot boot` itself: some bootloaders refuse it even unlocked. Then the phone is only read and reported, which is a useful result.
- Touch, panel, buttons, sound, Wi-Fi are wired differently on every phone. Leave drivers off at first and turn them on
  one by one (`./opencore settings out/NAME/EFI --enable NAME`).
- A SoC with no file in `device/qcom/` yet needs one, and its block addresses in `soc.dtsi`. Say which numbers you read
  from a device tree and which you guessed.
- Samsung has no `fastboot boot` and a Pixel 6 or newer is Tensor: both are read and report only for now
  (`boot/opencore/Docs/Testing.md`).

## 4. Send it back

Open a pull request with only: `device/VENDOR/CODENAME/`, `arch/arm64/boot/dts/CODENAME/`, the output of
`./opencore info out/CODENAME/dump` and `python3 tools/boards.py doctor CODENAME`, the log
(`./opencore log out/CODENAME`), and the phone's model, codename and Android build. Never send firmware, Apple's files
or an identity blob. A phone that does not boot is still worth a pull request when the log is in it.
