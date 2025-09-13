#!/usr/bin/env python3
import os
import mimetypes

# Directories
frontend_dir = os.path.join(os.path.dirname(__file__), "bus-pirate-ui", "build")
output_header = os.path.join(os.path.dirname(__file__), "src", "frontend.h")

# FNV-1a 32-bit hash
def fnv1a_hash(s: str) -> int:
    h = 0x811c9dc5
    for c in s.encode("utf-8"):
        h ^= c
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h

# Ensure some common MIME types
mimetypes.init()
mimetypes.add_type("text/html", ".html")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".map")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/jpeg", ".jpg")
mimetypes.add_type("image/jpeg", ".jpeg")
mimetypes.add_type("image/x-icon", ".ico")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("font/otf", ".otf")
mimetypes.add_type("image/gif", ".gif")
mimetypes.add_type("application/vnd.ms-fontobject", ".eot")
mimetypes.add_type("application/wasm", ".wasm")

files_table = []
blob_data = bytearray()

# Collect files
for root, dirs, files in os.walk(frontend_dir):
    for file in files:
        full_path = os.path.join(root, file)
        rel_path = os.path.relpath(full_path, frontend_dir).replace("\\", "/")
        is_gz = rel_path.endswith(".gz")
        url_path = rel_path[:-3] if is_gz else rel_path

        with open(full_path, "rb") as f:
            data = f.read()

        start = len(blob_data)
        end = start + len(data)
        blob_data.extend(data)

        ext = os.path.splitext(url_path)[1].lower()
        ctype = mimetypes.types_map.get(ext, "application/octet-stream")

        files_table.append({
            "path": url_path,
            "start": start,
            "end": end,
            "ctype": ctype,
            "gz": is_gz,
            "hash": fnv1a_hash(url_path)
        })

n_files = len(files_table)

# Decide search method
if n_files <= 50:
    search_method = "linear"
elif n_files <= 500:
    search_method = "binary"
    files_table.sort(key=lambda x: x["path"])
else:
    search_method = "hash"

# Generate header
with open(output_header, "w", encoding="utf-8") as f:
    f.write("#pragma once\n")
    f.write("#include <pgmspace.h>\n#include <string.h>\n#include <esp_heap_caps.h>\n#include <esp32/spiram.h>\n\n")
    f.write("// Auto-generated frontend header\n\n")

    # Blob
    f.write("const uint8_t frontend_blob[] PROGMEM = {\n")
    for i, byte in enumerate(blob_data):
        if i % 16 == 0:
            f.write("    ")
        f.write(f"{byte},")
        if i % 16 == 15:
            f.write("\n")
    f.write("\n};\n\n")

    # FileEntry struct
    f.write("struct FileEntry {\n")
    f.write("    const char* path;\n")
    f.write("    size_t start;\n")
    f.write("    size_t end;\n")
    f.write("    const char* contentType;\n")
    f.write("    bool gzipped;\n")
    if search_method == "hash":
        f.write("    uint32_t hash;\n")
    f.write("};\n\n")

    # File table
    f.write("const FileEntry file_table[] PROGMEM = {\n")
    for entry in files_table:
        if search_method == "hash":
            f.write(f'    {{"{entry["path"]}", {entry["start"]}, {entry["end"]}, "{entry["ctype"]}", {"true" if entry["gz"] else "false"}, 0x{entry["hash"]:08X}}},\n')
        else:
            f.write(f'    {{"{entry["path"]}", {entry["start"]}, {entry["end"]}, "{entry["ctype"]}", {"true" if entry["gz"] else "false"}}},\n')
    f.write("};\n")
    f.write(f"const size_t file_table_len = {n_files};\n\n")

    # PSRAM allocation
    f.write("""\
inline uint8_t* frontend_blob_psram = nullptr;
inline FileEntry* file_table_psram = nullptr;

inline void frontendInit() {
    if (psramFound()) {
        frontend_blob_psram = (uint8_t*)heap_caps_malloc(sizeof(frontend_blob), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        file_table_psram = (FileEntry*)heap_caps_malloc(sizeof(file_table), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (frontend_blob_psram && file_table_psram) {
            memcpy_P(frontend_blob_psram, frontend_blob, sizeof(frontend_blob));
            for (size_t i = 0; i < file_table_len; i++)
                memcpy_P(&file_table_psram[i], &file_table[i], sizeof(FileEntry));
        } else {
            frontend_blob_psram = nullptr;
            file_table_psram = nullptr;
        }
    }
}
""")

    # findFile helper
    if search_method == "linear":
        f.write("""\
inline const FileEntry* findFile(const char* path) {
    const FileEntry* table = file_table_psram ? file_table_psram : file_table;
    for (size_t i = 0; i < file_table_len; i++) {
        FileEntry entry = table[i];
        if (!file_table_psram) memcpy_P(&entry, &table[i], sizeof(FileEntry));
        if (strcmp(entry.path, path) == 0) return &table[i];
    }
    return nullptr;
}
""")
    elif search_method == "binary":
        f.write("""\
inline const FileEntry* findFile(const char* path) {
    const FileEntry* table = file_table_psram ? file_table_psram : file_table;
    size_t left = 0, right = file_table_len;
    while (left < right) {
        size_t mid = left + (right - left)/2;
        FileEntry entry = table[mid];
        if (!file_table_psram) memcpy_P(&entry, &table[mid], sizeof(FileEntry));
        int cmp = strcmp(path, entry.path);
        if (cmp == 0) return &table[mid];
        if (cmp < 0) right = mid;
        else left = mid + 1;
    }
    return nullptr;
}
""")
    else:
        f.write("""\
inline const FileEntry* findFile(const char* path) {
    const FileEntry* table = file_table_psram ? file_table_psram : file_table;
    uint32_t hash = 0x811c9dc5;
    const char* p = path;
    while (*p) { hash ^= *p++; hash *= 0x01000193; }
    for (size_t i = 0; i < file_table_len; i++) {
        FileEntry entry = table[i];
        if (!file_table_psram) memcpy_P(&entry, &table[i], sizeof(FileEntry));
        if (entry.hash == hash && strcmp(entry.path, path) == 0) return &table[i];
    }
    return nullptr;
}
""")

    # serveStatic helper
    f.write("""\
inline void serveStatic(AsyncWebServerRequest* request) {
    String uri = request->url();
    if (uri == "/") uri = "index.html";
    else if (uri.startsWith("/")) uri = uri.substring(1);

    const FileEntry* entry = findFile(uri.c_str());
    if (!entry) {
        request->send(404, "text/plain", "File not found");
        return;
    }

    size_t fileSize = entry->end - entry->start;
    const uint8_t* blob = frontend_blob_psram ? frontend_blob_psram : frontend_blob;

    AsyncWebServerResponse* response = request->beginResponse(
        entry->contentType,
        fileSize,
        [entry, blob](uint8_t* buffer, size_t maxLen, size_t index) -> size_t {
            size_t remaining = (entry->end - entry->start) - index;
            size_t chunkSize = remaining < maxLen ? remaining : maxLen;

            if (frontend_blob_psram) {
                memcpy(buffer, blob + entry->start + index, chunkSize);
            } else {
                for (size_t i = 0; i < chunkSize; i++)
                    buffer[i] = pgm_read_byte(blob + entry->start + index + i);
            }
            return chunkSize;
        }
    );

    if (entry->gzipped) response->addHeader("Content-Encoding", "gzip");
    response->addHeader("Cache-Control", "public, max-age=3600");
    request->send(response);
}
""")

print(f"[INFO] Generated {output_header} ({n_files} files, using {search_method} search)")
