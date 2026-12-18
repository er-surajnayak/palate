'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Button, InlineLoading } from '@carbon/react';
import { Checkmark, Close, Microphone, StopFilled } from '@carbon/icons-react';
import { ApiError, apiFetch, type TranscriptionResponse } from '@/lib/api-client';

interface VoiceDictationButtonProps {
  onTranscript: (text: string) => void;
  onError?: (message: string) => void;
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

export function VoiceDictationButton({
  onTranscript,
  onError,
  language = 'auto',
  disabled = false,
  maxSeconds = 60,
}: VoiceDictationButtonProps) {
  const [state, setState] = useState<'idle' | 'recording' | 'transcribing'>('idle');
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>([0.2, 0.3, 0.2, 0.3, 0.2]);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const cancelledRef = useRef(false);
  const extRef = useRef('webm');

  const cleanupResources = useCallback(() => {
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
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    mediaRecorderRef.current = null;
  }, []);

  useEffect(() => cleanupResources, [cleanupResources]);

  const startRecording = async () => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      onError?.('Voice dictation is not supported in this browser.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      cancelledRef.current = false;
      chunksRef.current = [];
      setSeconds(0);

      const { mimeType, ext } = pickSupportedMimeType();
      extRef.current = ext;
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = async () => {
        const wasCancelled = cancelledRef.current;
        const recordedMime = recorder.mimeType || mimeType || 'audio/webm';
        const blob = new Blob(chunksRef.current, { type: recordedMime });
        chunksRef.current = [];
        cleanupResources();

        if (wasCancelled || blob.size === 0) {
          setState('idle');
          return;
        }

        setState('transcribing');
        try {
          const formData = new FormData();
          formData.append('file', blob, `dictation.${extRef.current}`);
          if (language && language !== 'auto') {
            formData.append('language', language);
          }
          const res = await apiFetch<TranscriptionResponse>('/api/v1/audio/transcribe', {
            method: 'POST',
            isFormData: true,
            body: formData,
          });
          if (res.text) {
            onTranscript(res.text);
          } else {
            onError?.('No speech detected. Try speaking clearly and try again.');
          }
        } catch (err) {
          onError?.(err instanceof ApiError ? err.message : 'Voice transcription failed.');
        } finally {
          setState('idle');
        }
      };

      // Live waveform analyser
      try {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          audioCtxRef.current = ctx;
          const src = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 32;
          src.connect(analyser);
          const data = new Uint8Array(analyser.frequencyBinCount);
          const tick = () => {
            analyser.getByteFrequencyData(data);
            setLevels([
              Math.max(0.15, (data[1] ?? 20) / 255),
              Math.max(0.15, (data[3] ?? 30) / 255),
              Math.max(0.15, (data[5] ?? 40) / 255),
              Math.max(0.15, (data[7] ?? 30) / 255),
              Math.max(0.15, (data[9] ?? 20) / 255),
            ]);
            animFrameRef.current = requestAnimationFrame(tick);
          };
          tick();
        }
      } catch {
        // Waveform visualization is optional
      }

      recorder.start(250);
      setState('recording');

      timerRef.current = setInterval(() => {
        setSeconds((prev) => {
          if (prev + 1 >= maxSeconds) {
            mediaRecorderRef.current?.stop();
            return maxSeconds;
          }
          return prev + 1;
        });
      }, 1000);
    } catch (err) {
      cleanupResources();
      setState('idle');
      const msg =
        err instanceof DOMException && err.name === 'NotAllowedError'
          ? 'Microphone access was denied. Enable microphone permission to dictate.'
          : 'Could not start microphone recording.';
      onError?.(msg);
    }
  };

  const stopAndConfirm = () => {
    cancelledRef.current = false;
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    }
  };

  const cancelRecording = () => {
    cancelledRef.current = true;
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    } else {
      cleanupResources();
      setState('idle');
    }
  };

  const formattedTime = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;

  if (state === 'transcribing') {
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
