'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Button, InlineLoading } from '@carbon/react';
import { Checkmark, Close, Microphone, Renew, StopFilled } from '@carbon/icons-react';
import { ApiError, apiFetch, type TranscriptionResponse } from '@/lib/api-client';

export type VoiceDictationState =
  | 'idle'
  | 'initializing'
  | 'ready'
  | 'recording'
  | 'processing'
  | 'completed'
  | 'error';

export interface AudioInputDevice {
  deviceId: string;
  label: string;
}

const MIC_STORAGE_KEY = 'palate_mic_device_id';
const TRANSCRIBE_TIMEOUT_MS = 30_000;
const SILENCE_RMS_THRESHOLD = 0.0015;
const HFP_WARMUP_MS = 350;
const UNMUTE_WAIT_MS = 1200;
const STOP_DRAIN_MS = 200;
const COMPLETED_RESET_MS = 1200;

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

interface VoiceDictationButtonProps {
  onTranscript: (text: string) => void;
  onError?: (message: string) => void;
  onStateChange?: (state: VoiceDictationState) => void;
  onDeviceListRefresh?: () => void;
  onFallbackToDefault?: () => void;
  onDeviceMismatch?: (actualLabel: string) => void;
  deviceId?: string;
  language?: string;
  disabled?: boolean;
  maxSeconds?: number;
}

function pickSupportedMimeType(): { mimeType: string; ext: string } {
  if (typeof MediaRecorder === 'undefined') {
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

function extensionForMimeType(mimeType: string, fallbackExt: string): string {
  const base = (mimeType || '').split(';')[0].trim().toLowerCase();
  if (base === 'audio/mp4' || base === 'audio/x-m4a' || base === 'audio/m4a') return 'mp4';
  if (base === 'audio/ogg' || base === 'audio/opus') return 'ogg';
  if (base === 'audio/wav' || base === 'audio/wave' || base === 'audio/x-wav') return 'wav';
  if (base === 'audio/mpeg' || base === 'audio/mp3') return 'mp3';
  if (base === 'audio/webm') return 'webm';
  return fallbackExt || 'webm';
}

function mapMediaError(err: unknown): string {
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

function waitForTrackUnmute(track: MediaStreamTrack, timeoutMs: number): Promise<void> {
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

export function VoiceDictationButton({
  onTranscript,
  onError,
  onStateChange,
  onDeviceListRefresh,
  onFallbackToDefault,
  onDeviceMismatch,
  deviceId,
  language = 'auto',
  disabled = false,
  maxSeconds = 60,
}: VoiceDictationButtonProps) {
  const [state, setState] = useState<VoiceDictationState>('idle');
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>([0.2, 0.3, 0.2, 0.3, 0.2]);
  const [activeMicLabel, setActiveMicLabel] = useState<string>('');
  const [errorMessage, setErrorMessage] = useState<string>('');

  const sessionIdRef = useRef(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const stopDrainTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const completedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const cancelledRef = useRef(false);
  const disconnectedRef = useRef(false);
  const stoppingRef = useRef(false);
  const mountedRef = useRef(true);
  const extRef = useRef('webm');
  const analyserFramesRef = useRef(0);
  const hadNonSilentAudioRef = useRef(false);
  const languageRef = useRef(language);

  useEffect(() => {
    languageRef.current = language;
  }, [language]);

  const updateState = useCallback(
    (next: VoiceDictationState) => {
      if (!mountedRef.current) return;
      setState(next);
      onStateChange?.(next);
    },
    [onStateChange]
  );

  const reportError = useCallback(
    (message: string) => {
      if (!mountedRef.current) return;
      setErrorMessage(message);
      updateState('error');
      onError?.(message);
    },
    [onError, updateState]
  );

  const cleanupResources = useCallback(() => {
    if (stopDrainTimerRef.current) {
      clearTimeout(stopDrainTimerRef.current);
      stopDrainTimerRef.current = null;
    }
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (animFrameRef.current) {
      cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        t.onended = null;
        t.stop();
      });
      streamRef.current = null;
    }
    mediaRecorderRef.current = null;
    stoppingRef.current = false;
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      sessionIdRef.current += 1;
      cancelledRef.current = true;
      if (completedTimerRef.current) {
        clearTimeout(completedTimerRef.current);
        completedTimerRef.current = null;
      }
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        try {
          mediaRecorderRef.current.stop();
        } catch {
          // ignore
        }
      }
      cleanupResources();
    };
  }, [cleanupResources]);

  const stopRecorderNow = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== 'inactive') {
      try {
        if (typeof recorder.requestData === 'function') {
          recorder.requestData();
        }
      } catch {
        // ignore if unsupported in current recorder state
      }
      try {
        recorder.stop();
      } catch {
        // ignore
      }
    }
  }, []);

  // Auto-stop when maxSeconds is reached (outside setSeconds updater for StrictMode safety)
  useEffect(() => {
    if (state === 'recording' && seconds >= maxSeconds && !stoppingRef.current) {
      stoppingRef.current = true;
      stopRecorderNow();
    }
  }, [state, seconds, maxSeconds, stopRecorderNow]);

  const acquireStream = async (): Promise<MediaStream> => {
    const baseAudio: MediaTrackConstraints = {
      echoCancellation: false,
      noiseSuppression: true,
      autoGainControl: true,
    };
    if (!deviceId) {
      return navigator.mediaDevices.getUserMedia({ audio: baseAudio });
    }
    try {
      return await navigator.mediaDevices.getUserMedia({
        audio: { ...baseAudio, deviceId: { exact: deviceId } },
      });
    } catch (err) {
      const name =
        err instanceof DOMException || (err && typeof err === 'object' && 'name' in err)
          ? String((err as { name: string }).name)
          : '';
      if (name === 'OverconstrainedError' || name === 'NotFoundError') {
        onFallbackToDefault?.();
        return navigator.mediaDevices.getUserMedia({ audio: baseAudio });
      }
      throw err;
    }
  };

  const startRecording = async () => {
    if (disabled) return;
    if (state !== 'idle' && state !== 'completed' && state !== 'error') return;

    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === 'undefined'
    ) {
      reportError('Voice dictation is not supported in this browser.');
      return;
    }

    if (completedTimerRef.current) {
      clearTimeout(completedTimerRef.current);
      completedTimerRef.current = null;
    }

    const sid = ++sessionIdRef.current;
    const isStale = () => !mountedRef.current || sessionIdRef.current !== sid;

    setErrorMessage('');
    cancelledRef.current = false;
    disconnectedRef.current = false;
    stoppingRef.current = false;
    chunksRef.current = [];
    analyserFramesRef.current = 0;
    hadNonSilentAudioRef.current = false;
    setSeconds(0);
    updateState('initializing');

    try {
      const stream = await acquireStream();
      if (isStale()) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }

      onDeviceListRefresh?.();

      const audioTracks = stream.getAudioTracks();
      if (audioTracks.length === 0 || audioTracks[0].readyState !== 'live') {
        stream.getTracks().forEach((t) => t.stop());
        reportError('Selected microphone is not active. Check your audio device and try again.');
        return;
      }

      const activeTrack = audioTracks[0];
      const trackLabel = activeTrack.label || 'Default microphone';
      setActiveMicLabel(trackLabel);

      const trackSettings = typeof activeTrack.getSettings === 'function' ? activeTrack.getSettings() : {};
      if (deviceId && trackSettings.deviceId && trackSettings.deviceId !== deviceId) {
        onDeviceMismatch?.(trackLabel);
      }

      // Wait for muted track unmute (up to 1.2s) or Bluetooth A2DP -> HFP profile settle (350ms)
      const isBluetoothHfp =
        /hands-free|headset|bluetooth|airdopes|buds|pods/i.test(trackLabel) ||
        (typeof trackSettings.sampleRate === 'number' && trackSettings.sampleRate <= 16000);

      if (activeTrack.muted) {
        await waitForTrackUnmute(activeTrack, UNMUTE_WAIT_MS);
        if (isStale()) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
      } else if (isBluetoothHfp) {
        await new Promise((resolve) => window.setTimeout(resolve, HFP_WARMUP_MS));
        if (isStale()) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
      }

      if (activeTrack.readyState !== 'live') {
        stream.getTracks().forEach((t) => t.stop());
        reportError('Microphone was disconnected before recording started. Please try again.');
        return;
      }

      streamRef.current = stream;
      updateState('ready');

      const { mimeType, ext } = pickSupportedMimeType();
      extRef.current = ext;
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      activeTrack.onended = () => {
        if (isStale() || cancelledRef.current) return;
        disconnectedRef.current = true;
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          try {
            mediaRecorderRef.current.stop();
          } catch {
            cleanupResources();
            reportError('Microphone was disconnected during recording. Reconnect or select another microphone.');
          }
        } else {
          cleanupResources();
          reportError('Microphone was disconnected during recording. Reconnect or select another microphone.');
        }
      };

      recorder.ondataavailable = (ev) => {
        if (isStale()) return;
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      recorder.onerror = () => {
        if (isStale()) return;
        cancelledRef.current = true;
        cleanupResources();
        reportError('Recording failed due to an audio device error. Please try again.');
      };

      recorder.onstop = async () => {
        if (isStale()) {
          cleanupResources();
          return;
        }

        const wasCancelled = cancelledRef.current;
        const wasDisconnected = disconnectedRef.current;
        const recordedMime = recorder.mimeType || mimeType || 'audio/webm';
        const uploadExt = extensionForMimeType(recordedMime, extRef.current);
        const blob = new Blob(chunksRef.current, { type: recordedMime });
        const analyserFrames = analyserFramesRef.current;
        const hadAudio = hadNonSilentAudioRef.current;
        chunksRef.current = [];
        cleanupResources();

        if (wasDisconnected) {
          reportError('Microphone was disconnected during recording. Reconnect or select another microphone.');
          return;
        }

        if (wasCancelled) {
          updateState('idle');
          return;
        }

        if (blob.size === 0) {
          reportError('No audio was recorded. Check your microphone and try again.');
          return;
        }

        if (analyserFrames > 5 && !hadAudio) {
          reportError('No speech or audio signal detected. Check that your microphone is not muted.');
          return;
        }

        updateState('processing');
        const controller = new AbortController();
        abortControllerRef.current = controller;
        const timeoutId = setTimeout(() => controller.abort(), TRANSCRIBE_TIMEOUT_MS);

        try {
          const formData = new FormData();
          formData.append('file', blob, `dictation.${uploadExt}`);
          const activeLang = languageRef.current;
          if (activeLang && activeLang !== 'auto') {
            formData.append('language', activeLang);
          }
          const res = await apiFetch<TranscriptionResponse>('/api/v1/audio/transcribe', {
            method: 'POST',
            isFormData: true,
            body: formData,
            signal: controller.signal,
          });
          if (isStale()) return;
          if (res.text && res.text.trim()) {
            onTranscript(res.text.trim());
            updateState('completed');
            completedTimerRef.current = setTimeout(() => {
              if (!isStale()) {
                updateState('idle');
              }
            }, COMPLETED_RESET_MS);
          } else {
            reportError('No speech detected. Try speaking clearly and try again.');
          }
        } catch (err) {
          if (isStale()) return;
          if (err instanceof DOMException && err.name === 'AbortError') {
            reportError('Voice transcription timed out. Please try again.');
          } else {
            reportError(err instanceof ApiError ? err.message : 'Voice transcription failed.');
          }
        } finally {
          clearTimeout(timeoutId);
          if (abortControllerRef.current === controller) {
            abortControllerRef.current = null;
          }
        }
      };

      // Live waveform analyser with silent destination sink (required for Chromium/Bluetooth)
      try {
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          audioCtxRef.current = ctx;
          if (ctx.state === 'suspended') {
            await ctx.resume();
          }
          if (isStale()) {
            ctx.close().catch(() => {});
            stream.getTracks().forEach((t) => t.stop());
            return;
          }
          const src = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 256;
          const silentGain = ctx.createGain();
          silentGain.gain.value = 0;
          src.connect(analyser);
          analyser.connect(silentGain);
          silentGain.connect(ctx.destination);

          const freqData = new Uint8Array(analyser.frequencyBinCount);
          const hasFloatTime = typeof analyser.getFloatTimeDomainData === 'function';
          const floatTimeData = hasFloatTime ? new Float32Array(analyser.fftSize) : null;
          const byteTimeData = !hasFloatTime ? new Uint8Array(analyser.fftSize) : null;

          const tick = () => {
            if (isStale() || !audioCtxRef.current) return;
            analyser.getByteFrequencyData(freqData);

            let sumSq = 0;
            if (floatTimeData) {
              analyser.getFloatTimeDomainData(floatTimeData);
              for (let i = 0; i < floatTimeData.length; i++) {
                const sample = floatTimeData[i];
                sumSq += sample * sample;
              }
              const rms = Math.sqrt(sumSq / floatTimeData.length);
              analyserFramesRef.current += 1;
              if (rms >= SILENCE_RMS_THRESHOLD) {
                hadNonSilentAudioRef.current = true;
              }
            } else if (byteTimeData) {
              analyser.getByteTimeDomainData(byteTimeData);
              for (let i = 0; i < byteTimeData.length; i++) {
                const norm = (byteTimeData[i] - 128) / 128;
                sumSq += norm * norm;
              }
              const rms = Math.sqrt(sumSq / byteTimeData.length);
              analyserFramesRef.current += 1;
              if (rms >= SILENCE_RMS_THRESHOLD) {
                hadNonSilentAudioRef.current = true;
              }
            }

            // Use low-to-mid frequency bins (compatible with 8 kHz / 16 kHz Bluetooth HFP)
            setLevels([
              Math.max(0.15, (freqData[1] ?? 20) / 255),
              Math.max(0.15, (freqData[2] ?? 30) / 255),
              Math.max(0.15, (freqData[4] ?? 40) / 255),
              Math.max(0.15, (freqData[6] ?? 30) / 255),
              Math.max(0.15, (freqData[8] ?? 20) / 255),
            ]);
            animFrameRef.current = requestAnimationFrame(tick);
          };
          tick();
        }
      } catch {
        // Waveform visualization is optional; MediaRecorder still captures audio
      }

      if (isStale()) {
        cleanupResources();
        return;
      }

      recorder.start(250);
      updateState('recording');

      timerRef.current = setInterval(() => {
        if (isStale()) return;
        setSeconds((prev) => (prev >= maxSeconds ? maxSeconds : prev + 1));
      }, 1000);
    } catch (err) {
      if (isStale()) return;
      cleanupResources();
      reportError(mapMediaError(err));
    }
  };

  const stopAndConfirm = () => {
    if (stoppingRef.current) return;
    cancelledRef.current = false;
    stoppingRef.current = true;
    const sid = sessionIdRef.current;

    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      // Short trailing drain preserves the final syllable on Bluetooth HFP links
      stopDrainTimerRef.current = setTimeout(() => {
        stopDrainTimerRef.current = null;
        if (!mountedRef.current || sessionIdRef.current !== sid) return;
        stopRecorderNow();
      }, STOP_DRAIN_MS);
    } else {
      cleanupResources();
      updateState('idle');
    }
  };

  const cancelRecording = () => {
    cancelledRef.current = true;
    if (stopDrainTimerRef.current) {
      clearTimeout(stopDrainTimerRef.current);
      stopDrainTimerRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop();
      } catch {
        cleanupResources();
        updateState('idle');
      }
    } else {
      cleanupResources();
      updateState('idle');
    }
  };

  const dismissError = () => {
    setErrorMessage('');
    updateState('idle');
  };

  const formattedTime = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;

  if (state === 'initializing' || state === 'ready') {
    return (
      <div style={{ display: 'inline-flex', alignItems: 'center', padding: '0 0.5rem' }}>
        <InlineLoading description="Connecting mic…" />
      </div>
    );
  }

  if (state === 'processing') {
    return (
      <div style={{ display: 'inline-flex', alignItems: 'center', padding: '0 0.5rem' }}>
        <InlineLoading description="Transcribing…" />
      </div>
    );
  }

  if (state === 'recording') {
    return (
      <div
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '0.5rem',
          padding: '0.25rem 0.5rem',
          borderRadius: '6px',
          border: '1px solid var(--cds-support-error)',
          background: 'var(--cds-layer-02)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '2px', height: '1.25rem' }} aria-hidden="true">
          {levels.map((lv, idx) => (
            <span
              key={idx}
              style={{
                width: '3px',
                height: `${Math.round(lv * 18)}px`,
                background: 'var(--cds-support-error)',
                borderRadius: '2px',
                transition: 'height 80ms linear',
              }}
            />
          ))}
        </div>
        <span className="cds--type-code-01" style={{ minWidth: '2.75rem' }}>
          {formattedTime}
        </span>
        {activeMicLabel && (
          <span
            className="cds--type-helper-text-01"
            title={`Active microphone: ${activeMicLabel}`}
            style={{
              maxWidth: '9rem',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
              color: 'var(--cds-text-secondary)',
            }}
          >
            {activeMicLabel}
          </span>
        )}
        <Button
          size="sm"
          kind="ghost"
          hasIconOnly
          renderIcon={Close}
          iconDescription="Cancel recording"
          onClick={cancelRecording}
        />
        <Button
          size="sm"
          kind="primary"
          hasIconOnly
          renderIcon={Checkmark}
          iconDescription="Finish & transcribe"
          onClick={stopAndConfirm}
        />
      </div>
    );
  }

  if (state === 'completed') {
    return (
      <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
        <InlineLoading status="finished" description="Added" />
        <Button
          size="sm"
          kind="ghost"
          hasIconOnly
          renderIcon={Microphone}
          iconDescription="Dictate with microphone"
          disabled={disabled}
          onClick={startRecording}
        />
      </div>
    );
  }

  if (state === 'error') {
    return (
      <div
        role="alert"
        title={errorMessage}
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '0.25rem',
          padding: '0.125rem 0.25rem',
          borderRadius: '6px',
          border: '1px solid var(--cds-support-error)',
          background: 'var(--cds-layer-02)',
        }}
      >
        <Button
          size="sm"
          kind="ghost"
          hasIconOnly
          renderIcon={Renew}
          iconDescription="Retry dictation"
          disabled={disabled}
          onClick={startRecording}
        />
        <Button
          size="sm"
          kind="ghost"
          hasIconOnly
          renderIcon={Close}
          iconDescription="Dismiss error"
          onClick={dismissError}
        />
      </div>
    );
  }

  return (
    <Button
      size="sm"
      kind="ghost"
      hasIconOnly
      renderIcon={Microphone}
      iconDescription="Dictate with microphone"
      disabled={disabled}
      onClick={startRecording}
    />
  );
}

export { StopFilled };
