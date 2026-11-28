const DEFAULT_BOT = 'alan_continuum_bot';

/**
 * A deterministic pairing code for on-device demo mode.
 *
 * The real code comes from `POST /v1/relatives/pair`; this only exists so the
 * onboarding screen is honest and usable when BE-01 is not running yet.
 */
export function demoPairingCode(memberReference: string): string {
  const hex = memberReference.replace(/^mem_/, '').slice(0, 4).toUpperCase();
  return `ALAN-${hex}`;
}

export function telegramDeepLink(
  code: string,
  bot: string = process.env.EXPO_PUBLIC_TELEGRAM_BOT ?? DEFAULT_BOT,
): string {
  return `https://t.me/${bot}?start=${encodeURIComponent(code)}`;
}
