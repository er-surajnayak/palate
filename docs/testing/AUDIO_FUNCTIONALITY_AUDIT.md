# Palate Audio Functionality Audit

**Date:** 2026-12-25  
**Branch:** `person4` (based on `origin/main` `78e2eea`)  
**Scope:** End-to-end audit of audio capture, browser device compatibility, API transport, Groq Whisper model/language selection, and Indian English accuracy.

---

## 1. End-to-End Pipeline Audited

1. **AI Menu Studio UI:** `frontend/src/app/dashboard/studio/page.tsx`
2. **Voice Capture & State Machine:** `frontend/src/components/VoiceDictationButton.tsx`
3. **HTTP Client:** `frontend/src/lib/api-client.ts` (`apiFetch` with `isFormData: true`)
4. **Backend Audio Router:** `backend/app/api/routers/audio.py` (`POST /api/v1/audio/transcribe`)
5. **STT Provider:** `backend/app/services/speech/stt_provider.py` (`GroqWhisperProvider`)
6. **Context-Aware Normalizer:** `backend/app/services/speech/normalizer.py` (`normalize_restaurant_transcript`)

---

## 2. Confirmed Root Causes & Evidence

### A. Real Physical Test Evidence (Indian English Accuracy Failures)
- **Spoken 1:** `"Add dosa for 500 rupees."` → **Observed:** `"Add those of 500 rupees."`
- **Spoken 2:** `"Add paneer biryani for 300 rupees."` → **Observed:** `"Panir biryani Rp. 300.000."`

Root causes confirmed against code and live Groq A/B benchmarking:
1. **Auto Language Misdetection (`studio/page.tsx`):** `dictationLang` defaulted to `'auto'`, causing Whisper to omit `language` and misdetect Indian-accented English as **Indonesian (`id`)**, outputting Indonesian rupiah (`Rp. 300.000`) and Indonesian spelling (`Panir`).
2. **`whisper-large-v3-turbo` vs. `whisper-large-v3` Model Quality:** Live A/B testing proved `whisper-large-v3-turbo` struggled on Indian dish names (`"Add Painter Biryani"`, `"Change Pain or Ticker Price"`), whereas full **`whisper-large-v3`** with `language="en"` and a minimal non-sentence vocabulary list (`"Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani, Tikka, Masala, Rupees."`) transcribed **8/8** test phrases accurately.
3. **Lack of Safe Post-Processing Normalization:** Without context-gated corrections and explicit rupee formatting, phonetic confusions (`"those of"` for `"dosa for"`, `"doses"`, `"idlies"`, `"panir"`, `"biriyani"`) and inconsistent currency strings (`500 rupees`, `Rs. 180`) leaked into the Studio input.

### B. Earlier Pipeline Defects (Resolved & Protected Against Regression)
4. **Hardcoded Prose Prompt Leakage (`47de2d2`):** Original `"Restaurant menu items, Indian dishes like..."` caused `"Indian dishes like this."` on quiet/truncated audio. Replaced with a strictly non-sentence noun list guarded by `_is_prompt_echo()` (omitted for `hi`/`kn`).
5. **Groq Pure-Silence Hallucination:** `whisper-large-v3` / `turbo` can return `no_speech_prob: 0` and `"Thank you."` on pure digital silence or low-amplitude 60 Hz hum. Pure-silence PCM WAVs are short-circuited locally by `is_silent_wav()`, while browser captures use float-RMS silence gating (`0.0015`). *(Note: low-amplitude 60 Hz hum sent directly to the backend can still return `"Thank you."` — documented transparently below.)*
6. **Windows 11 Bluetooth A2DP → HFP Switching (`boAt Airdopes Flex 454`):** Handled via `echoCancellation: false`, `autoGainControl: true`, `onunmute` wait (1.2s), 350ms HFP settle warmup, 200ms trailing drain + `requestData()`, active `track.label` display, and `onDeviceMismatch` warnings.
7. **State Machine, Validation & HTTP Semantics:** Explicit `idle | initializing | ready | recording | processing | completed | error` state machine with `sessionIdRef` stale-callback guards, MIME allowlist validation (`400`), bounded 5 MB upload read (`413`), `asyncio.to_thread`, and structured `504`/`429`/`400`/`503` responses.
8. **False-Correction Catch During Testing:** An initial draft of `_RESTAURANT_CONTEXT_RE` included `doses`, causing `"Take two doses after lunch."` to be rewritten to `"Take two dosas after lunch."`. Removing `doses` from `_RESTAURANT_CONTEXT_RE` fixed the issue immediately and is locked by automated tests.

---

## 3. Empirical vs. Physical Verification Boundary

- **Verified live against Groq API:** `whisper-large-v3` + `language="en"` + minimal vocab hint + `normalize_restaurant_transcript` tested using Windows SAPI TTS WAVs (not mocked).
- **Physical human Indian-English microphone verification:** **PENDING** (must be executed manually on Windows 11 with built-in laptop mic and **boAt Airdopes Flex 454**).
