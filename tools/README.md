# Tools

What is run from a checkout, besides the builds. Each says what it does with `--help` or in its
first lines; `make` lists the common ones.

| Tool | What it does |
| --- | --- |
| `boards.py` | The boards as data. Validates board and SoC files (`check`), says what a board has on and what it can turn on next (`status`), takes a package being started through the steps of `Documentation/porting.md` and says what is left before its first boot, the template's words left in a comment among it (`doctor`), starts a board from a phone's Android device tree (`new`), writes the tables the code is built with (`gen`, which takes every package or none). The tools that work on one phone (`image.py`, `mkboot.py`, `phone-ready.py`, `./bench`) take its packages through `boards.usable()`: another package that fails the check is left out with a note. |
| `boards.py compare BOARD --dts FILE` | A board and its SoC file against an Android device tree: each value as in the tree, different, or not in any tree. For checking a file written by hand, or one that is years old, against the phone's own tree. |
| `boards.py data BOARD` | One board as boot data, for a kernel and a loader that were not built with it: Darwin OpenCore puts it into the boot image. |
| `boarddata.py` | What `boards.py data` writes and `board_fields.h` that `gen` writes, both from `struct darwin_board` (`drivers/board/board.h`). A module, not a command. |
| `devicetree.py` | What `boards.py new --dts` reads from a device tree: the blocks' addresses, the panel's brightness control, the cores, the keys. A module, not a command. |
| `device.py` | Device packages: brings a phone's package into the checkout from the `devices` branch, a directory or a repository of its own (`add`, `--from URL`), lists what there is (`available`, `list`), takes one out (`remove`), takes each again from where it came (`update`), sends one made here to where packages are kept (`export`), makes a phone's own repository (`init`). |
| `logcheck.py` | What a run's log says, part by part: which came up, which stopped and the line that says why, which were not asked for; the kernel started, panicked, came back. `./bench run` ends with it; `--all` gives every line of each part, `--against OLD` what changed since another run. |
| `image.py` | One image for a phone (Documentation/images.md): builds it (`build`), puts it into a phone's repository without Apple's data (`publish`), gives a published one the identity of your own IPSW (`personalize`), says what one holds (`show`), takes one apart (`extract`). |
| `package.py` | The zip a phone is started with: `boot.img`, `start.sh` / `start.bat`, the instructions and checksums, in `out/target/product/NAME`. `--mode open` (the default) has nothing of Apple's and `boot.img` is read back to make sure; `--mode full` holds your own system and its zip is named `PRIVATE`. |
| `brunch.py NAME` | One command from a checkout to that zip: the phone's package, the loader, the kernel (`--release` for XNU's `RELEASE`), what is missing named before the long build ([building.md](../Documentation/building.md)). |
| `opencore-kit.py` | A release kit: one zip with OpenCore and the built kernel and loader, for a computer with only Python and platform-tools. Unzip, plug the phone in, open `Darwin.command` or `Darwin.bat`. `--twrp`: the ZIP a custom recovery flashes, with `--install` the one that puts the UEFI in its place ([TWRP.md](../boot/opencore/Docs/TWRP.md)). |
| `mk-duetboard.py` | Makes `Board.S` of OpenDuet, the UEFI, from its Swift (`boot/opencore/Platform/OpenDuet/Swift`). `--check` says whether it is current; `--native FILE` builds the same for this computer, to try it on a device tree. |
| `ios/` | Darwin 27 (iOS 27.2) for the phones of `arch/arm64/boot/dts`, from your own IPSW, with [hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel)'s kernel: `prepare.sh` makes the work directory outside the checkout (that kernel's repository with `hakios-mac.patch`, the SDK, ldid), `build.sh` the kernel and the images, `run.sh` starts them on a phone from RAM through Darwin OpenCore's UEFI. Nothing of Apple's leaves the work directory ([iOS.md](../boot/opencore/Docs/iOS.md)). |
| `opencore.sh` | The OpenCore kit (`boot/opencore`) with this checkout's kernel and loader: reads a Snapdragon phone over ADB or takes its profile, builds the EFI folder and `boot.img`, boots from RAM. |
| `qemu-kernel.sh KERNEL` | Boots a kernel of this repository in QEMU's `virt` machine through the loader, as a phone boots it, and keeps what it says on the serial port and, with `--screen FILE`, a picture of its screen. Types on its console (`--type`), gives it a disk, sound, a forwarded port and QMP for touches; `--interactive` makes this terminal its console, `--window` shows its screen. Its head lists every option ([Documentation/qemu.md](../Documentation/qemu.md)). |
| `qemu-bench.sh [--rounds N] KERNEL [KERNEL2]` | The kernel's costs (qemu-init's `bench`: a system call, the clock, a pipe, a switch between processes, a Mach message, a page fault, a fork) for one kernel or two side by side, each booted some rounds in QEMU, the median kept, and how the second compares in per cent. On a Mac with Apple's processors QEMU runs the kernel on the processor itself (HVF): the numbers are then a real core's. |
| `qemu-root.sh OUT.img` | A root for the kernel in QEMU made of nothing of Apple's: an APFS image with `/dev`, `/mnt`, `/tmp` and `/sbin/launchd`, which is `qemu-init/` built as a static program. The kernel runs it as its first process; it says what the kernel says of itself, then is a shell whose commands try the rest of the kernel. |
| `analyze-userland.sh [--why]` | clang's static analyzer on the Darwin side's libraries and programs (`userland/userland/src`, `darwin/userland`) against the SDK; what it finds is listed for a person to judge. The kernel's side is `kernel/syntax-check.sh --analyze [--why]`. |
| `bootargs.py` | Finds every boot argument the kernel reads, with the comment that describes it, and writes `Documentation/boot-args.md` (`--write`; `--check` says whether it is current). |
| `components.py` | Checks that `components` pins what the fetching scripts pin. |
| `check-links.py` | Checks that every link and every repository path in the documentation points at something. |
| `translations.py [--check]` | The documents' translations (`*.zh.md`): each one's original, the commit it was translated from, and how many commits have changed the original since; `--check` refuses one whose header names no original or no commit of the repository. |
| `files.py [-z] [--others] [PATTERN...]` | The repository's files, as the checks go over them: `git ls-files` in a checkout; in a release's tree, which has no git, the list the release put there (`.tracked-files`), else what is on disk without build output. |
| `check-publishable.sh` | Looks for what must never be published: binaries, firmware, Apple's shader code, home directories, keys. |
| `heredoc-python.py` | Takes the Python out of the shell scripts' quoted here-documents (`python3 - <<'PY'`), parses it, and writes it out for pyflakes' checks. |
| `lint.sh` | All of the checks of form in one: syntax of every script, shellcheck, pyflakes' checks (ruff or pyflakes) of every Python script and here-document, the checks above. `make lint`. |
| `mk-focaltech-fw.py` | Makes the header one touch driver includes from a firmware file of your own phone. The firmware is not in the repository. |
| `boardfile.py` | Reads and writes board and SoC files: the syntax of a device tree source, the one a porter reads in the phone's Android tree. A module of `boards.py`, not a command. |
| `defconfig.py NAME` | The boot arguments of a defconfig of `arch/arm64/configs` (or of a file), on one line; `--list` names every defconfig with its first line. `./bench`, `tools/qemu-kernel.sh` and `tools/image.py` read them through it. |
| `kconfig.py check`, `list`, `config`, `header`, `savedefconfig` | The kernel's configuration (Kconfig): which drivers the kernel starts, of the fragments in `arch/arm64/configs/kconfig/` (or `KCONFIG_FRAGMENTS`). `check` reads every Kconfig file and fragment and the `CONFIG_` the drivers ask for. [Documentation/kconfig.md](../Documentation/kconfig.md). |
| `gen_headers.py [FRAGMENT...]`, `gen_headers.py --user` | Every header the build makes, in one place: the board tables and `kconfig.h` into `build/boards` (the kernel's build, the loader's and the tests run it); with `--user` the headers user space shares with the kernel, without the kernel's part, into `build/headers`, each compiled on its own. |
| `identity.py` | A phone's identity: the seed the loader makes its serial numbers, ECID and addresses from (`identity=` among the boot arguments), kept per phone. |
| `kernel-view.sh DIR` | The kernel's files of ours laid out at their paths in its tree, as links to the repository's: what the host tests include (`drivers/board` as `bsd/dev/board`, and so on). |
| `mk-libdeflate.sh` | Puts the decompressing half of libdeflate into the kernel tree, for the APFS driver's compressed files. |
| `qupclocks.py` | The clocks of a serial engine, for `touch { }` of a board file, out of Linux's clock driver for the SoC. |
| `recording.py` | A video of a screen recording the kernel's display driver left (`rec_secs=N`, `./bench recording`). |
| `apfs/` | APFS on this machine, from the kernel's own sources: `mkapfs.py` makes images, `apfs-tool` reads and checks them, `mksparse.py` makes the sparse images `/dev/rsp0` stands for; their tests (`run-tests.sh`). |
| `qemu/` | Helpers for a kernel in QEMU: `screendump.sh` (a picture of its screen), `touch.py` (a touch through QMP). |
| `qemu-init/` | The program that is `/sbin/launchd` of `qemu-root.sh`'s root: says what the kernel says of itself, then a shell whose commands try the rest of the kernel. |
| `sapd/` | The App Store's SAP (Mescal) signer for the phone: the service's source and `build-ios.sh`, which cross-builds it on Linux with ipatool's engine and Unicorn and gathers the Apple files it reads. [sapd/README.md](sapd/README.md) |

The tools need Python 3.12 or newer and git, nothing else. They are tested in `workbench/`
(`boards_test.py`, `device_test.py`, `bootargs_test.py`, `tools_test.py`), in small repositories of
their own.

The kernel's own tools (assembling the tree, taking work back, verifying, the syntax check, the
build) are in `kernel/`; the loader's build is `arch/arm64/boot/build.sh`; what builds Darwin images and starts a
phone is in `darwin/tools/`.
