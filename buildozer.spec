[app]
title = NovelReader
package.name = novelreader
package.domain = com.jtfyueduqi

source.dir = .
source.include_exts = py,png,jpg,jpeg,bmp,gif,webp,atlas,ttf,otf,ttc,json,txt
source.include_patterns = fonts/*

version = 1.0.0
requirements = python3,kivy==2.3.0,pyjnius,android,pillow

orientation = portrait
fullscreen = 0
android.presplash_color = #F5ECD8

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.ndk = 25b
android.ndk_api = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True
android.enable_androidx = True

p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 1
