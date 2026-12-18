#include "wink-sdl.h"
#include <emscripten.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define GLFW_CONTEXT_VERSION_MAJOR 0x00022002
#define GLFW_CONTEXT_VERSION_MINOR 0x00022003

typedef struct GLFWwindow GLFWwindow;
extern int glfwInit(void);
extern void glfwWindowHint(int hint, int value);
extern GLFWwindow *glfwCreateWindow(int width, int height, const char *title, GLFWwindow *monitor, GLFWwindow *share);
extern void glfwDestroyWindow(GLFWwindow *window);
extern void glfwMakeContextCurrent(GLFWwindow *window);
extern void glfwSwapInterval(int interval);
extern void glfwSwapBuffers(GLFWwindow *window);
extern void glfwPollEvents(void);
extern void glfwSetWindowSize(GLFWwindow *window, int width, int height);
extern void glfwGetFramebufferSize(GLFWwindow *window, int *width, int *height);
extern int glfwExtensionSupported(const char *name);
extern void *emscripten_glfw3_get_proc_address(const char *name);

static GLFWwindow *renderer;
static SDL_Window *surface;
static int major = 3;
static int minor = 3;
static int first_frame;
static atomic_uint pending_size;

EMSCRIPTEN_KEEPALIVE void mindustry_resize(int width, int height) {
    if (width > 0 && width <= 65535 && height > 0 && height <= 65535) {
        atomic_store(&pending_size, ((uint32_t)width << 16) | (uint32_t)height);
    }
}

SDL_Window *mindustry_create_window(const char *title, int x, int y, int width, int height, Uint32 flags) {
    return SDL_CreateWindow(title, x, y, width, height, flags & ~SDL_WINDOW_OPENGL);
}

void mindustry_destroy_window(SDL_Window *window) {
    if (window == surface && renderer) {
        glfwDestroyWindow(renderer);
        renderer = NULL;
        surface = NULL;
    }
    SDL_DestroyWindow(window);
}

int mindustry_gl_set_attribute(SDL_GLattr attribute, int value) {
    if (attribute == SDL_GL_CONTEXT_MAJOR_VERSION) major = value;
    if (attribute == SDL_GL_CONTEXT_MINOR_VERSION) minor = value;
    return 0;
}

SDL_GLContext mindustry_gl_create_context(SDL_Window *window) {
    int width, height;
    SDL_GetWindowSize(window, &width, &height);
    if (!glfwInit()) {
        SDL_SetError("Wink could not initialize WebGPU");
        return NULL;
    }

    glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, major);
    glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, minor);
    renderer = glfwCreateWindow(width, height, "Mindustry", NULL, NULL);
    if (!renderer) {
        SDL_SetError("Wink could not create a WebGPU surface");
        return NULL;
    }

    glfwMakeContextCurrent(renderer);
    surface = window;
    return renderer;
}

int mindustry_gl_set_swap_interval(int interval) {
    glfwSwapInterval(interval);
    return 0;
}

void mindustry_gl_swap_window(SDL_Window *window) {
    if (window != surface || !renderer) return;
    uint32_t size = atomic_exchange(&pending_size, 0);
    if (size) {
        int width = size >> 16, height = size & 0xffff;
        SDL_SetWindowSize(window, width, height);
        glfwSetWindowSize(renderer, width, height);
    }
    glfwPollEvents();
    glfwSwapBuffers(renderer);
    if (!first_frame) {
        first_frame = 1;
        MAIN_THREAD_ASYNC_EM_ASM({ Module.onMindustryFrame?.(); });
    }
}

void mindustry_gl_get_drawable_size(SDL_Window *window, int *width, int *height) {
    if (window == surface && renderer) glfwGetFramebufferSize(renderer, width, height);
    else SDL_GetWindowSize(window, width, height);
}

SDL_bool mindustry_gl_extension_supported(const char *name) {
    return glfwExtensionSupported(name) ? SDL_TRUE : SDL_FALSE;
}

void *mindustry_gl_get_proc_address(const char *name) {
    return emscripten_glfw3_get_proc_address(name);
}

// Arc's openURI on the page: the game thread hands the link to the page's thread, where the pointer event that
// clicked it was handled, and the page asks the Stellite player to open it (its Redirect modal). Outside the
// player, such as a copy of the page on its own, it opens in a new tab
void mindustry_open_url(const char *url) {
    char *copy = strdup(url);
    if (!copy) return;
    MAIN_THREAD_ASYNC_EM_ASM({
        var url = UTF8ToString($0);
        _free($0);
        var game = globalThis.stelliteControls && globalThis.stelliteControls.game;
        if (game && typeof game.open === "function") game.open(url);
        else globalThis.open(url, "_blank", "noopener,noreferrer");
    }, copy);
}
