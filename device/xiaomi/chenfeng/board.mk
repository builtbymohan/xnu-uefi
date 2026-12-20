# Board hardware config for Xiaomi 14 Civi (chenfeng)
include device/common/DarwinConfig.mk

TARGET_BOARD_PLATFORM := cliffs
TARGET_BOOTLOADER_BOARD_NAME := chenfeng
TARGET_SOC := sm8635
TARGET_DEVICE_DIR := device/xiaomi/chenfeng
TARGET_DEFAULT_DEFCONFIG := qcom_generic
BOARD_FRAMEBUFFER_BASE := 0xE3940000
BOARD_DISPLAY_WIDTH := 1236
BOARD_DISPLAY_HEIGHT := 2750
