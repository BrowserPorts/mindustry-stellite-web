#pragma once
#include <SDL.h>

#ifdef __cplusplus
extern "C" {
#endif

SDL_Window *mindustry_create_window(const char *title, int x, int y, int width, int height, Uint32 flags);
void mindustry_destroy_window(SDL_Window *window);
int mindustry_gl_set_attribute(SDL_GLattr attribute, int value);
SDL_GLContext mindustry_gl_create_context(SDL_Window *window);
int mindustry_gl_set_swap_interval(int interval);
void mindustry_gl_swap_window(SDL_Window *window);
void mindustry_gl_get_drawable_size(SDL_Window *window, int *width, int *height);
SDL_bool mindustry_gl_extension_supported(const char *name);
void *mindustry_gl_get_proc_address(const char *name);
void mindustry_open_url(const char *url);

#ifdef __cplusplus
}
#endif

#ifdef MINDUSTRY_REPLACE_SDL_GL
#define SDL_CreateWindow mindustry_create_window
#define SDL_DestroyWindow mindustry_destroy_window
#define SDL_GL_SetAttribute mindustry_gl_set_attribute
#define SDL_GL_CreateContext mindustry_gl_create_context
#define SDL_GL_SetSwapInterval mindustry_gl_set_swap_interval
#define SDL_GL_SwapWindow mindustry_gl_swap_window
#define SDL_GL_GetDrawableSize mindustry_gl_get_drawable_size
#define SDL_GL_ExtensionSupported mindustry_gl_extension_supported
#endif
