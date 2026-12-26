/* Render thread, with a current GL context (src/gfx/gl.h). */
#ifndef NUWORLD_GFX_BACKEND_H
#define NUWORLD_GFX_BACKEND_H

#include <stdbool.h>

#include "gfx/packet.h"

#define NW_BACKEND_SCALE_MAX 8
#ifdef __APPLE__
#define NW_BACKEND_SCALE_AUTO 4 /* the most auto takes: a MacBook is too slow for every pixel of its display */
#elif defined(__ANDROID__)
#define NW_BACKEND_SCALE_AUTO 3
#else
#define NW_BACKEND_SCALE_AUTO NW_BACKEND_SCALE_MAX
#endif

typedef struct NwRenderOptions {
    int scale; /* every surface's pixels across a GS pixel, 1-NW_BACKEND_SCALE_MAX; 0 = auto: the shown height */
    int msaa;  /* samples of the back buffer and the targets under its Z: 0 off, 2, 4 or 8, at most the GPU's */
    NwTexFilter filter;
    bool gems;
} NwRenderOptions;

bool nw_backend_init(void);
/* Wireframe and Screenshot, registered after the caller's own debug menus. */
void nw_backend_debug_menu(void);
void nw_backend_shutdown(void);
/* In a new context after the old one was lost: uploads everything again. What the game drew into targets is gone. */
bool nw_backend_restore(void);
/* Taken at the next frame. */
void nw_backend_set_options(const NwRenderOptions *o);
int nw_backend_scale(void);
int nw_backend_msaa(void);
/* now >= 0 (clock edges) blends the newest packet from the one before; NULL before the first packet. */
const NwPacket *nw_backend_frame(int width, int height, double now);
#ifdef NW_SWITCH
/* The performance overlay (main.c): what the backend did since the last call. */
typedef struct NwBackendPerf {
    uint64_t runs;   /* packets drawn */
    uint64_t draws;  /* draw commands in them */
    double gpu_ms;   /* the GPU's time for one frame (sampled), < 0 before a sample */
    /* The CPU's time a frame in nw_backend_frame's phases: blending two packets (interpolation), the game's uploads
     * (meshes, textures), handing the commands to the driver, and the rest (showing the picture). */
    double interp_ms, upload_ms, commands_ms, other_ms;
    /* Parts of them: the frame's buffers (start of the commands), clearing the window and showing the picture. */
    double buffers_ms, clear_ms, present_ms;
    /* Whole-target copies a packet (draws that read their own target) and the millions of pixels in them. */
    double copies, copy_mpix;
    /* Debug > Fast shaders, and the share of draws that took them. */
    bool fast_on;
    double fast_pct;
    /* The GPU's time by part on sampled frames ("draw 12.1, ..."), the pixels drawn a frame (< 0 before a sample),
     * the picture's size and the internal scale. */
    char parts[192];
    char top[400]; /* the costliest commands, a line each */
    /* CPU a frame in the commands: the draw calls, and the state set for them (nw_vu_use, nw_vu_pass). */
    double cpu_draw_ms, cpu_state_ms;
    double pixels;
    int pic_w, pic_h, scale;
} NwBackendPerf;
/* Timing on the GPU only while on (a query every few frames). */
void nw_backend_perf_enable(bool on);
void nw_backend_perf_take(NwBackendPerf *out);
#endif
/* The back buffer at the scale, without the overlay; false with SDL's error. */
bool nw_backend_save(const char *path);

#endif
