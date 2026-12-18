The first release of the UEFI on its own. Flash a ZIP in TWRP and it builds a UEFI for the phone it is on.

**Start with `Darwin-OpenCore-TWRP.zip`.** It writes no partition: it leaves `UEFI-NAME.img` beside itself, and you start that with `fastboot boot UEFI-NAME.img`.

`Darwin-OpenCore-TWRP-install.zip` puts the UEFI in the recovery's place. It copies the partition first, but try the other one before it and read [TWRP.md](https://github.com/oosexgang/xnu-uefi/blob/main/boot/opencore/Docs/TWRP.md#in-the-recoverys-place).

### New

- The UEFI is made on the phone, from what the phone says about itself. Works with ABL and with LK boot images.
- adb in the UEFI: a shell, the log, partitions read only, a system sent into memory and started from there.
- The loader reads the phone's own firmware, its screen and its backlight from the phone, with no list of models.
- More memory for iOS: about 900 MB on the POCO X5 Pro.

### Seen working

The UEFI has come up on a POCO X5 Pro (Snapdragon 778G) and on a phone with MediaTek's MT6762. adb and iOS were only seen on the POCO X5 Pro.

### Good to know

- The ZIPs have the UEFI and the loader, **no kernel and no iOS**.
- These two ZIPs were put together by GitHub from this tag. `SHA256SUMS` has their checksums.
- Something went wrong? Open an issue with `REPORT.md` and a photo of the screen. Keep the `dump/` folder to yourself.

Everything that changed: [Changelog](https://github.com/oosexgang/xnu-uefi/blob/main/boot/opencore/Changelog.md).
