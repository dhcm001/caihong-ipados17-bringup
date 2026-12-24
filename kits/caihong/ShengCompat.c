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

/* Panel state shared with ArmCpu: zero means no external display is active and
 * no platform idle hooks are installed. */
volatile uint32_t native_external_display_active = 0;
void (*arm64_platform_idle_enter_hook)(void) = 0;
void (*arm64_platform_idle_resume_hook)(void) = 0;

/* Optional GPU trace ABI (NativeGpuTrace.h): disabled, no records, empty dump. */
int native_gpu_trace_enabled(void)
{
    return 0;
}

void native_gpu_trace_record(uint32_t event, uint32_t pid, const uint64_t *values, uint32_t count)
{
    (void)event;
    (void)pid;
    (void)values;
    (void)count;
}

uint32_t native_gpu_trace_snapshot(void *out, uint32_t bytes)
{
    (void)out;
    (void)bytes;
    return 0;
}

/* UFS/DPU scanout mapping: state bit 31 clear means unavailable; no mapping. */
volatile uint32_t native_ufs_dpu_state = 0;

uint32_t native_ufs_dpu_map(unsigned slot, const uint64_t *pages, unsigned count)
{
    (void)slot;
    (void)pages;
    (void)count;
    return 0;
}

/* DPU UBWC observation: report "not available", so the display keeps its
 * plain linear scanout path. */
bool native_dpu_ubwc_ready(void)
{
    return false;
}

void native_dpu_set_scanout_slot(unsigned slot, uint64_t physical)
{
    (void)slot;
    (void)physical;
}

bool native_dpu_ubwc_companion_matches(uint64_t anchor_pa, const void *comp_desc, bool cur_active)
{
    (void)anchor_pa;
    (void)comp_desc;
    (void)cur_active;
    return false;
}
