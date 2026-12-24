/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Neutral definitions for the weak sheng hooks that GopFramebuffer, ArmCpu and
 * AppleARMBacklight test for at run time. The caihong port has no sheng DPU
 * vblank, external display, ALS or GPU-render services, so each hook reports
 * "absent/unsupported"; every caller already guards its call with a symbol
 * address check. Without these definitions the kernel link fails on the
 * unresolved weak imports. */
#include <stdbool.h>
#include <stdint.h>

volatile uint32_t sheng_system_sleeping = 0;

bool sheng_sched_has_active_gpu_render(void)
{
    return false;
}

void sheng_gpu_note_display_wait(void)
{
}

/* Non-zero: no hardware vblank source; the display falls back to its timer. */
int sheng_dpu_vblank_register(void (*cb)(void *), void *ctx)
{
    (void)cb;
    (void)ctx;
    return -1;
}

void sheng_dpu_vblank_arm(bool enable)
{
    (void)enable;
}

uint64_t sheng_dpu_vblank_last_abs(void)
{
    return 0;
}

void sheng_display_standby_notify(bool off)
{
    (void)off;
}

void sheng_display_standby_wait_awake(void)
{
}

/* Non-null pointer would make the dp>=3 path call it; returning no object
 * makes sheng_ext_display_attach() report that no external display exists. */
void *sheng_external_display_allocate(void)
{
    return 0;
}

void caihong_external_display_static_init(void) __asm__("__GLOBAL__sub_I_ShengExternalDisplay.cpp");
void caihong_external_display_static_init(void)
{
}

void sheng_als_notify_manual(int32_t nits_16_16)
{
    (void)nits_16_16;
}

void sheng_als_notify_display(int active)
{
    (void)active;
}
