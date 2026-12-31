# SPDX-License-Identifier: Apache-2.0
DEVICE_PATH := device/xiaomi/zizhan
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_VARIANT := generic
TARGET_BOARD_PLATFORM := taro
TARGET_BOOTLOADER_BOARD_NAME := taro
TARGET_NO_BOOTLOADER := true
TARGET_OTA_ASSERT_DEVICE := zizhan
TARGET_NO_KERNEL := true
# TeamWin libtar and crypto reference the legacy AIDL backend on 14.1.
NEED_AIDL_NDK_PLATFORM_BACKEND := true

# A dedicated, kernel-free v4 recovery. The original boot and vendor_boot
# supply the kernel, DTB and first-stage module set.
BOARD_BOOT_HEADER_VERSION := 4
BOARD_MKBOOTIMG_ARGS += --header_version $(BOARD_BOOT_HEADER_VERSION)
BOARD_KERNEL_PAGESIZE := 4096
BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE := true
BOARD_RAMDISK_USE_LZ4 := true
BOARD_RECOVERYIMAGE_PARTITION_SIZE := 104857600
BOARD_FLASH_BLOCK_SIZE := 262144
BOARD_USES_METADATA_PARTITION := true
BOARD_HAS_NO_REAL_SDCARD := true
BOARD_HAS_LARGE_FILESYSTEM := true
BOARD_SUPER_PARTITION_SIZE := 9126805504
BOARD_SUPER_PARTITION_GROUPS := qti_dynamic_partitions
BOARD_QTI_DYNAMIC_PARTITIONS_SIZE := 9122611200
BOARD_QTI_DYNAMIC_PARTITIONS_PARTITION_LIST := system system_ext product vendor vendor_dlkm odm mi_ext
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
TARGET_USES_MKE2FS := true
TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/recovery.fstab

AB_OTA_UPDATER := true
AB_OTA_PARTITIONS := boot dtbo odm product recovery system system_ext vbmeta vbmeta_system vendor vendor_boot vendor_dlkm
BOARD_USES_QCOM_DECRYPTION := true
BOARD_USES_QCOM_FBE_DECRYPTION := true
TW_INCLUDE_CRYPTO := true
TW_INCLUDE_CRYPTO_FBE := true
TW_USE_FSCRYPT_POLICY := 2
TW_INCLUDE_FBE_METADATA_DECRYPT := true
TW_INCLUDE_FASTBOOTD := true
TW_NO_FLASH_CURRENT_TWRP := true
TW_EXCLUDE_TWRPAPP := true
TW_EXCLUDE_MTP := true
TW_NO_HAPTICS := true
TW_NO_LEGACY_PROPS := true
TW_USE_TOOLBOX := true
TW_ENABLE_FS_COMPRESSION := true
TW_DEVICE_VERSION := zizhan-cover-os2
TW_THEME := portrait_hdpi
TW_EXTRA_LANGUAGES := true
TW_DEFAULT_LANGUAGE := zh_CN
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
TARGET_RECOVERY_OVERSCAN_PERCENT := 0
TW_ROTATION := 0
TW_FRAMERATE := 60
TW_BRIGHTNESS_PATH := "/sys/class/backlight/panel1-backlight/brightness"
TW_MAX_BRIGHTNESS := 4095
TW_DEFAULT_BRIGHTNESS := 200
TW_INPUT_BLACKLIST := "fts-pri"
TW_USE_MODEL_HARDWARE_ID_FOR_DEVICE_ID := true
TW_NO_SCREEN_TIMEOUT := true

# TeamWin 14.1 links the platform variants in libtar and recovery.
TW_RECOVERY_ADDITIONAL_RELINK_LIBRARY_FILES += \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.security.apc-ndk_platform.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.security.authorization-ndk_platform.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.security.maintenance-ndk_platform.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.system.keystore2-V1-ndk_platform.so
