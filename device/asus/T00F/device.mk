 #
# Copyright 2013 The Android Open-Source Project
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

BOARD_TOUCHSCREEN_DRIVER := synaptics_dsx

DEVICE_PACKAGE_OVERLAYS := \
    device/asus/T00F/overlay

PRODUCT_ENFORCE_RRO_TARGETS := \
    framework-res

# Art, Dalvik heap (2GB tuned to minimize GC pauses in heavy media apps), USAP pool & HWUI caches
PRODUCT_PROPERTY_OVERRIDES += \
    ro.config.zram=true \
    dalvik.vm.dex2oat-swap=false \
    dalvik.vm.dex2oat-threads=2 \
    dalvik.vm.boot-dex2oat-threads=2 \
    dalvik.vm.background-dex2oat-threads=1 \
    dalvik.vm.background-dex2oat-cpu-set=0 \
    dalvik.vm.dex2oat-cpu-set=0,1 \
    dalvik.vm.heapstartsize=16m \
    dalvik.vm.heapgrowthlimit=256m \
    dalvik.vm.heapsize=512m \
    dalvik.vm.heaptargetutilization=0.75 \
    dalvik.vm.heapminfree=2m \
    dalvik.vm.heapmaxfree=16m \
    persist.device_config.runtime_native.usap_pool_enabled=true \
    persist.device_config.runtime_native.usap_pool_size_max=3 \
    persist.device_config.runtime_native.usap_pool_size_min=1 \
    persist.device_config.runtime_native.usap_refill_threshold=1 \
    persist.device_config.runtime_native.usap_pool_refill_delay_ms=1000 \
    ro.hwui.texture_cache_size=48 \
    ro.hwui.layer_cache_size=32 \
    ro.hwui.path_cache_size=12 \
    ro.hwui.r_buffer_cache_size=6 \
    ro.hwui.drop_shadow_cache_size=4

# Keep system_server compact and deduplicate core/VNDK libs to fit the 1259 MiB
# /system partition while retaining JIT/runtime performance.
PRODUCT_SYSTEM_SERVER_COMPILER_FILTER := speed-profile
PRODUCT_ART_TARGET_INCLUDE_DEBUG_BUILD := false
# Linux 3.10.107 lacks userfaultfd(2) and MREMAP_DONTUNMAP; disable UFFD GC so
# dexpreopt builds CC-GC boot/system_server images and sets ro.dalvik.vm.enable_uffd_gc=false.
# Otherwise odrefresh invalidates /system preopt artifacts and stalls before bootanimation.
PRODUCT_ENABLE_UFFD_GC := false
TARGET_VNDK_USE_CORE_VARIANT := true

# Asus properties
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += \
    ro.build.asus.sku=WW \
    persist.sys.usb.config=mtp \
    ro.adb.nonblocking_ffs=false \
    sys.usb.ffs.aio_compat=1

# Audio
# audio.a2dp.default dropped: on Android 14 it has no //apex_available:platform
# (fatal in platform_availability_check.mk); provided by com.android.btservice APEX.
PRODUCT_PACKAGES += \
    android.hardware.audio@2.0-impl \
    android.hardware.audio.effect@2.0-impl \
    libshim_audio \
    libtinycompress \
    libtinyalsa \
    audio.r_submix.default \
    audio.usb.default \
    FMRadio

PRODUCT_COPY_FILES += \
    device/asus/T00F/bin/bcm_fm_probe:$(TARGET_COPY_OUT_SYSTEM)/bin/bcm_fm_probe \
    device/asus/T00F/audio/asound.conf:system/etc/asound.conf \
    device/asus/T00F/audio/audio_policy.conf:system/etc/audio_policy.conf \
    device/asus/T00F/audio/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/a2dp_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/a2dp_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/usb_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/usb_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/r_submix_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/r_submix_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/audio_policy_volumes.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_volumes.xml \
    frameworks/av/services/audiopolicy/config/default_volume_tables.xml:$(TARGET_COPY_OUT_VENDOR)/etc/default_volume_tables.xml \
    device/asus/T00F/audio/route_criteria.conf:system/etc/route_criteria.conf

# Bluetooth
PRODUCT_COPY_FILES += \
    device/asus/T00F/bluetooth/bt_vendor.conf:system/etc/bluetooth/bt_vendor.conf

PRODUCT_PROPERTY_OVERRIDES += \
    bt.hfp.WideBandSpeechEnabled=true

# Bluetooth HAL
# libbt-vendor has no module on Android 14; installed via T00F-vendor-blobs.mk PRODUCT_COPY_FILES
PRODUCT_PACKAGES += \
    android.hardware.bluetooth@1.0-impl

# Camera
PRODUCT_PACKAGES += \
    android.hardware.camera.provider@2.4-impl \
    camera.device@3.2-impl \
    bspcapability \
    camera.redhookbay \
    libshim_camera \
    libshim_camera_parameters \
    Aperture

PRODUCT_DEFAULT_PROPERTY_OVERRIDES += \
    media.stagefright.legacyencoder=true \
    media.stagefright.less-secure=true

# Charger
PRODUCT_PACKAGES += \
    charger \
    charger_res_images

# Health HAL 2.1 (msm8226 pattern; wraps libhealthd.clovertrail — impl glue
# lands with the Kapı F port).  Required by the R matrix.
PRODUCT_PACKAGES += \
    android.hardware.health@2.1-impl \
    android.hardware.health@2.1-service

# Dalvik: native bridge is disabled on the 18.1 port (x86-only).

# Display
# pvr_drv_video has no module on Android 14; installed via T00F-vendor-blobs.mk PRODUCT_COPY_FILES
PRODUCT_PACKAGES += \
    libgbf

PRODUCT_COPY_FILES += \
    device/asus/T00F/configs/powervr.ini:system/etc/powervr.ini

# Display HALs.  18.1: mapper needs 2.1 (matrix minimum), the composer and
# allocator run as binderized services wrapping the legacy gralloc0/hwc blobs.
# composer@2.1-impl module no longer exists on Android 14; legacy
# hwcomposer.clovertrail.so is installed via T00F-vendor-blobs.mk copy-files.
PRODUCT_PACKAGES += \
    android.hardware.graphics.allocator@2.0-impl \
    android.hardware.graphics.allocator@2.0-service \
    android.hardware.graphics.composer@2.1-service \
    android.hardware.graphics.mapper@2.0-impl-2.1 \
    android.hardware.memtrack@1.0-impl

# DRM
PRODUCT_PACKAGES += \
    android.hardware.drm@1.0-impl \
    android.hardware.drm@1.0-service \

# Flip Cover App (optional; omitted when building slim /system image)
ifneq ($(T00F_OMIT_OPTIONAL_APPS),true)
PRODUCT_PACKAGES += \
    FlipFlap
else
PRODUCT_PACKAGES += \
    t00f_omit_optional_apps
endif

# GNSS HAL
PRODUCT_PACKAGES += \
    android.hardware.gnss@1.0-impl
 
# GPS
PRODUCT_PACKAGES += \
    libshim_gps

PRODUCT_COPY_FILES += \
    device/asus/T00F/configs/gps.conf:system/etc/gps.conf \
    device/asus/T00F/configs/gps.xml:system/etc/gps.xml \
    device/asus/T00F/configs/gps.xml:system/etc/gpsconfig.xml \
    device/asus/T00F/configs/gps.xml:system/etc/gpsconfig_NoHULA.xml \
    device/asus/T00F/configs/gps.xml:system/etc/gpsconfig_HULA.xml \
    device/asus/T00F/configs/gps_logcat.xml:system/etc/gps_logcat.xml \
    device/asus/T00F/configs/gps_rs.xml:system/etc/gps_rs.xml \
    device/asus/T00F/configs/gps_spirent.xml:system/etc/gps_spirent.xml \
    device/asus/T00F/configs/gps_spirent_areaid.xml:system/etc/gps_spirent_areaid.xml \
    device/asus/T00F/configs/gps_spirent_hslp.xml:system/etc/gps_spirent_hslp.xml

PRODUCT_PROPERTY_OVERRIDES += \
    ro.spid.gps.pmm=enabled \
    ro.spid.gps.FrqPlan=FRQ_PLAN_26MHZ_2PPM \
    ro.spid.gps.RfType=GL_RF_2076_BRCM_EXT_LNA

# GLES2-enabled Chromium SystemWebView override for PowerVR SGX544MP2
PRODUCT_PACKAGES += \
    webview_t00f

# Key layout files
PRODUCT_COPY_FILES += \
    device/asus/T00F/keylayout/synaptics_dsx.idc:system/usr/idc/$(BOARD_TOUCHSCREEN_DRIVER).idc \
    device/asus/T00F/keylayout/synaptics_dsx.kcm:system/usr/keychars/$(BOARD_TOUCHSCREEN_DRIVER).kcm \
    device/asus/T00F/keylayout/synaptics_dsx.kl:system/usr/keylayout/$(BOARD_TOUCHSCREEN_DRIVER).kl \
    device/asus/T00F/keylayout/cloverview_audio_Intel_MID_Audio_Jack.kl:system/usr/keylayout/cloverview_audio_Intel_MID_Audio_Jack.kl \
    device/asus/T00F/keylayout/ASUS_TransKeyboard.kl:system/usr/keylayout/ASUS_TransKeyboard.kl \
    device/asus/T00F/keylayout/gpio-keys.kl:system/usr/keylayout/gpio-keys.kl \
    device/asus/T00F/keylayout/Vendor_0b05_Product_17fc.kl:system/usr/keylayout/Vendor_0b05_Product_17fc.kl \
    device/asus/T00F/keylayout/Vendor_0b05_Product_1803.kl:system/usr/keylayout/Vendor_0b05_Product_1803.kl

# Keymaster HAL.  18.1: the O-era legacy keymaster blob wraps through the
# AOSP 3.0 default (binderized) service, same as msm8226/i9300.
PRODUCT_PACKAGES += \
    android.hardware.keymaster@3.0-impl \
    android.hardware.keymaster@3.0-service

# Gatekeeper (software) — required by the R matrix.
PRODUCT_PACKAGES += \
    android.hardware.gatekeeper@1.0-service.software

# Keystore: omit legacy 0.3 KeystoreAdapter so android.hardware.keymaster@3.0-impl
# falls back to its built-in software-only Keymaster 3.0 implementation on Android 14.
# PRODUCT_PACKAGES += \
#     keystore.clovertrail

# Configstore 1.1 — framework queries it on R.
PRODUCT_PACKAGES += \
    android.hardware.configstore@1.1-service

# HIDL service manager and friends. A14 only installs these through
# PRODUCT_PACKAGES_SHIPPING_API_LEVEL_34, and this device leaves
# PRODUCT_SHIPPING_API_LEVEL unset, so they are silently skipped. Without them
# the framework manifest lacks android.hidl.{manager,allocator,token} (vintffm
# check fails against the frozen matrices) and no HIDL HAL could register.
PRODUCT_PACKAGES += \
    hwservicemanager \
    android.hidl.allocator@1.0-service \
    android.hidl.memory@1.0-impl \
    android.hidl.memory@1.0-impl.vendor

# Vendor binder service manager (required by composer / libmultidisplay)
PRODUCT_PACKAGES += \
    vndservicemanager

# libion
PRODUCT_PACKAGES += \
    libion

# Lights
PRODUCT_PACKAGES += \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service \
    lights.clovertrail

# Media
PRODUCT_PROPERTY_OVERRIDES += \
    drm.service.enabled=true \
    ro.com.widevine.cachesize=16777216

PRODUCT_COPY_FILES += \
    device/asus/T00F/media/media_codecs.xml:system/etc/media_codecs.xml \
    device/asus/T00F/media/media_codecs_c2.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_c2.xml \
    device/asus/T00F/media/media_profiles.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_profiles_V1_0.xml \
    device/asus/T00F/media/wrs_omxil_components.list:system/etc/wrs_omxil_components.list \
    frameworks/av/media/libstagefright/data/media_codecs_google_audio.xml:system/etc/media_codecs_google_audio.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_video_le.xml:system/etc/media_codecs_google_video_le.xml

# Media proprietary libs/binaries (msvdx_bin, topaz_bin, libva*, libstagefrighthw,
# libmixvbp_*, libva_videodecoder/videoencoder, libwrs_omxil_*, libOMXVideo*):
# no Soong/Make modules exist for these blobs on Android 14, and listing them in
# PRODUCT_PACKAGES is a fatal "non-existent modules" error in main.mk. The files
# are still installed via PRODUCT_COPY_FILES in T00F-vendor-blobs.mk. (vainfo had
# no blob in the repo at all and was dropped.)

# PowerHAL (binderized @1.0-service prevents passthrough ~Power() delete(mModule) crash in system_server)
PRODUCT_PACKAGES += \
    android.hardware.power@1.0-impl \
    android.hardware.power@1.0-service \
    power.redhookbay

# Radio
PRODUCT_PACKAGES += \
    libshim_mmgr \
    libshim_tcs

PRODUCT_PROPERTY_OVERRIDES += \
    ro.telephony.sim.count=1 \
    ro.ril.status.polling.enable=0 \
    rild.libpath=/system/lib/librapid-ril-core.so \
    ro.telephony.default_network=9 \
    ro.ril.telephony.mqanelements=5

# Ramdisk
# The Intel hybrid boot image exposes /sbin/recovery during a normal boot.
# fs_mgr consequently looks for /etc/recovery.fstab instead of
# /fstab.redhookbay, so provide the same table through /system/etc (/etc is a
# symlink to /system/etc on the normal rootfs).
PRODUCT_COPY_FILES += \
    device/asus/T00F/rootdir/etc/fstab.redhookbay:system/etc/recovery.fstab

PRODUCT_PACKAGES += \
    config_init.sh \
    fstab.redhookbay \
    fstab.redhookbay.ramdisk \
    init.avc.rc \
    charger_animation \
    init.bt.rc \
    init.bt.vendor.rc \
    init.class_main.sh \
    init.common.rc \
    init.config_init.rc \
    init.debug.rc \
    init.diag.rc \
    init.firmware.rc \
    init.gps.rc \
    init.logtool.rc \
    init.modem.rc \
    init.redhookbay.rc \
    init.platform.usb.rc \
    init.power.redhookbay.rc \
    init.recovery.redhookbay.rc \
    init.watchdog.rc \
    init.wifi.rc \
    init.wifi.vendor.rc \
    init.zram.rc \
    intel_prop \
    intel_prop.cfg \
    thermald \
    ueventd.redhookbay.rc \
    gps_daemon.sh \
    gps_lto.sh \
    init.compass.rc \
    init.wireless.rc

# Sensors
PRODUCT_PACKAGES += \
    android.hardware.sensors@1.0-impl \
    libshim_sensors \
    sensors.redhookbay

PRODUCT_COPY_FILES += \
    device/asus/T00F/rootdir/etc/ueventd.redhookbay.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc \
    device/asus/T00F/configs/sensors/_hals.conf:system/vendor/etc/sensors/_hals.conf \
    device/asus/T00F/configs/sensor_hal_config_default.xml:system/etc/sensor_hal_config_default.xml \
    device/asus/T00F/configs/sensor_hal_config_general_default.xml:system/etc/sensor_hal_config_general_default.xml \
    device/asus/T00F/configs/sensor_hal_config_general_scale-pr1.xml:system/etc/sensor_hal_config_general_scale-pr1.xml \
    device/asus/T00F/configs/sensor_hal_config_scale-pr1.xml:system/etc/sensor_hal_config_scale-pr1.xml 

# pvr: libpvr2d has no module on Android 14; installed via T00F-vendor-blobs.mk PRODUCT_COPY_FILES

# libdrm
PRODUCT_PACKAGES += \
    libdrm

# Permissions
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:system/etc/permissions/android.hardware.bluetooth_le.xml \
    frameworks/native/data/etc/android.hardware.camera.flash-autofocus.xml:system/etc/permissions/android.hardware.camera.flash-autofocus.xml \
    frameworks/native/data/etc/android.hardware.camera.front.xml:system/etc/permissions/android.hardware.camera.front.xml \
    frameworks/native/data/etc/android.hardware.ethernet.xml:system/etc/permissions/android.hardware.ethernet.xml \
    frameworks/native/data/etc/android.hardware.location.gps.xml:system/etc/permissions/android.hardware.location.gps.xml \
    frameworks/native/data/etc/android.hardware.sensor.accelerometer.xml:system/etc/permissions/android.hardware.sensor.accelerometer.xml \
    frameworks/native/data/etc/android.hardware.sensor.compass.xml:system/etc/permissions/android.hardware.sensor.compass.xml \
    frameworks/native/data/etc/android.hardware.sensor.gyroscope.xml:system/etc/permissions/android.hardware.sensor.gyroscope.xml \
    frameworks/native/data/etc/android.hardware.sensor.light.xml:system/etc/permissions/android.hardware.sensor.light.xml \
    frameworks/native/data/etc/android.hardware.sensor.proximity.xml:system/etc/permissions/android.hardware.sensor.proximity.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepcounter.xml:system/etc/permissions/android.hardware.sensor.stepcounter.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepdetector.xml:system/etc/permissions/android.hardware.sensor.stepdetector.xml \
    frameworks/native/data/etc/android.hardware.telephony.gsm.xml:system/etc/permissions/android.hardware.telephony.gsm.xml \
    frameworks/native/data/etc/android.hardware.touchscreen.multitouch.jazzhand.xml:system/etc/permissions/android.hardware.touchscreen.multitouch.jazzhand.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:system/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.usb.host.xml:system/etc/permissions/android.hardware.usb.host.xml \
    frameworks/native/data/etc/android.hardware.wifi.direct.xml:system/etc/permissions/android.hardware.wifi.direct.xml \
    frameworks/native/data/etc/android.hardware.wifi.xml:system/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.software.sip.voip.xml:system/etc/permissions/android.software.sip.voip.xml \
    frameworks/native/data/etc/handheld_core_hardware.xml:system/etc/permissions/handheld_core_hardware.xml

# Wifi (LineageOS-UL 21.0: legacy 1.0 wifi HAL for Linux 3.10 bcmdhd)
PRODUCT_PACKAGES += \
    libwpa_client \
    lib_driver_cmd_bcmdhd \
    android.hardware.wifi@1.0-service.legacy \
    hostapd \
    wificond \
    wpa_supplicant

PRODUCT_COPY_FILES += \
    device/asus/T00F/configs/wpa_supplicant.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant.conf \
    device/asus/T00F/configs/wpa_supplicant.conf:system/etc/wifi/wpa_supplicant.conf \
    device/asus/T00F/configs/wpa_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant_overlay.conf

$(call inherit-product, vendor/asus/T00F/T00F-vendor.mk)

# Intel_updater
PRODUCT_PACKAGES += \
    liboempartitioning_static \
    libcgpt_static \
    libintel_updater

# Screen-matched resource filtering for 720x1280 (xhdpi): strip xxhdpi/xxxhdpi/ldpi/mdpi drawables
PRODUCT_AAPT_CONFIG := normal hdpi xhdpi
PRODUCT_AAPT_PREF_CONFIG := xhdpi
PRODUCT_AAPT_PREBUILT_DPI := xhdpi hdpi
PRODUCT_MINIMIZE_JAVA_DEBUG_INFO := true
PRODUCT_ART_TARGET_INCLUDE_DEBUG_SYMBOLS := false

PRODUCT_PROPERTY_OVERRIDES += \
    ro.sf.lcd_density=280

PRODUCT_DEFAULT_PROPERTY_OVERRIDES += \
    ro.opengles.version = 131072

# Ramdisk config of governors
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += \
    ro.sys.perf.device.powersave=800000 \
    ro.sys.perf.device.full=1600000 \
    ro.sys.perf.device.touchboost=1600000

# RenderScript HAL
PRODUCT_PACKAGES += \
    android.hardware.renderscript@1.0-impl

# USB HAL
PRODUCT_PACKAGES += \
    android.hardware.usb@1.0-service

# Vibrator HIDL interfaces
PRODUCT_PACKAGES += \
    android.hardware.vibrator@1.0-impl
    
# Alsa
PRODUCT_PACKAGES += \
    tinyplay \
    tinycap \
    tinymix

PRODUCT_COPY_FILES += \
    device/asus/T00F/audio/silence.wav:system/etc/silence.wav

# OMX HAL service.  18.1: persist.media.treble_omx no longer exists (removed
# in Q) — the WRS OMX core must register through android.hardware.media.omx.
PRODUCT_PACKAGES += \
    android.hardware.media.omx@1.0-service

PRODUCT_PROPERTY_OVERRIDES += \
    persist.media.treble_omx=false

# Add WiFi Firmware
$(call inherit-product-if-exists, hardware/broadcom/wlan/bcmdhd/firmware/bcm4339/device-bcm.mk)

# hardware optimizations
#PRODUCT_PROPERTY_OVERRIDES += \
#    dalvik.vm.isa.x86.features=sse4_2,aes_in,popcnt,movbe

# Media & Power fixes
PRODUCT_PROPERTY_OVERRIDES += \
    debug.stagefright.ccodec=4 \
    ro.rebootchargermode=false

PRODUCT_PACKAGES += \
    libconscrypt_gmscore_jni

# Houdini ARM translation
$(call inherit-product-if-exists, vendor/intel/houdini/houdini.mk)

# Bluetooth HAL service (HIDL 1.1 with FM/GPS HCI mux avoids Android 14 500ms getService timeout)
PRODUCT_PACKAGES += \
    android.hardware.bluetooth@1.1-service

ifneq ($(wildcard device/asus/T00F/sgx544-gpu-codec/Android.bp),)
PRODUCT_PACKAGES += \
    sgx544_probe \
    sgx544_hybrid_codec
endif

# Custom release certificates (used locally when signing keys are present)
ifneq ($(wildcard device/asus/T00F/security/releasekey.pk8),)
PRODUCT_DEFAULT_DEV_CERTIFICATE := device/asus/T00F/security/releasekey
PRODUCT_OTA_PUBLIC_KEYS := device/asus/T00F/security/releasekey.x509.pem
endif

