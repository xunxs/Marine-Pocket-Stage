// Disposable VM only. The caller must first verify the owned executable and
// Init_Audio -> MessageBox -> NSRunAlertPanel -> runModalForWindow: stack.
// PID /absolute/path/to/REAPER --decline. No prompting or activation.
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>

static pid_t host;
static AXUIElementRef ax(id obj) { return (__bridge AXUIElementRef)obj; }

static bool owned(id obj) {
    pid_t pid = 0;
    return obj && CFGetTypeID((__bridge CFTypeRef)obj) == AXUIElementGetTypeID()
        && AXUIElementGetPid(ax(obj), &pid) == kAXErrorSuccess && pid == host;
}

static id attr(id obj, CFStringRef key) {
    if (!owned(obj)) return nil;
    CFTypeRef value = nullptr;
    AXError result = AXUIElementCopyAttributeValue(ax(obj), key, &value);
    if (result != kAXErrorSuccess) {
        printf("AX error=%d\n", (int)result);
        return nil;
    }
    return CFBridgingRelease(value);
}

static bool same(id a, id b) {
    return owned(a) && owned(b) && CFEqual(ax(a), ax(b));
}

static bool validHost(NSRunningApplication *app, NSString *path) {
    NSRunningApplication *live = [NSRunningApplication runningApplicationWithProcessIdentifier:host];
    return app && [app isEqual:live] && !app.terminated && live.processIdentifier == host
        && [live.executableURL.path.stringByResolvingSymlinksInPath isEqualToString:path];
}

static bool negativeTitle(id title) {
    return [title isEqual:@"No"] || [title isEqual:@"Cancel"];
}

// Traverse only the modal panel's presentation groups. Never read editable
// fields, window titles, other windows' contents, or another process's UI.
struct Choices {
    NSMutableString *text = [NSMutableString string];
    id negative = nil;
    int yes = 0, no = 0, budget = 64;

    bool collect(id panel, id group, int depth) {
        if (depth > 5) return false;
        NSArray *children = attr(group, kAXChildrenAttribute);
        if (![children isKindOfClass:NSArray.class]) return false;
        bool known = true;
        for (id item in children) {
            if (--budget < 0 || !same(attr(item, kAXWindowAttribute), panel)) return false;
            id role = attr(item, kAXRoleAttribute);
            if ([role isEqual:@"AXGroup"]) {
                if (!collect(panel, item, depth + 1)) return false;
            } else if ([role isEqual:@"AXStaticText"]) {
                NSString *s = attr(item, kAXValueAttribute);
                if (![s isKindOfClass:NSString.class] || s.length > 2048) return false;
                [text appendFormat:@" %@", s.lowercaseString];
            } else if ([role isEqual:@"AXButton"]) {
                id title = attr(item, kAXTitleAttribute);
                bool decline = negativeTitle(title);
                bool positive = [title isEqual:@"Yes"] || [title isEqual:@"OK"]
                    || [title isEqual:@"Open Preferences"] || [title isEqual:@"Open Settings"];
                bool enabled = [attr(item, kAXEnabledAttribute) isEqual:@YES];
                if (!enabled || !(positive || decline)) known = false;
                if (decline) { ++no; negative = item; }
                if (positive) ++yes;
            } else if (![role isEqual:@"AXImage"]) known = false;
        }
        return known;
    }
};

static id inspect(id app) {
    NSArray *windows = attr(app, kAXWindowsAttribute);
    if (![windows isKindOfClass:NSArray.class]) return nil;
    id panel = nil;
    for (id window in windows) {
        id modal = attr(window, kAXModalAttribute);
        if ([modal isEqual:@NO]) continue;
        if (![modal isEqual:@YES] || panel) { puts("unique_modal=0"); return nil; }
        panel = window;
    }
    if (!panel || ![attr(panel, kAXRoleAttribute) isEqual:@"AXWindow"]) {
        puts("unique_modal=0");
        return nil;
    }
    bool front = [attr(app, kAXFrontmostAttribute) isEqual:@YES];
    bool shown = [attr(app, kAXHiddenAttribute) isEqual:@NO]
        && [attr(panel, kAXMinimizedAttribute) isEqual:@NO];
    bool focused = same(panel, attr(app, kAXFocusedWindowAttribute));
    bool visible = front && shown && focused;
    Choices c;
    bool complete = c.collect(panel, panel, 0);
    NSString *s = [c.text stringByReplacingOccurrencesOfString:@"\\s+" withString:@" "
        options:NSRegularExpressionSearch range:NSMakeRange(0, c.text.length)];
    NSString *question = @"\\b(would you like|do you want) to (view|open|select|configure|set up|choose) "
        @"((the|your|an) )?(audio device( driver| settings| preferences| configuration)?|"
        @"audio (settings|preferences))( now)?( \\(recommended\\))?\\?";
    bool setup = [s rangeOfString:question options:NSRegularExpressionSearch].location != NSNotFound;
    for (NSString *term in @[@"permission", @"privacy", @"access", @"allow", @"password",
         @"login", @"log in", @"sign in", @"authoriz", @"security", @"microphone", @"recording"])
        if ([s containsString:term]) setup = false;
    return visible && complete && [s containsString:@"audio device"] && setup && c.yes == 1 && c.no == 1 ? c.negative : nil;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 4 || strcmp(argv[3], "--decline")) return 2;
        if (strspn(argv[1], "0123456789") != strlen(argv[1])) return 2;
        long n = strtol(argv[1], nullptr, 10);
        if (n <= 1 || n > INT_MAX) return 2;
        host = (pid_t)n;
        NSString *path = [NSString stringWithUTF8String:argv[2]];
        if (![path hasPrefix:@"/"]) return 2;
        path = path.stringByResolvingSymlinksInPath;
        if (![path hasSuffix:@"/REAPER.app/Contents/MacOS/REAPER"]) return 2;
        NSRunningApplication *proc = [NSRunningApplication runningApplicationWithProcessIdentifier:host];
        if (!validHost(proc, path)) { puts("host mismatch"); return 3; }
        if (!AXIsProcessTrusted()) { puts("trusted=0"); return 4; }
        id app = CFBridgingRelease(AXUIElementCreateApplication(host));
        if (!owned(app) || AXUIElementSetMessagingTimeout(ax(app), 1.0f) != kAXErrorSuccess) { puts("AX host unavailable"); return 5; }
        id button = inspect(app);
        if (!button || !validHost(proc, path)) return 6;
        id panel = attr(button, kAXWindowAttribute);
        id checked = inspect(app);
        if (!same(button, checked) || !same(panel, attr(checked, kAXWindowAttribute))
            || !same(panel, attr(app, kAXFocusedWindowAttribute))
            || ![attr(app, kAXFrontmostAttribute) isEqual:@YES]
            || ![attr(checked, kAXEnabledAttribute) isEqual:@YES]
            || !negativeTitle(attr(checked, kAXTitleAttribute))
            || !validHost(proc, path) || !owned(checked)) return 6;
        AXError result = AXUIElementPerformAction(ax(checked), kAXPressAction);
        if (result == kAXErrorSuccess) puts("Declined opening the audio device settings");
        return result == kAXErrorSuccess ? 0 : 7;
    }
}
