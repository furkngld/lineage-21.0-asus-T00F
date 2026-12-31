/*
 * Copyright (C) 2026 The LineageOS Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#include <string.h>
#include <utils/String8.h>

namespace android {

/*
 * Android 14 removed String8 path helper methods from libutils.
 * Export the legacy ABI used by camera.vendor.redhookbay.so.
 */
String8 getPathLeafLegacy(const String8* self)
        __asm__("_ZNK7android7String811getPathLeafEv");

String8 getPathLeafLegacy(const String8* self) {
    if (self == nullptr) {
        return String8();
    }
    const char* buf = self->c_str();
    const char* cp = strrchr(buf, '/');
    if (cp == nullptr) {
        return String8(*self);
    }
    return String8(cp + 1);
}

String8& appendPathLegacy(String8* self, const char* name)
        __asm__("_ZN7android7String810appendPathEPKc");

String8& appendPathLegacy(String8* self, const char* name) {
    if (self == nullptr || name == nullptr || *name == '\0') {
        return *self;
    }
    if (name[0] != '/') {
        if (self->empty()) {
            self->setTo(name);
            return *self;
        }
        if (self->c_str()[self->size() - 1] != '/') {
            self->append("/");
        }
        self->append(name);
    } else {
        self->setTo(name);
    }
    return *self;
}

} // namespace android
