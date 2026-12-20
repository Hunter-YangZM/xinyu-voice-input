# Xinyu Voice Input — User Guide (English)

A local, offline speech-to-text tool for Windows 64-bit: speak, get text, auto-copied to the clipboard.
No internet, no fees, no time limit.

> Note: the app interface is in Chinese. Menu labels below are given as `Chinese` (English meaning).

## Quick start

1. Double-click **`语音录入.bat`** (extract both zips, program + model, into the same folder first).
2. Click **「● 开始说话」** (Start speaking) or press **Ctrl+Space** → speak (grey live preview appears) → press again to stop.
3. The final black text appears and is **auto-copied to the clipboard** → press **Ctrl+V** wherever you want it.

## Controls

- **Microphone dropdown** (top of the left sidebar): choose the input device (default = system default mic). Includes "内录：系统声音（立体声混音）" for recording what the computer plays.
- **＋ 新建对话** (New conversation): start a fresh conversation; the previous one is saved first.
- **发送** (Send): save the current text as one conversation record (stored in `对话记录.json`).
- **Automatic copy to clipboard**: copies the full text 3 seconds after recognition / edits (overwrites the clipboard, no accumulation). Toggle the checkbox; once unchecked it stays unchecked.
- **A− / A+**: font size.
- **词库** (Dictionary): correction list (wrong spelling → right spelling). Add / delete entries. When you add a rule, the matching words already in the text are updated too.
- **选中改字入词库** (select-edit-to-dictionary): select a wrong word in the text and type the correction; after you stop typing for about 1.8 seconds the app asks:
  - "还有 N 处同样的「A」，一起改成「B」？" → [全部改] change all / [不用] no
  - or "记入词库：「A」→「B」？" → [记入词库] add to dictionary / [不用] no
- **Drag selected text** to move it to another position.
- **Right-click menu**: Cut / Copy / Paste / Select all / Clear. **Middle mouse button** (wheel click) pastes directly at the click position.
- **意见与建议** (Feedback): write feedback, optionally attach images/videos and contact info.
- Window: drag edges to resize, F11 to maximise, sidebar ≡ to collapse, title-bar minimise / maximise / close. Version shown bottom-right.

## Conversation records (left sidebar)

- **＋ 新建对话**: opens a new conversation (clears the text box; the previous one is auto-saved if it had content).
- **发送**: saves the text box content as one record in `对话记录.json`.
- The list shows title (first 14 chars), time, length; click an entry to reopen / keep editing, then 发送 updates that record; ▲ ▼ page through records (8 per page).
- **Draft protection**: unsent text is auto-saved to `草稿.txt`, so an accidental close does not lose it.

## Technical notes

- Model: Alibaba DAMO Academy **SenseVoice-Small** (full-precision fp32, ONNX, ~937 MB).
- **GPU build**: CUDA inference (needs an NVIDIA GPU); if CUDA is unavailable it falls back to CPU automatically.
- **Self-contained**: bundles Python 3.12 runtime + dependencies + model; the whole folder can be moved anywhere.
- Long recordings are split with Silero VAD (speech segments ≤ 20 s); memory is reclaimed after each round.
- Bundle contents: `models\` (model.onnx, tokens.txt, silero_vad.onnx), `python\` (runtime), `词库_纠错.json` (dictionary), `设置.json` (settings), `语音录入.py`, `语音录入.bat`, `使用说明.md`, `LICENSE`, `THIRD-PARTY.md`.

## Folder layout

| File / folder | Purpose |
|---|---|
| `语音录入.bat` | Launcher |
| `语音录入.py` | Main program |
| `python\` | Bundled Python 3.12 runtime and dependencies |
| `models\` | model.onnx + tokens.txt + silero_vad.onnx |
| `词库_纠错.json` | Correction dictionary (18 seed entries) |
| `对话记录.json` | Conversation records (created after pressing 发送) |
| `设置.json` | Settings (font size, auto-copy …) |
| `使用说明.md` | Chinese user guide |
| `LICENSE` | MIT license |

License: MIT License, Copyright (c) 2026 Hunter-YangZM. Redistribution must keep the LICENSE file and copyright notice (see `LICENSE` / `THIRD-PARTY.md` in the repository).
