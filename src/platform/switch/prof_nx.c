/* Debug > CPU profiler (game thread): see prof_nx.h. A sample is the game thread's PC, its return address (x30) and
 * the return addresses up its frame-pointer chain, as offsets into NuWorld's code (the ELF's addresses: it is linked
 * at 0). The game thread is paused for each one (svcSetThreadActivity), which only a thread of the same process may
 * do, and only a few microseconds at a time: the game runs a little slower while the profiler is on. */
#include "platform/switch/prof_nx.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "platform/log.h"

#include <switch.h>

#define NW_PROF_DEPTH 14
#define NW_PROF_MAX 60000 /* about a minute */
#define NW_PROF_CORE 2    /* the renderer is on core 0, the game on core 1 */

typedef struct {
    u32 pc, lr;
    u32 up[NW_PROF_DEPTH]; /* 0 past the end of the chain */
} NwProfSample;

/* switch.ld: where NuWorld's code starts (the load address) and ends. */
extern char __start__[], __rodata_start[];

static struct {
    Handle game;
    u64 stack_lo, stack_hi; /* the game thread's stack mapping */
    Thread thread;
    bool running;
    int stop; /* atomic */
    NwProfSample *samples;
    u32 count, failed;
    u64 started_ns, stopped_ns;
    u64 base, code_end;
} nw_prof;

void nw_switch_prof_register(void)
{
    MemoryInfo info;
    u32 page;
    int here = 0;
    if (R_SUCCEEDED(svcQueryMemory(&info, &page, (u64)(uintptr_t)&here))) {
        nw_prof.stack_lo = info.addr;
        nw_prof.stack_hi = info.addr + info.size;
    }
    __atomic_store_n(&nw_prof.game, threadGetCurHandle(), __ATOMIC_RELEASE);
}

static inline bool nw_prof_code(u64 addr)
{
    return addr >= nw_prof.base && addr < nw_prof.code_end;
}

static inline u32 nw_prof_off(u64 addr)
{
    return nw_prof_code(addr) ? (u32)(addr - nw_prof.base) : 0;
}

/* Runs while the game thread is paused: its stack holds still. */
static void nw_prof_take(const ThreadContext *ctx, NwProfSample *s)
{
    memset(s, 0, sizeof(*s));
    s->pc = nw_prof_off(ctx->pc.x);
    s->lr = nw_prof_off(ctx->lr);
    u64 fp = ctx->fp, lo = ctx->sp > nw_prof.stack_lo ? ctx->sp : nw_prof.stack_lo;
    for (int i = 0; i < NW_PROF_DEPTH; i++) {
        if (fp < lo || fp + 16 > nw_prof.stack_hi || (fp & 7)) {
            break;
        }
        const u64 *frame = (const u64 *)(uintptr_t)fp;
        u64 next = frame[0], ret = frame[1];
        if (!nw_prof_code(ret)) {
            break;
        }
        s->up[i] = (u32)(ret - nw_prof.base);
        if (next <= fp) {
            break;
        }
        fp = next;
    }
}

/* No logging or allocating in here: the game thread may be paused holding the lock either needs. */
static void nw_prof_run(void *arg)
{
    (void)arg;
    Handle game = __atomic_load_n(&nw_prof.game, __ATOMIC_ACQUIRE);
    u64 seed = armGetSystemTick() | 1;
    while (!__atomic_load_n(&nw_prof.stop, __ATOMIC_ACQUIRE)) {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        /* 0.9 to 1.1 ms: never in step with the game's 60 Hz */
        svcSleepThread(900000 + (s64)(seed % 200000));
        u32 n = nw_prof.count;
        if (n >= NW_PROF_MAX) {
            continue;
        }
        if (R_FAILED(svcSetThreadActivity(game, ThreadActivity_Paused))) {
            nw_prof.failed++;
            continue;
        }
        ThreadContext ctx;
        Result rc = svcGetThreadContext3(&ctx, game);
        if (R_SUCCEEDED(rc)) {
            nw_prof_take(&ctx, &nw_prof.samples[n]);
        }
        svcSetThreadActivity(game, ThreadActivity_Runnable);
        if (R_SUCCEEDED(rc)) {
            __atomic_store_n(&nw_prof.count, n + 1, __ATOMIC_RELEASE);
        } else {
            nw_prof.failed++;
        }
    }
}

static void nw_prof_start(void)
{
    if (!__atomic_load_n(&nw_prof.game, __ATOMIC_ACQUIRE)) {
        nw_log_warn(NW_LOG_APP, "profiler: the game thread is not running yet");
        return;
    }
    nw_prof.base = (u64)(uintptr_t)__start__;
    nw_prof.code_end = (u64)(uintptr_t)__rodata_start;
    if (!nw_prof.samples) {
        nw_prof.samples = malloc(sizeof(NwProfSample) * NW_PROF_MAX);
        if (!nw_prof.samples) {
            nw_log_error(NW_LOG_APP, "profiler: out of memory");
            return;
        }
    }
    nw_prof.count = nw_prof.failed = 0;
    __atomic_store_n(&nw_prof.stop, 0, __ATOMIC_RELEASE);
    Result rc = threadCreate(&nw_prof.thread, nw_prof_run, NULL, NULL, 0x4000, 0x2B, NW_PROF_CORE);
    if (R_SUCCEEDED(rc)) {
        rc = threadStart(&nw_prof.thread);
        if (R_FAILED(rc)) {
            threadClose(&nw_prof.thread);
        }
    }
    if (R_FAILED(rc)) {
        nw_log_error(NW_LOG_APP, "profiler: no thread (0x%x)", rc);
        return;
    }
    nw_prof.running = true;
    nw_prof.started_ns = SDL_GetTicksNS();
    nw_log_info(NW_LOG_APP, "profiler: started (code 0x%llx-0x%llx, stack 0x%llx-0x%llx)",
                (unsigned long long)nw_prof.base, (unsigned long long)nw_prof.code_end,
                (unsigned long long)nw_prof.stack_lo, (unsigned long long)nw_prof.stack_hi);
}

static void nw_prof_save(const char *root)
{
    char path[512];
    FILE *f = NULL;
    for (int i = 1; i < 1000 && !f; i++) {
        SDL_snprintf(path, sizeof(path), "%sprofile-%d.txt", root ? root : "", i);
        FILE *old = fopen(path, "rb");
        if (old) {
            fclose(old);
            continue;
        }
        f = fopen(path, "wb");
        if (!f) {
            break;
        }
    }
    if (!f) {
        nw_log_error(NW_LOG_APP, "profiler: cannot write %s", path);
        return;
    }
    static char buf[1 << 16];
    setvbuf(f, buf, _IOFBF, sizeof(buf));
    u32 n = __atomic_load_n(&nw_prof.count, __ATOMIC_ACQUIRE);
    fprintf(f, "# NuWorld Switch port %s: CPU profile of the game thread (tools/nxprof.py reads it)\n",
            NW_PORT_VERSION);
    fprintf(f, "# samples %u failed %u seconds %.2f depth %d\n", n, nw_prof.failed,
            (double)(nw_prof.stopped_ns - nw_prof.started_ns) / 1e9, NW_PROF_DEPTH);
    fprintf(f, "# anchor nw_switch_prof_register 0x%x\n", nw_prof_off((u64)(uintptr_t)nw_switch_prof_register));
    fprintf(f, "# pc lr up...\n");
    for (u32 i = 0; i < n; i++) {
        const NwProfSample *s = &nw_prof.samples[i];
        fprintf(f, "%x %x", s->pc, s->lr);
        for (int d = 0; d < NW_PROF_DEPTH && s->up[d]; d++) {
            fprintf(f, " %x", s->up[d]);
        }
        fputc('\n', f);
    }
    bool ok = !ferror(f);
    ok = fclose(f) == 0 && ok;
    if (ok) {
        nw_log_info(NW_LOG_APP, "profiler: %u samples (%u failed) saved to %s", n, nw_prof.failed, path);
    } else {
        nw_log_error(NW_LOG_APP, "profiler: writing %s failed", path);
    }
}

void nw_switch_prof_poll(bool on, const char *root)
{
    static bool was_on;
    if (on == was_on) {
        return;
    }
    was_on = on;
    if (on) {
        nw_prof_start();
    } else if (nw_prof.running) {
        __atomic_store_n(&nw_prof.stop, 1, __ATOMIC_RELEASE);
        threadWaitForExit(&nw_prof.thread);
        threadClose(&nw_prof.thread);
        nw_prof.running = false;
        nw_prof.stopped_ns = SDL_GetTicksNS();
        nw_prof_save(root);
    }
}

unsigned nw_switch_prof_count(void)
{
    return nw_prof.running ? __atomic_load_n(&nw_prof.count, __ATOMIC_ACQUIRE) : 0;
}
