# SPDX-License-Identifier: Apache-2.0
DEVICE_PATH := device/xiaomi/zizhan
PRODUCT_USE_DYNAMIC_PARTITIONS := true
PRODUCT_BUILD_RECOVERY_IMAGE := true
PRODUCT_BUILD_BOOT_IMAGE := false
PRODUCT_BUILD_VENDOR_BOOT_IMAGE := false
PRODUCT_BUILD_INIT_BOOT_IMAGE := false
PRODUCT_BUILD_SUPER_PARTITION := false
PRODUCT_PACKAGES += update_engine_sideload \
    android.hardware.boot@1.2-service \
    android.hardware.boot@1.2-impl-qti.recovery \
    fastbootd \
    bootctl \
    qcom_decrypt \
    qcom_decrypt_fbe
PRODUCT_COPY_FILES += $(call find-copy-subdir-files,*,$(DEVICE_PATH)/recovery/root,recovery/root)
PRODUCT_SYSTEM_PROPERTIES += ro.twrp.target=zizhan ro.twrp.stock=OS2.0.10.0.VLRCNXM
