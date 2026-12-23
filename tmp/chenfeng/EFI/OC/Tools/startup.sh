# Darwin OpenCore: commands the phone runs at every start, one a line, before its shell (Misc > Tools).
# The shell's commands: help lists them (ls, cd, cat, ps, df, mount, dmesg, sysctl, ioreg, ...).
# After a change: opencore root EFI (the RAM disk made again), then opencore boot EFI.
ls /
df
ps
