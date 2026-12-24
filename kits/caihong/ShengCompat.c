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

bool native_dpu_retain_ubwc_companion(uint64_t anchor_pa, void **out_comp, uint32_t *out_total_bytes,
                                      uint32_t *out_pixel_offset, uint32_t *out_pitch, uint32_t *out_flag_pitch)
{
    (void)anchor_pa;
    (void)out_comp;
    (void)out_total_bytes;
    (void)out_pixel_offset;
    (void)out_pitch;
    (void)out_flag_pitch;
    return false;
}

/* Adreno fence observation without a GPU driver: report an immediately
 * completed fence (submitted == retired == 0). The display then retires each
 * swap at once, matching its CPU-only early exit when no GPU fence interface
 * is linked, instead of waiting on a fence that never advances. */
bool native_adreno_surface_fence(uint64_t first_pa, uint64_t mid_pa, uint64_t last_pa, void *info)
{
    (void)first_pa;
    (void)mid_pa;
    (void)last_pa;
    (void)info;
    return true;
}

bool native_adreno_both_rings_fences(uint32_t *r0_sub, uint32_t *r0_hw, uint32_t *r1_sub, uint32_t *r1_hw)
{
    (void)r0_sub;
    (void)r0_hw;
    (void)r1_sub;
    (void)r1_hw;
    return false;
}

bool native_adreno_fences_detail(uint32_t *submitted, uint32_t *retired, uint32_t *detail)
{
    *submitted = 0;
    *retired = 0;
    if (detail) {
        detail[0] = 0;
        detail[1] = 0;
        detail[2] = 0;
    }
    return true;
}

bool native_adreno_fences(uint32_t *submitted, uint32_t *retired)
{
    *submitted = 0;
    *retired = 0;
    return true;
}

bool native_adreno_ring_done_lockfree(uint32_t ring_done[2], uint32_t *recovery_epoch)
{
    (void)ring_done;
    (void)recovery_epoch;
    return false;
}

void native_adreno_register_display_wake(void (*cb)(void *ctx), void *ctx)
{
    (void)cb;
    (void)ctx;
}

void native_adreno_arm_display_watch(uint32_t r0_target, uint32_t r1_target, uint32_t global_target, bool use_surface)
{
    (void)r0_target;
    (void)r1_target;
    (void)global_target;
    (void)use_surface;
}

void native_adreno_disarm_display_watch(void)
{
}

void native_adreno_scanout_released(void)
{
}

/* XNU boot-progress diagnostic (CONFIG_XNU_BOOT_PROGRESS=n on caihong): no
 * progress stage publishing and no anchor repaint. prepare_scanout succeeds
 * so the legacy display probe may take the scanout frame. */
int boot_progress_pulse_anchor(uintptr_t base, uint64_t bytes, unsigned width, unsigned height, unsigned stride)
{
    (void)base;
    (void)bytes;
    (void)width;
    (void)height;
    (void)stride;
    return 0;
}

int boot_progress_prepare_scanout(void)
{
    return 1;
}

void boot_progress_cancel_scanout(void)
{
}

void boot_progress_stage(const char *message)
{
    (void)message;
}
