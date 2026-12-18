#include <emscripten/wasmfs.h>
#include <sys/stat.h>
#include <unistd.h>

#define FETCH_CHUNK_BYTES 262144u

int mount_saves(void) {
    return wasmfs_create_directory("/saves", 0777, wasmfs_create_opfs_backend());
}

int mount_image(const char *url) {
    return wasmfs_create_directory("/ikvm", 0777, wasmfs_create_fetch_backend(url, FETCH_CHUNK_BYTES));
}

static backend_t image_backend(void) {
    return wasmfs_get_backend_by_path("/ikvm");
}

int image_directory(const char *name) {
    return wasmfs_create_directory(name, 0777, image_backend());
}

int image_file(const char *name) {
    int file = wasmfs_create_file(name, 0444, image_backend());
    return file < 0 ? file : close(file);
}

int mount_game(const char *url) {
    backend_t backend = wasmfs_create_fetch_backend(url, FETCH_CHUNK_BYTES);
    int result = wasmfs_create_directory("/game", 0777, backend);
    if (result < 0) return result;
    int file = wasmfs_create_file("/game/Mindustry.jar", 0444, backend);
    return file < 0 ? file : close(file);
}
