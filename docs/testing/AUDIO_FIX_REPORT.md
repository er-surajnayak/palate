# Palate Audio Fix & Verification Report

**Date:** 2026-12-25  
**Branch:** `person4` (based on `origin/main` `78e2eea`)  
**Scope:** Indian English recognition upgrade (`whisper-large-v3`, default `en`, minimal non-sentence vocab hint, `_is_prompt_echo`), safe context-aware restaurant & rupee normalizer, and full regression verification.

---

## 1. Root Cause Summary

1. **`auto` Language Misdetection:** `studio/page.tsx` defaulted to `dictationLang='auto'`, allowing Whisper to misdetect Indian-accented English (`"Add paneer biryani for 300 rupees."`) as Indonesian (`"Panir biryani Rp. 300.000."`).
2. **Model Accuracy Gap:** `whisper-large-v3-turbo` misrecognized Indian dishes (`"Painter Biryani"`, `"Pain or Ticker Price"`); upgrading to `whisper-large-v3` (configurable via `GROQ_WHISPER_MODEL`) with a minimal non-sentence noun list resolved all 8 benchmarked commands.
3. **Phonetic Confusion & Currency Inconsistency:** Added context-gated post-processing in `normalizer.py` that fixes common Indian menu confusions (`those of` → `dosa for` only between menu verb and amount, `panir`→`paneer`, `idlies`→`idlis`, `biriyani`→`biryani`, `<modifier/qty> doses`→`dosas` only in restaurant context) and normalizes explicit Indian rupee markers (`500 rupees`, `Rs. 180`, `1,500 rupees`, `49.50 rupees` → `₹...`) while leaving Indonesian `Rp.`, bare numbers, and unrelated speech untouched.

---

## 2. Files Modified & Changes Implemented

| File | Changes |
|---|---|
| `backend/app/core/config.py` | Added `groq_whisper_model: str = Field(default="whisper-large-v3", alias="GROQ_WHISPER_MODEL")`. |
| `backend/app/services/speech/normalizer.py` | New module providing `NormalizedTranscript` and `normalize_restaurant_transcript()` with context-gated vocabulary rules and explicit INR-only currency formatting (ignores `Rp.` and bare numbers). |
| `backend/app/services/speech/stt_provider.py` | Changed default `model_name` to `"whisper-large-v3"`; added `_is_prompt_echo()` rejecting vocab-list echoes (`>= 4` words with `>= 80%` overlap). Retained `temperature="0"`, `is_silent_wav()`, `_is_degenerate_segment()`, and typed errors. |
| `backend/app/services/speech/__init__.py` | Exported `NormalizedTranscript` and `normalize_restaurant_transcript`. |
| `backend/app/api/routers/audio.py` | Added minimal noun-only `_INDIAN_MENU_VOCAB_HINT = "Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani, Tikka, Masala, Rupees."` (used for `en`/`auto`, omitted for `hi`/`kn`); wired `cfg.groq_whisper_model`; normalized returned text via `normalize_restaurant_transcript()`. |
| `frontend/src/app/dashboard/studio/page.tsx` | Changed default `dictationLang` from `'auto'` to `'en'` (all options `Auto`, `English`, `Hindi`, `Kannada` remain selectable). |
| `tests/test_audio_stt.py` | Expanded to 27 audio/STT tests covering normalizer corrections, 7 false-correction tests, `_is_prompt_echo`, vocab-hint language gating, silence short-circuit, and `504`/`429`/`400`/`503` mapping. |
| `frontend/tests/audio-dictation.spec.ts` | Asserts `#studio-dictation-lang` defaults to `'en'` and sends `language=en` in FormData alongside existing mic/HFP/error/retry/cancel/repeat coverage. |

---

## 3. Automated Test & Build Results

| Check | Command | Result |
|---|---|---|
| Backend audio & studio pytest | `.venv\Scripts\pytest.exe -v tests/test_audio_stt.py tests/test_r3_studio_and_voice.py` | **29 passed** (8.17s, 2 deprecation warnings) |
| Frontend TypeScript check | `cd frontend && npx tsc --noEmit` | **Passed** (0 errors) |
| Frontend ESLint | `cd frontend && npm run lint` | **Passed** (0 errors, 0 warnings) |
| Frontend production build | `cd frontend && npm run build` | **Passed** (`next build --webpack`, 19/19 pages) |
| Playwright voice dictation E2E | `cd frontend && npx playwright test tests/audio-dictation.spec.ts --reporter=list` | **2 passed** (11.9s each, synthetic fixtures) |
| Playwright AI Menu Studio E2E | `cd frontend && npx playwright test tests/ai-menu-studio.spec.ts --reporter=list` | **1 passed** (10.2s after warm compile; initial cold `/dashboard` compile hit 5s redirect timeout) |

---

## 4. Live Empirical Groq Whisper Results (`whisper-large-v3`, `language="en"`, SAPI TTS WAVs — Not Mocked)

Prompt: `'Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani, Tikka, Masala, Rupees.'`

| # | Input Phrase | Raw Whisper Output | Final Normalized Output | Corrections Applied | Latency |
|---|---|---|---|---|---|
| 1 | `"Add dosa for 500 rupees."` | `"Add Dosa for 500 Rupees."` | `"Add Dosa for ₹500."` | `currency_suffix->inr_symbol` | 747.07 ms |
| 2 | `"Add paneer biryani for 300 rupees."` | `"Add Paneer Biryani for 300 Rupees."` | `"Add Paneer Biryani for ₹300."` | `currency_suffix->inr_symbol` | 368.92 ms |
| 3 | `"Add masala dosa for 80 rupees."` | `"Add Masala Dosa for 80 Rupees."` | `"Add Masala Dosa for ₹80."` | `currency_suffix->inr_symbol` | 390.26 ms |
| 4 | `"Add two idlis for 40 rupees."` | `"Add 2 Idlis for 40 Rupees."` | `"Add 2 Idlis for ₹40."` | `currency_suffix->inr_symbol` | 409.81 ms |
| 5 | `"Change paneer tikka price to 250 rupees."` | `"Change Paneer Tikka Price to 250 Rupees."` | `"Change Paneer Tikka Price to ₹250."` | `currency_suffix->inr_symbol` | 551.23 ms |
| 6 | `"Add chicken biryani for 180 rupees."` | `"Add Chicken Biryani for 180 Rupees."` | `"Add Chicken Biryani for ₹180."` | `currency_suffix->inr_symbol` | 492.61 ms |
| 7 | `"Delete the dosa item."` | `"Delete the Dosa item."` | `"Delete the Dosa item."` | none | 390.60 ms |
| 8 | `"Hello."` | `"Hello."` | `"Hello."` | none | 326.64 ms |
| 9 | `"Please check those of the remaining tables."` | `"Please check those of the remaining tables."` | `"Please check those of the remaining tables."` | none | 374.68 ms |
| — | `HUM_60HZ` (low-amplitude sine hum) | `"Thank you."` | `"Thank you."` | none | 296.42 ms |
| — | `SILENCE_2S` (pure digital silence) | `""` | `""` | short-circuited locally | 5.86 ms |

### False-Correction Unit Tests (`tests/test_audio_stt.py` — All Passing)
- `"Please check those of the remaining tables."` → unchanged
- `"Remove those of the old items."` → unchanged
- `"Take two doses after lunch."` → unchanged
- `"Panir biryani Rp. 300.000."` → `"Paneer biryani Rp. 300.000."` (Indonesian `Rp.` preserved — NOT rewritten to `₹`)
- `"Hello."` → unchanged
- `"Table 5 needs water."` → unchanged
- `"Increase all prices by 10%."` → unchanged

---

## 5. Physical Microphone Verification Status: **PENDING (Manual Re-Test Required)**

Synthetic SAPI TTS WAVs do **not** validate real Indian-English human accents or physical Bluetooth hardware drivers. Please re-test manually at `http://127.0.0.1:3000/dashboard/studio`:

1. Confirm `#studio-dictation-lang` shows **`Lang: English`** by default.
2. **Built-in Laptop Mic** and **boAt Airdopes Flex 454 (Hands-Free)**:
   - Speak `"Add dosa for 500 rupees."` → expect `"Add Dosa for ₹500."` (or lowercase equivalent).
   - Speak `"Add paneer biryani for 300 rupees."` → expect `"Add Paneer Biryani for ₹300."` (no `Rp. 300.000`!).
   - Speak `"Add masala dosa for 80 rupees."`, `"Add two idlis for 40 rupees."`, `"Change paneer tikka price to 250 rupees."`, `"Add chicken biryani for 180 rupees."`, `"Delete the dosa item."`, `"Hello."`.
   - Confirm active mic label, zero clipping, and repeated recordings without refreshing.
3. **Wired earphones / USB mic** (if available): confirm device detection, capture, and recovery on disconnect.

---

## 6. Remaining Limitations

- Low-amplitude non-zero background hum (e.g., 60 Hz AC hum) sent directly to Groq `whisper-large-v3` can still return `"Thank you."` (`296 ms`); browser recordings rely on the frontend float-RMS silence gate (`0.0015`) to avoid uploading silent/hum-only captures.
- Real Indian-English human speech accuracy on physical microphones (especially **boAt Airdopes Flex 454**) remains **PENDING** user confirmation.
