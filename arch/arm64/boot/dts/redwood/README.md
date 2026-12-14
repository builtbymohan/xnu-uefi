# POCO X5 Pro 5G (`redwood`)

| | |
| --- | --- |
| Device | Xiaomi POCO X5 Pro 5G (redwood) |
| SoC | Qualcomm Snapdragon 778G (SM7325); `soc.dtsi` |
| Used by | HakiOS OpenCore (`boot/opencore`): its app and CLI start this phone from this package, not from the draft the board tool makes of the phone's tree, which lists no drivers |

## State

| What | Feature / boot argument | State |
| --- | --- | --- |
| Touch | `touch-goodix` / `touchscreen=1` | Seen working: the FocalTech FT3680 that some units have is driven by the same feature (`board/goodix.c`; `vendor-pins` say which controller is fitted), reports and finger positions in the log |
| Buttons | `buttons-pmic` / `buttons=1` | Seen working (PMK8350 power-on block, PM7325 GPIO6 volume up) |
| CPU frequency | `cpufreq-epss` / `cpufreq=1` | Listed |
| GPU | Adreno 642L (`gpu-a660`) / `gpu=1 metal=1` | Listed |
| Battery | `battery-uefi` | Listed |

All cores: `cpus=8 bootcpu=7` (the app's options have it as a switch). The phone-specific partition entry (`storage { }`)
is not part of this package: write it into your own copy if you use `ufs_write=1`.
