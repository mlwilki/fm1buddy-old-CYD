Import("env")
import os
import re

KEEP_IN_IRAM = {
    "libc_a-memcpy", "libc_a-memset", "libc_a-memmove", "libc_a-memcmp",
    "libc_a-memchr", "libc_a-memrchr", "libc_a-memccpy", "libc_a-bzero",
    "libc_a-strlen", "libc_a-strnlen", "libc_a-strcmp", "libc_a-strncmp",
    "libc_a-strcpy", "libc_a-strncpy", "libc_a-strlcpy", "libc_a-strlcat",
    "libc_a-strcat", "libc_a-strncat", "libc_a-strchr", "libc_a-strrchr",
    "libc_a-longjmp", "libc_a-setjmp", "libc_a-raise",
}

platform = env.PioPlatform()
sdk_dir = None
for pkg, rel in (
    ("framework-arduinoespressif32-libs", "esp32"),
    ("framework-arduinoespressif32-esp32-libs", ""),
):
    try:
        cand = os.path.join(platform.get_package_dir(pkg), rel)
        if os.path.isfile(os.path.join(cand, "ld", "sections.ld")):
            sdk_dir = cand
            break
    except KeyError:
        pass

if not sdk_dir:
    raise FileNotFoundError("Could not locate ESP32 SDK directory in Arduino framework packages")

# Ensure fatfs headers remain on CPPPATH even if ComponentManager trimmed them.
fatfs_dirs = [
    os.path.join(sdk_dir, "include", "fatfs", sub)
    for sub in ("diskio", "src", "vfs")
    if os.path.isdir(os.path.join(sdk_dir, "include", "fatfs", sub))
]
if fatfs_dirs:
    env.AppendUnique(CPPPATH=fatfs_dirs)

# In post: phase, LINKFLAGS already contains "sections.ld"; rewrite it to drop rev-1 PSRAM libc.a IRAM entries.
def has_sections_ld(seq):
    for item in seq:
        if isinstance(item, (list, tuple)) and has_sections_ld(item):
            return True
        if item == "sections.ld":
            return True
    return False


if has_sections_ld(env.get("LINKFLAGS", [])):
    src_ld = os.path.join(sdk_dir, "ld", "sections.ld")
    build_dir = env.subst("$BUILD_DIR")
    os.makedirs(build_dir, exist_ok=True)
    dst_ld = os.path.join(build_dir, "sections_nopsram.ld")

    with open(src_ld, "r", encoding="utf-8") as f:
        text = f.read()

    def keep_or_strip_line(m):
        return m.group(0) if m.group(1) in KEEP_IN_IRAM else ""

    def keep_or_strip_excl(m):
        return m.group(0) if m.group(1) in KEEP_IN_IRAM else ""

    text = re.sub(
        r"^[ \t]*\*libc\.a:([A-Za-z0-9_-]+)\.\*\([^\n]+\)\r?\n",
        keep_or_strip_line,
        text,
        flags=re.M,
    )
    text = re.sub(
        r"\*libc\.a:([A-Za-z0-9_-]+)\.\*\s*",
        keep_or_strip_excl,
        text,
    )

    with open(dst_ld, "w", encoding="utf-8") as f:
        f.write(text)

    def patch_flags(seq):
        out = []
        for item in seq:
            if isinstance(item, (list, tuple)):
                out.append(patch_flags(item))
            elif item == "sections.ld":
                out.append(dst_ld)
            else:
                out.append(item)
        return out

    env.Replace(LINKFLAGS=patch_flags(list(env["LINKFLAGS"])))
