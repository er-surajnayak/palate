'use client';

import { useCallback, useEffect, useState } from 'react';

export interface AudioInputDevice {
  deviceId: string;
  label: string;
}

const MIC_STORAGE_KEY = 'palate_mic_device_id';

export function useAudioInputDevices() {
  const [devices, setDevices] = useState<AudioInputDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceIdState] = useState<string>(() => {
    if (typeof window === 'undefined') return '';
    try {
      return window.localStorage.getItem(MIC_STORAGE_KEY) || '';
    } catch {
      return '';
    }
  });

  const setSelectedDeviceId = useCallback((id: string) => {
    setSelectedDeviceIdState(id);
    if (typeof window !== 'undefined') {
      try {
        if (id) {
          window.localStorage.setItem(MIC_STORAGE_KEY, id);
        } else {
          window.localStorage.removeItem(MIC_STORAGE_KEY);
        }
      } catch {
        // Ignore storage quota / private mode errors
      }
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) {
      return;
    }
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const rawInputs = all
        .filter((d) => d.kind === 'audioinput' && d.deviceId)
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Microphone ${idx + 1}`,
        }));

      // Filter out Chromium pseudo-devices when real hardware inputs are present
      const realInputs = rawInputs.filter(
        (d) => d.deviceId !== 'default' && d.deviceId !== 'communications'
      );
      const inputs = realInputs.length > 0 ? realInputs : rawInputs;

      setDevices(inputs);
      setSelectedDeviceIdState((prev) => {
        if (prev && inputs.length > 0 && !inputs.some((d) => d.deviceId === prev)) {
          try {
            window.localStorage.removeItem(MIC_STORAGE_KEY);
          } catch {
            // ignore
          }
          return '';
        }
        return prev;
      });
    } catch {
      // Ignore enumeration errors before permission is granted
    }
  }, []);

  useEffect(() => {
    const initTimer = window.setTimeout(() => {
      void refreshDevices();
    }, 0);
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.addEventListener) {
      return () => window.clearTimeout(initTimer);
    }
    const handleChange = () => {
      void refreshDevices();
    };
    navigator.mediaDevices.addEventListener('devicechange', handleChange);
    return () => {
      window.clearTimeout(initTimer);
      navigator.mediaDevices.removeEventListener('devicechange', handleChange);
    };
  }, [refreshDevices]);

  return { devices, selectedDeviceId, setSelectedDeviceId, refreshDevices };
}

export function pickSupportedMimeType(): { mimeType: string; ext: string } {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return { mimeType: 'audio/webm', ext: 'webm' };
  }
  const candidates: Array<{ mimeType: string; ext: string }> = [
    { mimeType: 'audio/webm;codecs=opus', ext: 'webm' },
    { mimeType: 'audio/webm', ext: 'webm' },
    { mimeType: 'audio/mp4', ext: 'mp4' },
    { mimeType: 'audio/ogg;codecs=opus', ext: 'ogg' },
  ];
  for (const c of candidates) {
    if (MediaRecorder.isTypeSupported(c.mimeType)) {
      return c;
    }
  }
  return { mimeType: '', ext: 'webm' };
}

export function extensionForMimeType(mimeType: string, fallbackExt: string): string {
  const base = (mimeType || '').split(';')[0].trim().toLowerCase();
  if (base === 'audio/mp4' || base === 'audio/x-m4a' || base === 'audio/m4a') return 'mp4';
  if (base === 'audio/ogg' || base === 'audio/opus') return 'ogg';
  if (base === 'audio/wav' || base === 'audio/wave' || base === 'audio/x-wav') return 'wav';
  if (base === 'audio/mpeg' || base === 'audio/mp3') return 'mp3';
  if (base === 'audio/webm') return 'webm';
  return fallbackExt || 'webm';
}

export function mapMediaError(err: unknown): string {
  if (err instanceof DOMException || (err && typeof err === 'object' && 'name' in err)) {
    const name = String((err as { name: string }).name);
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      return 'Microphone access was denied. Enable microphone permission in your browser settings and try again.';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return 'No microphone was found. Connect a microphone and try again.';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return 'Microphone is currently in use by another application or could not be opened.';
    }
    if (name === 'OverconstrainedError') {
      return 'The selected microphone is unavailable. Switched back to system default — please try again.';
    }
    if (name === 'SecurityError') {
      return 'Microphone access requires a secure (HTTPS or localhost) connection.';
    }
    if (name === 'AbortError') {
      return 'Microphone initialization was interrupted. Please try again.';
    }
  }
  return 'Could not start microphone recording.';
}

export function waitForTrackUnmute(track: MediaStreamTrack, timeoutMs: number): Promise<void> {
  if (!track.muted) return Promise.resolve();
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      track.removeEventListener?.('unmute', onUnmute);
      resolve();
    };
    const onUnmute = () => finish();
    const timer = window.setTimeout(finish, timeoutMs);
    track.addEventListener?.('unmute', onUnmute);
  });
}
