/* Debug > CPU profiler (game thread): every millisecond or so, a thread on another core pauses the game thread for an
 * instant and writes down where it is (its PC, its return address and the frames above it). Stopped, it saves the
 * samples to profile-N.txt next to the log; tools/nxprof.py turns them into function names with the build's ELF. */
#ifndef NUWORLD_PLATFORM_SWITCH_PROF_NX_H
#define NUWORLD_PLATFORM_SWITCH_PROF_NX_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* On the game thread, once, before it runs the game (src/port/game.c). */
void nw_switch_prof_register(void);

/* Each frame on the main thread, with the menu toggle: starts when it turns on, stops and saves when it turns off.
 * root: the data folder (ends in '/'), where profile-N.txt goes. */
void nw_switch_prof_poll(bool on, const char *root);

/* Samples taken so far while it runs, else 0. */
unsigned nw_switch_prof_count(void);

#ifdef __cplusplus
}
#endif

#endif
