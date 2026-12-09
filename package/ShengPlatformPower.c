/*
 * Bring-up stub for the native UFS root boot path.
 *
 * sheng-platform-power.patch calls sheng_pmgr_run() from the platform expert so
 * the PMGR is up before AMFI's ConfigurationSettings runs. This SoC has no
 * Apple PMGR block at all: the board publishes CaihongPMGRN as a stand-in, and
 * the payload gate (native-ufs-root=1 + pmgr=2) only requires the symbol to be
 * linked. The UFS controller performs its own bring-up in NativeUfs, so nothing
 * here needs to touch hardware.
 *
 * This is not a PMGR implementation and must not be read as one.
 */
void
sheng_pmgr_run(void)
{
}
