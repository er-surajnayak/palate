/**
 * K12 — Kitchen new-order sound.
 *
 * A short two-tone chime synthesized with the Web Audio API (no audio asset,
 * no network fetch). Browsers only allow audio after a user gesture, so the
 * AudioContext is created/resumed by {@link unlockOrderSound} from a tap or
 * click; {@link playNewOrderSound} is a no-op until then and while muted.
 *
 * Mute preference persists in localStorage under `palate.kitchen.sound`
 * (`"on"` | `"off"`, default `"on"`).
 */

export const ORDER_SOUND_PREF_KEY = 'palate.kitchen.sound';

let audioContext: AudioContext | null = null;

function getAudioContextConstructor(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null;
  const w = window as Window &
    typeof globalThis & { webkitAudioContext?: typeof AudioContext };
  return w.AudioContext ?? w.webkitAudioContext ?? null;
}

/** Whether the kitchen sound preference is enabled (default: enabled). */
export function isOrderSoundEnabled(): boolean {
  if (typeof window === 'undefined') return true;
  try {
    return window.localStorage.getItem(ORDER_SOUND_PREF_KEY) !== 'off';
  } catch {
    return true;
  }
}

/** Persist the kitchen sound preference. */
export function setOrderSoundEnabled(enabled: boolean): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(ORDER_SOUND_PREF_KEY, enabled ? 'on' : 'off');
  } catch {
    // Storage unavailable (private mode / quota) — preference just won't persist.
  }
}

/** True once an AudioContext exists and is running (i.e. audio is unlocked). */
export function isOrderSoundUnlocked(): boolean {
  return audioContext !== null && audioContext.state === 'running';
}

/**
 * Create/resume the shared AudioContext. Must be called from a user gesture
 * (tap/click/keydown) for the browser to allow playback.
 * Resolves to whether audio is now unlocked.
 */
export async function unlockOrderSound(): Promise<boolean> {
  const Ctor = getAudioContextConstructor();
  if (!Ctor) return false;
  try {
    if (!audioContext) {
      audioContext = new Ctor();
    }
    if (audioContext.state === 'suspended') {
      await audioContext.resume();
    }
    return audioContext.state === 'running';
  } catch {
    return false;
  }
}

function playTone(
  ctx: AudioContext,
  frequencyHz: number,
  startAt: number,
  durationSeconds: number
): void {
  const oscillator = ctx.createOscillator();
  const gain = ctx.createGain();
  oscillator.type = 'sine';
  oscillator.frequency.setValueAtTime(frequencyHz, startAt);
  // Gentle attack + exponential decay so the chime is clear but not harsh.
  gain.gain.setValueAtTime(0.0001, startAt);
  gain.gain.exponentialRampToValueAtTime(0.22, startAt + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.0001, startAt + durationSeconds);
  oscillator.connect(gain);
  gain.connect(ctx.destination);
  oscillator.start(startAt);
  oscillator.stop(startAt + durationSeconds + 0.05);
}

/**
 * Play the new-order chime (A5 → E6). No-op — returning `false` — when the
 * preference is muted or audio has not been unlocked by a user gesture yet.
 */
export function playNewOrderSound(): boolean {
  if (!isOrderSoundEnabled()) return false;
  if (!audioContext || audioContext.state !== 'running') return false;
  try {
    const now = audioContext.currentTime;
    playTone(audioContext, 880, now, 0.35);
    playTone(audioContext, 1318.5, now + 0.14, 0.5);
    return true;
  } catch {
    return false;
  }
}
