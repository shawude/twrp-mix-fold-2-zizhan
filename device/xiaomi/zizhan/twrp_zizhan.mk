# SPDX-License-Identifier: Apache-2.0
DEVICE_PATH := device/xiaomi/zizhan
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)
$(call inherit-product, vendor/twrp/config/common.mk)
$(call inherit-product, device/xiaomi/zizhan/device.mk)

PRODUCT_NAME := twrp_zizhan
PRODUCT_DEVICE := zizhan
PRODUCT_BRAND := Xiaomi
PRODUCT_MANUFACTURER := Xiaomi
PRODUCT_MODEL := 22061218C
PRODUCT_RELEASE_NAME := zizhan
PRODUCT_SHIPPING_API_LEVEL := 31
