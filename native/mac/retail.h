#pragma once
#import <CommonCrypto/CommonDigest.h>
#include <fcntl.h>
#include <sys/stat.h>

// Only the checked retail builds are supported. Archive names and extents
// come from the signed bundle, never from paths inside an installer image.
static NSDictionary *retailCatalog(void) {
    static NSDictionary *catalog;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSString *file = [NSBundle.mainBundle pathForResource:@"retail" ofType:@"json"];
        NSData *bytes = file ? [NSData dataWithContentsOfFile:file] : nil;
        if (bytes) catalog = [NSJSONSerialization JSONObjectWithData:bytes options:0 error:NULL];
    });
    return catalog;
}

static BOOL matchesArchive(NSData *data, NSDictionary *record) {
    if (!data || !record || data.length != [record[@"size"] unsignedIntegerValue] || data.length > UINT32_MAX) return NO;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data.bytes, (CC_LONG)data.length, digest);
    NSMutableString *hex = [NSMutableString string];
    for (unsigned i = 0; i < sizeof digest; ++i) [hex appendFormat:@"%02x", digest[i]];
    return [hex isEqual:record[@"sha256"]];
}

static NSData *retailBytes(NSString *file, NSDictionary *record, BOOL image) {
    if (!file.isAbsolutePath || !record) return nil;
    int fd = open(file.fileSystemRepresentation, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return nil;
    const off_t offset = image ? [record[@"offset"] longLongValue] : 0;
    const NSUInteger length = [record[@"size"] unsignedIntegerValue];
    struct stat info;
    NSMutableData *bytes = nil;
    if (!fstat(fd, &info) && S_ISREG(info.st_mode) && offset >= 0 && offset <= info.st_size &&
        (image ? length <= (NSUInteger)(info.st_size-offset) : length == (NSUInteger)info.st_size)) {
        bytes = [NSMutableData dataWithLength:length];
        for (NSUInteger pos=0; pos<length;) {
            ssize_t n = pread(fd, (uint8_t *)bytes.mutableBytes+pos, length-pos, offset+pos);
            if (n <= 0) { bytes = nil; break; }
            pos += n;
        }
    }
    close(fd);
    return matchesArchive(bytes,record) ? bytes : nil;
}

static NSString *archiveEdition(NSString *folder) {
    if (!folder.isAbsolutePath) return nil;
    NSDictionary *catalog = retailCatalog();
    for (NSString *edition in catalog) {
        NSDictionary *records = catalog[edition];
        if (!retailBytes([folder stringByAppendingPathComponent:@"COMMON.FS"],records[@"COMMON.FS"],NO)) continue;
        for (NSString *name in records) @autoreleasepool {
            if (![name isEqual:@"COMMON.FS"] && !retailBytes([folder stringByAppendingPathComponent:name],records[name],NO)) return nil;
        }
        return edition;
    }
    return nil;
}

static NSString *supportRoot(void) {
    if (probing) {
        NSString *path = NSProcessInfo.processInfo.environment[@"SC_TEST_SLOT_ROOT"];
        if (path.isAbsolutePath && [NSFileManager.defaultManager fileExistsAtPath:[path stringByAppendingPathComponent:@".disposable"]]) return path;
        return nil;
    }
    NSURL *url = [NSFileManager.defaultManager URLForDirectory:NSApplicationSupportDirectory inDomain:NSUserDomainMask
                                          appropriateForURL:nil create:YES error:NULL];
    return [url.path stringByAppendingPathComponent:@"Spellcross Mac"];
}

static NSString *bundled(NSString *edition) {
    return [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:edition];
}

static NSString *installed(NSString *edition) {
    return [[supportRoot() stringByAppendingPathComponent:@"Retail"] stringByAppendingPathComponent:edition];
}

// Validate every byte before publishing an imported set. If a folder already
// exists, never delete it or merge files from different installations.
static NSString *importRetail(NSString *path) {
    NSFileManager *fm = NSFileManager.defaultManager;
    BOOL directory = NO;
    if (!path.isAbsolutePath || !supportRoot() || ![fm fileExistsAtPath:path isDirectory:&directory]) return nil;
    NSData *(^member)(NSString *, NSDictionary *) = ^NSData *(NSString *name, NSDictionary *record) {
        return retailBytes(directory ? [path stringByAppendingPathComponent:name] : path,record,!directory);
    };
    NSDictionary *catalog = retailCatalog();
    for (NSString *edition in catalog) {
        NSDictionary *records = catalog[edition];
        if (!member(@"COMMON.FS",records[@"COMMON.FS"])) continue;
        NSString *dest = installed(edition);
        NSString *stage = [dest.stringByDeletingLastPathComponent stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        if (![fm createDirectoryAtPath:stage withIntermediateDirectories:YES attributes:@{NSFilePosixPermissions:@0700} error:NULL]) return nil;
        BOOL valid = YES;
        for (NSString *name in records) @autoreleasepool {
            NSData *bytes = member(name,records[name]);
            if (!bytes || ![bytes writeToFile:[stage stringByAppendingPathComponent:name] atomically:NO]) {
                valid = NO;
                break;
            }
        }
        if (valid && [archiveEdition(stage) isEqual:edition] && [fm moveItemAtPath:stage toPath:dest error:NULL]) return dest;
        [fm removeItemAtPath:stage error:NULL];
        if (valid && [archiveEdition(dest) isEqual:edition]) return dest;
        return nil;
    }
    return nil;
}

static NSDictionary *activeRetail;
static NSDictionary *retailSet(NSString *folder) {
    NSString *edition = archiveEdition(folder);
    if (!edition) return nil;
    NSMutableDictionary *set = [@{@"folder":folder, @"edition":edition} mutableCopy];
    // The verified English installer has no MUSIC.FS. Reuse GM only when
    // the player has also supplied the matching Czech soundtrack.
    for (NSString *source in @[folder, bundled(@"cz"), installed(@"cz") ?: @""]) {
        if (!source.length) continue;
        NSString *music = [source stringByAppendingPathComponent:@"MUSIC.FS"];
        if (retailBytes(music,retailCatalog()[@"cz"][@"MUSIC.FS"],NO)) {
            set[@"music"] = music;
            break;
        }
    }
    return set.copy;
}
