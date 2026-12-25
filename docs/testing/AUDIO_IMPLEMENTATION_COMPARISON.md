# Palate Audio Implementation Comparison

**Date:** 2026-12-25  
**Branch:** `person4` (based on `origin/main` `78e2eea`)  
**Original Audio Baseline:** Commit `47de2d2` (`feat: add r3 menu studio, voice dictation, and embedding sync services`)

---

## 1. Original (`47de2d2`) vs. Previous Fix Round vs. Current (`person4`)

| Capability | Original (`47de2d2`) | Previous Round (Pre-Physical Test) | Current Implementation (`person4`) |
|---|---|---|---|
| **Whisper model** | `whisper-large-v3-turbo` | `whisper-large-v3-turbo` | **`whisper-large-v3`** (env `GROQ_WHISPER_MODEL`) |
| **Default language** | `'auto'` (misdetected Indian English as Indonesian `Rp.`) | `'auto'` | **`'en'`** (selectable: `Auto`, `English`, `Hindi`, `Kannada`) |
| **Prompt strategy** | Long prose (`"Restaurant menu items, Indian dishes like..."` → leaked `"Indian dishes like this."`) | No prompt | Minimal noun-only vocab hint (`"Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani, Tikka, Masala, Rupees."`) for `en`/`auto` only + `_is_prompt_echo()` guard |
| **Vocabulary & INR normalization** | None (`"those of"`, `"panir"`, `"500 rupees"`, `"Rs. 180"`) | None | Context-gated `normalize_restaurant_transcript()` + explicit INR-only `₹` normalization (never touches `Rp.`, bare numbers, or unrelated prose) |
| **Silence & hum protection** | None (`"Thank you."` on silence) | `is_silent_wav()` + segment filters | `is_silent_wav()` (5.86 ms short-circuit) + `no_speech_prob >= 0.65` + repetition filter + `_is_prompt_echo()` + frontend float-RMS gate (`0.0015`) |
| **Bluetooth HFP (`boAt Airdopes Flex 454`)** | `echoCancellation: true`, immediate start/stop | HFP warmup, active label, drain | Retained: `echoCancellation: false`, `autoGainControl: true`, `onunmute` wait (1.2s), 350ms warmup, 200ms drain, `requestData()`, `track.label` |
| **Mic selector & state machine** | None / 3 states | Full selector + 7-state machine + retry | Retained: 7 states (`idle`→`initializing`→`ready`→`recording`→`processing`→`completed`→`error`), `sessionIdRef`, pseudo-device filtering, `onDeviceMismatch`, inline Retry |
| **Upload validation & errors** | Ext-only, flat `503`, sync `httpx` | MIME allowlist, bounded 5 MB, `asyncio.to_thread`, `504`/`429`/`400`/`503` | Retained and verified |
| **Automated tests** | 1 fake-provider API test + mic button visibility | 13 pytest + 2 Playwright | **29 pytest** + **2 Playwright audio** + **1 Playwright Studio** + **8/8 live SAPI TTS Groq checks** |
