# Changelog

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
