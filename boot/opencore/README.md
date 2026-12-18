Darwin OpenCore
===============

<p align="center"><img src="Docs/Images/boot-menu.png" width="640" alt="OpenCore Boot Menu on the phone's screen"></p>

-----

**A Hackintosh's way, for phones.** On a PC one makes an EFI folder, chooses the Mac to pretend to be, and boots. This is
the same for a phone: Darwin (XNU for Android hardware)
is started by its own UEFI, **OpenDuet**, which OpenCore builds and the phone's bootloader runs. Nothing is made per
phone and nothing of Apple's is in this repository.

<p align="center"><img src="Docs/Images/boot-chain.svg" width="820" alt="fastboot boot, ABL, OpenDuet, loader.efi, XNU, Boot Menu"></p>

## One click

| Where | What to do |
| --- | --- |
| On the phone (rooted) | the Darwin app: **Install and start Darwin**. It reads the phone, builds its EFI folder and UEFI, makes a copy of `boot` first, and restarts into Darwin. Android stays beside it (volume up + power is Darwin). |
| In TWRP | flash `Darwin-OpenCore-TWRP.zip`: it reads the phone and makes its UEFI on the phone itself, to start with `fastboot boot`. No partition is written. `Darwin-OpenCore-TWRP-install.zip` also puts it in the recovery's place. [TWRP](Docs/TWRP.md) ([по-русски](Docs/TWRP.ru.md)). |
| On a computer | open `Darwin.command` (macOS, Linux) or `Darwin.bat` (Windows). It waits for the phone, makes its EFI folder and boots it from RAM: nothing is written to the phone. |

```bash
./opencore                                         # the same, asking at each step
./opencore apple                                   # which iPhone Darwin is told it is (--model, --identity IPSW)
./opencore smbios EFI --generate                   # its serial number, MAC addresses, name: yours, made at random
./opencore dual EFI                                # Android and Darwin both in boot, picked at start
```

Python 3.9+, Google's platform-tools, LLVM (`clang`, `ld.lld`, `llvm-objcopy`); `./opencore doctor` checks them. The
release kit (`tools/opencore-kit.py`) has the kernel, loader and UEFI built: Python and platform-tools are then all it needs.

## Which phones

| Chip | State |
| --- | --- |
| Qualcomm Snapdragon | **boots** on the phones with a port (`./opencore devices`); any other with an unlocked bootloader is read and described (`EFI/OC/DeviceTree`) the same way, and what it still lacks is listed. A new one: `./opencore init-device NAME --soc sm8550`, [Install](Docs/Install.md#a-phone-darwin-has-never-seen-for-example-a-xiaomi-13). |
| Snapdragon 820/821 and older (LK) | **OpenDuet and the loader only**, and not tried on a phone yet: the bootloader is supported, but the kernel needs ARMv8.2 and a GICv3. [LK](Docs/LK.md) ([по-русски](Docs/LK.ru.md)). |
| MediaTek | **OpenDuet and the loader only** ([LK](Docs/LK.md), [по-русски](Docs/LK.ru.md)), seen to start on an MT6762; it answers adb where the USB controller is a MUSB (not tried on a phone yet): the phone and its chip are read and a board package is drafted. The Darwin kernel has no MediaTek platform yet (`opencore info DUMP` says what is missing). |
| Samsung Exynos, Google Tensor | **dumped and reported**: the phone and its chip are read and checked, and `REPORT.md` says what Darwin lacks. Not booted: the kernel has neither platform, and Samsung has no `fastboot boot`. For testers: [Testing](Docs/Testing.md) ([по-русски](Docs/Testing.ru.md)). A Pixel before the 6 and a Samsung with a Snapdragon are Snapdragon phones and go the Snapdragon way. |

What is shown is what has been seen on a phone, and each port records it in [Devices.json](Include/Devices.json).

## Documentation

- [Testing on a Samsung or a Pixel](Docs/Testing.md) ([по-русски](Docs/Testing.ru.md)): read and reported, not booted
- [Adapting a phone](Docs/Adapting.md) ([по-русски](Docs/Adapting.ru.md)): your own Snapdragon phone with the release kit,
  the kernel built and its sources not shared; what to send back
- [From TWRP](Docs/TWRP.md) ([по-русски](Docs/TWRP.ru.md)): one ZIP that makes the UEFI on the phone
- [Darwin 27 on the phone](Docs/iOS.md) ([по-русски](Docs/iOS.ru.md)): the kernel and iOS 27.2's images built from your own
  IPSW, started from RAM through this UEFI
- [Phones with LK](Docs/LK.md) ([по-русски](Docs/LK.ru.md)): from before ABL, and how far they get
- [Install](Docs/Install.md): from a phone in fastboot to its shell; a phone Darwin has never seen; which iPhone
- [Configuration](Docs/Configuration.md): every key of `config.plist`, with its type and failsafe
- [Sample.plist](Docs/Sample.plist): a whole config
- [Differences](Docs/Differences.md): beside OpenCore; how it boots, commands, layout, safety, limits
- [OpenDuet](Platform/OpenDuet/README.md): the UEFI ABL starts
- [Changelog](Changelog.md)

## Credits

- [Acidanthera](https://github.com/acidanthera/OpenCorePkg) for OpenCore, whose layout, config and validator this
  follows (no code of it is here)
- Darwin for the kernel and loader it boots
- Apple for XNU
