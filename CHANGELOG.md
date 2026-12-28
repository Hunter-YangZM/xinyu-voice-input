# Changelog

## v0.1.12 (2026-12-28)

- Punctuation for the black final text is now taken from the SenseVoice preview (difflib character alignment, punctuation marks moved onto the FireRed text); falls back to ct-transformer when alignment coverage < 60%
- Fixes ct-transformer mis-splits such as 「写进什么水位？校验模块」 → 「写进什么水位校验模块，」

## v0.1.11 (2026-12-28)

- Final pass speed-up: FireRed per-block decode now runs in parallel (4 threads, same recognizer, one stream per block) — 158 s / 7 blocks: 16.1 s → 10.5 s; output verified byte-identical to the serial version
- No model / parameter / VAD changes (accuracy unchanged)

## v0.1.10 (2026-12-26)

- Language → best-model routing: `en / ja / ko` use **Whisper turbo (int8)** (`models\whisper-turbo\`), which outputs proper casing, English punctuation and number formats (`5.6`, `3:30`, `24.04`); `zh` keeps SenseVoice preview + FireRed final + ct-transformer punctuation; `auto` keeps SenseVoice auto-detect block routing
- Whisper turbo text is final as-is (no FireRed, no ct-transformer pass)
- English packages default `language: en`; English test set (5 TTS sentences) 5/5 exact with Whisper turbo
- All four release packages (GPU/CPU × 中文/英文) now ship `models\whisper-turbo\`

## v0.1.8 (2026-12-26)

**Final pass (black text) reworked**
- Final pass = FireRedASR-large (zh/en) + ct-transformer punctuation (`models\firered`, `models\punct`) — restored (v0.1.5)
- Preview-term protection `_protect_terms`: if preview (grey) already shows a dictionary-correct term / Arabic digits and the final pass changed it, the preview form wins (v0.1.5, digits v0.1.6)
- Per-block language routing: SenseVoice language tags per VAD block — zh/en blocks → FireRed; ja/ko/yue or any block containing kana/hangul → keep SenseVoice text (v0.1.7/v0.1.8)
- Arabic numerals from the preview survive (`5.6` stays `5.6`, not FireRed's Chinese numerals)
- Dictionary rule added: `云凌 → 雲翎` (FireRed mis-spelling)

## v0.1.4 (2026-12-23)

**Speech recognition**
- Language selector (zh / en / auto / ja / ko / yue) in the top bar; switching rebuilds the recognizer in the background
- Silence gate (rms < 0.01 → "no speech") to stop hallucinated words on silent recordings
- Save-recording switch (`录音\rec_*.wav`) for collecting your own samples
- Long-recording chunking simplified: merge speech segments up to 20 s only (no automatic paragraph newlines any more)

**Window / UI**
- Main window is now a regular window with the system title bar removed via Win32 (`WS_EX_APPWINDOW`): clicking the taskbar button truly minimizes/restores (no proxy window)
- Resizing via Win32 `SetWindowPos` — dragging a top/left edge moves that edge (no longer the opposite side); edge-resize hit zone widened to 9 px
- Removed the blue accent bar on the left of the transcription panel (symmetric borders)
- Language dropdown switched to the native Tk menu (closes reliably)
- Ctrl+Alt+A global screenshot (region select → clipboard + `截图\*.png`)
- VirtualKeyboard-free drag/move fixes (title bar drag uses absolute screen coordinates)

## v0.1.3 (2026-12-20)

**Speech recognition**
- Offline recognition with SenseVoice-Small full-precision fp32 (sherpa-onnx); GPU (CUDA) and CPU builds
- Long recordings: Silero VAD splits audio into speech segments (≤20 s per chunk, the official default); silence is skipped
- VRAM recycling: the recognizer is released and rebuilt after every round, so memory returns to the initial footprint and never creeps up
- Live grey-text preview (auto-scrolls to the newest line); system loopback ("内录") recording support

**Text area / corrections**
- Dictionary corrections: any characters allowed — punctuation, single characters, any length; adding a rule updates matching text in the editor
- "Select-edit-to-dictionary": select a wrong word, type the correction, pause ~1.8 s → get asked "change all N more / add to dictionary?"
- Drag selected text to move it; right-click menu (cut / copy / paste / select all / clear); middle-click paste
- Auto-copy to clipboard (can be disabled, stays disabled); conversation records (new / send / reopen / paging); draft protection

**UI**
- Clean business-style interface; collapsible sidebar; drag-to-resize / F11 maximise; always-visible taskbar icon
- Top notice bar (server announcements); "意见与建议" feedback form (optional images / videos)

## v0.1.0 (2026-12-15)

- First version: business-style UI wired to real recognition / copy / dictionary features (previously a design prototype).
