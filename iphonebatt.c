// Prints "<level> <charging 0|1>" for a trusted iPhone on USB or Wi-Fi. Read-only; exit 1 if none answers in 8 s.
// Build: clang -O2 -framework CoreFoundation iphonebatt.c -o iphonebatt
// ponytail: private MobileDevice.framework (what Finder uses); if a macOS update breaks it, the Shortcut still works.
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>

typedef const void *Dev;
typedef struct { Dev dev; unsigned msg; } Info;
static int (*Connect)(Dev), (*Validate)(Dev), (*Start)(Dev), (*Stop)(Dev), (*Disconnect)(Dev);
static CFTypeRef (*Copy)(Dev, CFStringRef, CFStringRef);

static void found(Info *i, void *ctx) {
    if (i->msg != 1) return;  // 1 = connected
    int e;
    if ((e = Connect(i->dev))) { fprintf(stderr, "connect 0x%x\n", e); return; }
    CFTypeRef cls = Copy(i->dev, NULL, CFSTR("DeviceClass"));
    int phone = cls && CFGetTypeID(cls) == CFStringGetTypeID() && CFEqual(cls, CFSTR("iPhone"));
    if (phone && !(e = Validate(i->dev)) && !(e = Start(i->dev))) {
        CFStringRef dom = CFSTR("com.apple.mobile.battery");
        CFTypeRef lv = Copy(i->dev, dom, CFSTR("BatteryCurrentCapacity"));
        CFTypeRef ch = Copy(i->dev, dom, CFSTR("ExternalConnected"));
        if (!ch) ch = Copy(i->dev, dom, CFSTR("BatteryIsCharging"));
        int n;
        if (lv && CFGetTypeID(lv) == CFNumberGetTypeID() && CFNumberGetValue(lv, kCFNumberIntType, &n)) {
            printf("%d %d\n", n, ch && CFEqual(ch, kCFBooleanTrue));
            fflush(stdout);
            Stop(i->dev); Disconnect(i->dev);
            exit(0);
        }
        Stop(i->dev);
    }
    fprintf(stderr, "phone=%d err=0x%x\n", phone, e);
    Disconnect(i->dev);
}

int main(void) {
    void *h = dlopen("/System/Library/PrivateFrameworks/MobileDevice.framework/MobileDevice", RTLD_NOW);
    if (!h) h = dlopen("/Library/Apple/System/Library/PrivateFrameworks/MobileDevice.framework/MobileDevice", RTLD_NOW);
    if (!h) { fprintf(stderr, "%s\n", dlerror()); return 2; }
    int (*Sub)(void (*)(Info *, void *), unsigned, unsigned, void *, void **) = dlsym(h, "AMDeviceNotificationSubscribe");
    Connect = dlsym(h, "AMDeviceConnect"); Validate = dlsym(h, "AMDeviceValidatePairing");
    Start = dlsym(h, "AMDeviceStartSession"); Stop = dlsym(h, "AMDeviceStopSession");
    Disconnect = dlsym(h, "AMDeviceDisconnect"); Copy = dlsym(h, "AMDeviceCopyValue");
    if (!Sub || !Connect || !Validate || !Start || !Stop || !Disconnect || !Copy) { fprintf(stderr, "missing symbols\n"); return 2; }
    void *n;
    Sub(found, 0, 0, NULL, &n);
    CFRunLoopRunInMode(kCFRunLoopDefaultMode, 8, false);
    fprintf(stderr, "no iPhone reachable\n");
    return 1;
}
