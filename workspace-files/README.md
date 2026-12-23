# workspace-files — chenfeng local workspace (gitignored, never pushed)

Everything machine-local lives here instead of scattered home folders.
Only this README is tracked; all contents are gitignored.

```
workspace-files/
  darwin_kernel/      DK: kernel checkout, ios27 sparsebundle/IPSW work,
                      xnu tree, env tools, ssh keys, logs, var-apfs
  chenfeng-backup/    stock partition backups (boot_a, recovery_a,
                      vbmeta_a, vbmeta_system_a, vendor_boot_a, GPT)
                      + Darwin-backup/ copies pulled from the phone
  chenfeng-fw/        firmware pulled from the phone: parts/ (partition
                      images), image/ + vendor/ (extracted firmware)
```

Why each existed in `~` before:
- `~/darwin_kernel` — `tools/ios/env.sh` default work dir (`DK`): kernel
  repo, IPSW unpack, built images, GNU tools, SSH keys. Apple's files and
  multi-GB build output cannot go in git.
- `~/chenfeng-backup` — stock boot/recovery/vbmeta/GPT backups: the restore
  path if a flashed dual image loops. Per-phone, never share (serials in
  related dumps), never push.
- `~/chenfeng-fw` — modem/dsp/bluetooth partition images + extracted
  firmware (adsp, wpss, msbtfw12...). Proprietary blobs, per-device.

## New PC

```sh
git clone https://github.com/builtbymohan/xnu-uefi.git
cd xnu-uefi && git checkout chenfeng
tools/chenfeng-workspace.sh init     # dirs + kernel clone + placeholders
tools/chenfeng-workspace.sh status   # what is present / still missing
```

Then copy from the old machine (or re-pull from phone): backups into
`chenfeng-backup/`, firmware into `chenfeng-fw/`, IPSW + ssh keys into
`darwin_kernel/`. `tools/ios/env.sh` picks `workspace-files/` up
automatically once it exists; without it, legacy `~/darwin_kernel` etc.
keep working. Override anytime: `CHENFENG_WS=/path`, `DK=/path`.

## Reproducing the working `chenfeng` boot state

The live OpenCore config and startup script are whitelisted directly in
`.gitignore` (no duplicate backup copies):

- `tmp/chenfeng/EFI/OC/config.plist` (`metal_not=SpringBoard,iconservicesagent,WidgetRenderer_Default`, `adreno=21`, `backlight=2`, `gpr_sound=3`, `wifi=1`, `bt=2`, etc.)
- `tmp/chenfeng/EFI/OC/Tools/startup.sh`

And the `CMPhoto.framework` weak-link stub for `libdarwin-sb.dylib` /
`libdarwin-statusbar.dylib` (needed on macOS Xcode SDKs that omit private
frameworks) lives in `hakios-xnu-kernel` at
`darwin/userland/stub/CMPhoto.framework/CMPhoto.tbd` and is used
automatically by `darwin/userland/inj26.sh` (with ad-hoc `codesign`
fallback when Linux `ldid` is absent).

Setup, rebuild, and repack sequence:

```sh
tools/chenfeng-workspace.sh init
tools/ios/build.sh kernel chenfeng
cp workspace-files/darwin_kernel/xnu-12377-darwin/BUILD/obj/mach.development.bcm2837 tmp/chenfeng/EFI/OC/Kernel/kernel
BUILD=24B119 bash workspace-files/darwin_kernel/kernel/darwin/userland/inj26.sh
python3 tools/apfs/mkapfs.py -o workspace-files/darwin_kernel/ios27/root26-darwin.apfs -z --plain fw root=workspace-files/darwin_kernel/ios27/root26-darwin-tree
cp workspace-files/darwin_kernel/ios27/root26-darwin.apfs tmp/chenfeng/EFI/OC/{RamDisk,Darwin,Kernel}/root.apfs
boot/opencore/opencore dual tmp/chenfeng/EFI --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img --arg darwin.keys=invert -o tmp/chenfeng/dual-flash.img
```

Intentionally **not** committed to GitHub: proprietary Xiaomi firmware
(`chenfeng-fw/`), raw partition backups (`chenfeng-backup/`), Apple
IPSW/system images (`ios27.sparsebundle`, `system27-full.apfs.spool`),
private SSH keys (`darwin_kernel/ssh/`), and session chat logs.
