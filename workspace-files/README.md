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
