# 在 @TITLE@ 上运行 HakiOS

> 英文原文：[INSTALL.md](INSTALL.md)，译自提交 5892e4eb。译文如与原文不一致，以原文为准。

[English](INSTALL.md) · [Русский](INSTALL.ru.md)

在手机上**从内存启动** Apple 开源的 XNU 内核。不安装也不刷写任何内容：重启手机（长按电源键 15 秒），
Android 即恢复原样。唯一的写入：如果手机有 `logdump` 分区（用于保存崩溃转储），加载器会把自己的日志写在那里。

**能看到什么：** 手机屏幕上的内核日志，然后是 HakiOS 启动菜单和命令行。
**没有什么：** 没有 iOS，也没有任何 Apple 程序。本安装包不含任何 Apple 的内容。

这是用于测试的非官方版本，仅适用于 `@PRODUCT@`：脚本会检查机型，其他机型一律拒绝启动。

## 1. 电脑（只需一次）

安装 Android platform-tools（`fastboot`）：

| 系统 | 命令 |
| --- | --- |
| Windows | `winget install Google.PlatformTools` |
| macOS | `brew install --cask android-platform-tools` |
| Debian、Ubuntu | `sudo apt install adb fastboot` |

也可以把 Google 的 `platform-tools` 文件夹解压到这些文件旁边。

## 2. 手机（只需一次）

使用厂商的官方工具解锁 bootloader。**解锁会清除手机上的全部数据**，请先备份。

## 3. 启动

1. 解压整个 zip。
2. 关机后按住**电源键 + 音量下键**进入 bootloader，插上数据线。
3. Windows：双击 `start.bat`。macOS、Linux：在终端运行 `./start.sh`。
4. 输入 `y`。

## 如果没有成功

| 现象 | 处理办法 |
| --- | --- |
| `no phone in fastboot` | 换一根线或换一个 USB 口；Windows 下 bootloader 需要 Google USB 驱动。 |
| `this phone says it is "..."` | 安装包对应的是其他机型，不要强行启动。 |
| `the bootloader is locked` | 见第 2 步。 |
| 屏幕停在厂商 logo | 长按电源键 15 秒。反馈时请附上机型和 `META/build_info.txt`。 |
