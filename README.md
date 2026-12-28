# Xinyu Voice Input

> A local, offline, large-canvas speech dictation **drafting desk** — speak it, tidy it up here, then send it out.

A Windows desktop utility (64-bit) that turns speech into text. Offline, free, no time limits; text is auto-copied to your clipboard.
Recognition engine: Alibaba DAMO Academy **SenseVoice-Small** (full-precision fp32, ONNX, via sherpa-onnx), running locally — CUDA GPU if you have an NVIDIA card, otherwise it falls back to CPU.
The app UI is in Chinese (it is a Chinese-language dictation tool).

- Current version: **v0.1.10**
- Platform: Windows 10/11 64-bit
- Download: see **Releases** (v0.1.10, GPU Chinese build). Five zips – extract **all of them into the same folder** (they merge into `语音录入_GPU_中文\`), then double-click `语音录入.bat`:
  `xinyu-voice-input_v0.1.10_gpu-zh_program.zip` (program + Python runtime) · `..._model-sensevoice.zip` · `..._model-firered.zip` · `..._model-punct.zip` · `..._model-whisper-turbo.zip`
  Self-contained: bundles the Python runtime and the models — nothing to install.
- Optional final-pass module (source, v0.1.8+): `models\firered\` (FireRedASR-large zh/en) + `models\punct\model.onnx` (ct-transformer punctuation). Grey preview and black final text both pass the dictionary; final text runs per-block language routing (zh/en blocks → FireRed, ja/ko/mixed blocks → SenseVoice), digit protection, and preview-term protection (`_protect_terms`).

---

## Why this tool exists (the problem it solves)

**1. AI assistants and AI tools have tiny input boxes — they can't hold what you actually want to say.**
Writing requirements, long prompts or a pile of ideas? Most chat boxes are a narrow strip: long text gets cut off, you scroll back and forth, and it's cramped. This tool *is* the big scratchpad: the window can be dragged much larger or full-screened, so hundreds or thousands of characters are laid out in front of you — for writing, for long prompts to AI assistants, for dumping many thoughts.

**2. People think out loud — and thinking-out-loud is messy. It needs a place to be tidied.**
Even if an AI assistant can listen to streaming speech and understand it accurately, one fact does not change: **speech produced while thinking is never a clean, error-free final draft** (the "one-take flawless" style you hear in videos is rehearsed and carefully worded).
So the real workflow is: **speak (transcribe) → tidy it up here → then send it out.** This tool is that "tidy-up place": dictionary corrections, select-edit-to-dictionary, drag-to-reorder text, copy/paste.

**3. Typing is slow, ideas are many — and nothing may get lost if interrupted.**
Long dictation is far faster than typing; and if you get interrupted or close the window mid-way, your text is still there (auto-saved draft + conversation records).

**4. Low resource usage.**
Runs fully locally — no cloud APIs. Model is loaded once; long recordings are split into speech segments automatically and VRAM does not creep up over time (the recognizer is recycled after every round); without an NVIDIA GPU it falls back to CPU.

## When to use it

- Writing **long requirements / long lists of questions** to an AI assistant (chat, coding, copywriting)
- Articles, drafts, ideas — **large-volume text input**
- Think-as-you-speak: ramble first, then **edit the text afterwards**
- Transcribing audio playing on your computer (system loopback / stereo-mix recording)

## Features

### Speech recognition
- Click "● 开始说话" (Start speaking) or press **Ctrl+Space** to record; press again to stop — the final text appears immediately
- Live **grey-text preview** while speaking (auto-scrolls when it reaches the bottom of the box); turns into final black text on stop
- **Language selector** (top bar): 中文 / English / 自动 / 日本語 / 한국어 / 粤语 — tells the same SenseVoice model which language to decode
- **Silence gate**: near-silent recordings are rejected as "没听清" instead of hallucinating text
- **Save-recording switch** (top bar): when on, each recording is saved as `录音\rec_YYYYmmdd_HHMMSS.wav`
- **Ctrl+Alt+A region screenshot** (global hotkey): drag a rectangle to copy to clipboard (CF_DIB) and save `截图\Screenshot_*.png`
- Offline local inference: SenseVoice-Small (fp32). Measured on an RTX 5060 Ti: 7.4 s of audio ≈ 50 ms (GPU), ≈ 440 ms (CPU)
- Long recordings handled automatically: Silero VAD splits audio into speech segments (≤20 s per chunk, the official default); silence is not fed to the model; **memory stays flat no matter how long you dictate** (recognizer is recycled after every round)
- Microphone selector in the top bar; also supports "内录" (system loopback / stereo mix) to transcribe what your computer plays
- No NVIDIA GPU? Falls back to CPU automatically

### Text area (large-canvas editing / tidying)
- Large display area: drag window edges to resize (8 directions), F11 to maximise; minimum 700×500
- Preview auto-scrolls to keep the newest line visible
- Auto-copy to clipboard (on by default, can be switched off; once off it stays off; copies 3 s after you stop editing)
- **Conversation records** (left sidebar): "＋ 新建对话" (new), "发送" (save as a record), click a record to reopen/edit, page up/down; stored in `对话记录.json` next to the program
- **Draft protection**: unsent text is auto-saved to a draft, so an accidental close doesn't lose it
- **Dictionary corrections** (wrong spelling → right spelling): add/remove manually; any characters allowed — punctuation, single characters, any length; when a rule is added the matching words in the current text are updated too
- **Select-edit-to-dictionary**: **select** a wrong word in the text and type the correction, then stop typing for ~1.8 s; a prompt appears:
  - more occurrences → "还有 N 处同样的「A」，一起改成「B」？[全部改][不用]" (change all / no)
  - no duplicates → "记入词库：「A」→「B」？[记入词库][不用]" (add to dictionary / no)
  - confirm → text updated and rule stored; "不用" → nothing changes
  - only selection edits trigger this — normal typing is never interrupted
- **Drag selected text to move it** (press inside the selection, drag to the target, release)
- Right-click menu (Cut / Copy / Paste / Select all / Clear); **middle mouse button (wheel click) pastes** directly
- Font size A− / A+; "复制全部" (copy all), "清空" (clear); character count

### Window / UI
- Clean business-style interface; sidebar collapsible (≡ button)
- Custom title bar: minimise / maximise / close; always has a taskbar icon (also after restoring from minimise)
- Blue scan-line animation on top; top **notice bar** (fetches announcements, click to read all)

### Misc
- "意见与建议" (Feedback) button: send feedback with optional images / videos and optional contact info
- Version shown in the bottom-right corner

## How to use

1. Download both zips from Releases (program + model) and **extract them into the same folder** (any path; fully portable)
2. Double-click `语音录入.bat` (GPU build needs an NVIDIA GPU; first launch takes a few seconds to load the model)
3. Press **Ctrl+Space** or click "● 开始说话" → speak → press again to stop
4. Text is auto-copied — Ctrl+V anywhere. Want to fix something? select and edit. Want to keep it? press "发送" to store a record

See [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) for more.

## Package layout

```
语音录入.bat      launcher (%~dp0python\pythonw.exe "%~dp0语音录入.py")
语音录入.py       main program (single file, tkinter)
python\           bundled Python 3.12 runtime + deps (GPU build includes NVIDIA CUDA libraries)
models\           model.onnx (SenseVoice-Small fp32, ~937 MB) + tokens.txt + silero_vad.onnx
词库_纠错.json     correction dictionary
设置.json         settings (font size, auto-copy …)
使用说明.md       user guide (Chinese)
LICENSE           MIT license
THIRD-PARTY.md    third-party licences
```

## Repository contents

| Path | Description |
|---|---|
| `src/语音录入.py` | Main program source (single-file tkinter, ~2700 lines) |
| `src/启动模板.bat` | Launcher template used when building packages |
| `src/词库_纠错_种子.json` | 18 seed dictionary entries |
| `src/语音录入.ico` | Application icon |
| `docs/USER_GUIDE.md` | User guide (English) |
| `CHANGELOG.md` | Version history |

## Versions

- v0.1.8 (current source)
- v0.1.4 (latest Release assets)
- v0.1.3

See [CHANGELOG.md](CHANGELOG.md) for history.

## License

**MIT License** — see [LICENSE](LICENSE).

In short:
- You may use, copy, modify, merge, publish, distribute and even sell it, free of charge;
- **You must keep the copyright and license notice**: `Copyright (c) 2026 Hunter-YangZM` must not be removed or replaced with someone else's name — attribution: **Xinyu Voice Input — Hunter-YangZM**;
- Provided "as is", without warranty of any kind.

Third-party components bundled in the package (sherpa-onnx, SenseVoice model, Silero VAD, Python, …) keep their own licenses — see [THIRD-PARTY.md](THIRD-PARTY.md).

## Feedback

Open an Issue here, or use the "意见与建议" button inside the app.
