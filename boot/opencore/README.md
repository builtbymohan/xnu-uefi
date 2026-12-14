HakiOS OpenCore
===============

<p align="center"><img src="Docs/Images/boot-menu.png" width="640" alt="OpenCore Boot Menu on the phone's screen"></p>

-----

**A Hackintosh's way, for phones.** On a PC one makes an EFI folder, chooses the Mac to pretend to be, and boots. This is
the same for a phone: HakiOS (Darwin's XNU for Android hardware)
is started by its own UEFI, **OpenDuet**, which OpenCore builds and the phone's bootloader runs. Nothing is made per
phone and nothing of Apple's is in this repository.

<p align="center"><img src="Docs/Images/boot-chain.svg" width="820" alt="fastboot boot, ABL, OpenDuet, loader.efi, XNU, Boot Menu"></p>

## One click

| Where | What to do |
| --- | --- |
| On the phone (rooted) | the HakiOS app: **Install and start HakiOS**. It reads the phone, builds its EFI folder and UEFI, makes a copy of `boot` first, and restarts into HakiOS. Android stays beside it (volume up + power is HakiOS). |
| On a computer | open `HakiOS.command` (macOS, Linux) or `HakiOS.bat` (Windows). It waits for the phone, makes its EFI folder and boots it from RAM: nothing is written to the phone. |

```bash
./opencore                                         # the same, asking at each step
./opencore apple                                   # which iPhone Darwin is told it is (--model, --identity IPSW)
./opencore smbios EFI --generate                   # its serial number, MAC addresses, name: yours, made at random
./opencore dual EFI                                # Android and HakiOS both in boot, picked at start
```

Python 3.9+, Google's platform-tools, LLVM (`clang`, `ld.lld`, `llvm-objcopy`); `./opencore doctor` checks them. The
release kit (`tools/opencore-kit.py`) has the kernel, loader and UEFI built: Python and platform-tools are then all it needs.

## Which phones

| Chip | State |
| --- | --- |
| Qualcomm Snapdragon | **boots** on the phones with a port (`./opencore devices`); any other with an unlocked bootloader is read and described (`EFI/OC/DeviceTree`) the same way, and what it still lacks is listed. A new one: `./opencore init-device NAME --soc sm8550`, [Install](Docs/Install.md#a-phone-hakios-has-never-seen-for-example-a-xiaomi-13). |
| MediaTek | **dumped and drafted**: the phone and its chip are read and a board package is drafted. The HakiOS kernel has no MediaTek platform yet (`opencore info DUMP` says what is missing). |
| Samsung Exynos, Google Tensor | **dumped and reported**: the phone and its chip are read and checked, and `REPORT.md` says what HakiOS lacks. Not booted: the kernel has neither platform, and Samsung has no `fastboot boot`. For testers: [Testing](Docs/Testing.md) ([по-русски](Docs/Testing.ru.md)). A Pixel before the 6 and a Samsung with a Snapdragon are Snapdragon phones and go the Snapdragon way. |

What is shown is what has been seen on a phone, and each port records it in [Devices.json](Include/Devices.json).

## Documentation

- [Testing on a Samsung or a Pixel](Docs/Testing.md) ([по-русски](Docs/Testing.ru.md)): read and reported, not booted
- [Adapting a phone](Docs/Adapting.md) ([по-русски](Docs/Adapting.ru.md)): your own Snapdragon phone with the release kit,
  the kernel built and its sources not shared; what to send back
- [Install](Docs/Install.md): from a phone in fastboot to its shell; a phone HakiOS has never seen; which iPhone
- [Configuration](Docs/Configuration.md): every key of `config.plist`, with its type and failsafe
- [Sample.plist](Docs/Sample.plist): a whole config
- [Differences](Docs/Differences.md): beside OpenCore; how it boots, commands, layout, safety, limits
- [OpenDuet](Platform/OpenDuet/README.md): the UEFI ABL starts
- [Changelog](Changelog.md)

## Credits

- [Acidanthera](https://github.com/acidanthera/OpenCorePkg) for OpenCore, whose layout, config and validator this
  follows (no code of it is here)
- HakiOS for the kernel and loader it boots
- Apple for XNU
