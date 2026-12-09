/*
 * The single platform hook ArmCpu links against. sheng ships a real
 * implementation inside its prelinked platform-power archive; this port has no
 * board sleep support yet, so an empty implementation keeps the link satisfied
 * without pretending CPU idle/sleep works on this hardware.
 *
 * Plain C on purpose: the symbol needs C linkage and the archive builder
 * compiles this file as C.
 */
void
arm64_platform_sleep_hook(void)
{
}
