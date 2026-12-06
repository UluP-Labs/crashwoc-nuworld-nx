#include <math.h>
#include <stdint.h>
#include <string.h>

#if defined(__x86_64__) || defined(_M_X64)
#include <xmmintrin.h>

#pragma STDC FENV_ACCESS ON

#define NW_FPU_NEAREST(expr) \
    unsigned csr = _mm_getcsr(); \
    _mm_setcsr(csr & ~0x6000u); \
    float r = (expr); \
    _mm_setcsr(csr); \
    return r
#elif defined(__aarch64__)
#include "hle/fpcr.h"

/* Nearest, flush to zero kept, as clearing MXCSR's rounding bits does. The instruction itself is asm between the two
 * FPCR writes: GCC ignores FENV_ACCESS, and it had moved a plain a / b after the second write (toward zero, then). */
#define NW_FPU_NEAREST(insn, ...) \
    uint64_t fpcr = nw_fpcr_get(); \
    nw_fpcr_set(fpcr & ~NW_FPCR_RMODE_MASK); \
    float r; \
    __asm__ volatile(insn : "=w"(r) : __VA_ARGS__); \
    nw_fpcr_set(fpcr); \
    return r
#else
#define NW_FPU_NEAREST(expr) return (expr)
#endif

static void nw_fpu_guard(float *d, float *t)
{
    uint32_t a, b;
    memcpy(&a, d, sizeof(a));
    memcpy(&b, t, sizeof(b));
    int diff = (int)(a >> 23 & 0xFF) - (int)(b >> 23 & 0xFF);
    if (diff >= 25) {
        b &= 0x80000000u;
    } else if (diff > 0) {
        b &= 0xFFFFFFFFu << (diff - 1);
    } else if (diff <= -25) {
        a &= 0x80000000u;
    } else if (diff < 0) {
        a &= 0xFFFFFFFFu << (-diff - 1);
    }
    memcpy(d, &a, sizeof(a));
    memcpy(t, &b, sizeof(b));
}

float nw_fpu_add(float a, float b)
{
    nw_fpu_guard(&a, &b);
    return a + b;
}

float nw_fpu_sub(float a, float b)
{
    nw_fpu_guard(&a, &b);
    return a - b;
}

#if defined(__aarch64__)
static float nw_fpu_div_fpcr(float a, float b)
{
    NW_FPU_NEAREST("fdiv %s0, %s1, %s2", "w"(a), "w"(b));
}

/* Both normal and the quotient a normal single: divided as doubles, then rounded to nearest here, which needs no FPCR
 * writes (each one costs the pipeline). The double quotient is within an ulp of a double of the exact one (any
 * rounding), and the exact one is more than 16 of those from a midpoint between singles (24-bit operands; it is never
 * on one), so it rounds the same way. Checked against fdiv to nearest on 230 million pairs. The rest (zeros,
 * denormals, inf, NaN, results out of the normal range) take the FPCR way. */
float nw_fpu_div(float a, float b)
{
    uint32_t ia, ib;
    memcpy(&ia, &a, sizeof(ia));
    memcpy(&ib, &b, sizeof(ib));
    if ((ia >> 23 & 0xFF) - 1u < 254u && (ib >> 23 & 0xFF) - 1u < 254u) {
        double q = (double)a / (double)b;
        uint64_t u;
        memcpy(&u, &q, sizeof(u));
        uint64_t mag = u & UINT64_C(0x7FFFFFFFFFFFFFFF);
        if ((uint32_t)(mag >> 52) - 897u < 254u) { /* the single's exponent 1..254 */
            mag += UINT64_C(0x0FFFFFFF) + (mag >> 29 & 1); /* to nearest, ties to even, at 24 bits */
            uint32_t r = ((uint32_t)(mag >> 29) - (896u << 23)) | ((uint32_t)(u >> 32) & 0x80000000u);
            memcpy(&a, &r, sizeof(r));
            return a;
        }
    }
    return nw_fpu_div_fpcr(a, b);
}
#else
float nw_fpu_div(float a, float b)
{
    NW_FPU_NEAREST(a / b);
}
#endif

float nw_fpu_sqrt(float x)
{
    uint32_t bits;
    memcpy(&bits, &x, sizeof(bits));
    if ((bits & 0x7F800000u) == 0) {
        bits &= 0x80000000u;
        memcpy(&x, &bits, sizeof(bits));
        return x;
    }
#if defined(__aarch64__)
    x = fabsf(x);
    NW_FPU_NEAREST("fsqrt %s0, %s1", "w"(x));
#else
    NW_FPU_NEAREST(sqrtf(fabsf(x)));
#endif
}
