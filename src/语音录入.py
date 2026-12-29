# -*- coding: utf-8 -*-
# 心屿·语音录入 (Xinyu Voice Input) — 本地离线语音转文字
# Copyright (c) 2026 Hunter-YangZM — MIT License（见 LICENSE：再分发必须保留版权声明与署名）
"""
语音录入 · 时尚商务风（tkinter 自绘界面）
================================================
界面取自 design/时尚商务风/语音录入（时尚商务风）_tkinter.py（元宝设计），
接回真功能：本地 SenseVoice-Small（全精度 fp32，sherpa-onnx，优先显卡 cuda）
- 点「● 开始说话」或 Ctrl+空格：录音（说话时灰字实时预览）
- 再按一次：整段识别出黑字定稿 -> 自动复制到剪贴板
- 词库：错的写法 -> 对的写法（手动加/删；标点不纠，交给模型）
- A-/A+ 字号；自动复制；拖动顶部标题栏移动窗口；右上 −/× 窗口按钮
"""
import os
import sys
import time
import base64
import threading
import queue
import traceback
import json
import re
import math
import random
import urllib.request

import numpy as np
import tkinter as tk
import tkinter.font as tkfont
import tkinter.messagebox as messagebox
try:
    from PIL import Image as _PILImage, ImageDraw as _PILDraw, ImageFilter as _PILFilter
    from PIL import ImageTk as _PILImageTk
    _HAS_PIL = True
except Exception:
    _HAS_PIL = False

# 显卡加速：把 pip 装的 nvidia-* 运行库 DLL 目录加进搜索路径（缺了会退回 CPU）
try:
    import sysconfig as _sc
    _sp = _sc.get_paths().get("purelib") or ""
    for _sub in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc", "cufft", "nvjitlink"):
        _p = os.path.join(_sp, "nvidia", _sub, "bin")
        if os.path.isdir(_p):
            try:
                os.add_dll_directory(_p)
            except Exception:
                pass
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IS_EN_PKG = ("英文" in BASE_DIR)   # 英文版包：en 块不喂 FireRed（它会把英语全大写/数字变单词/用中文标点）
MODEL_DIR = os.path.join(BASE_DIR, "models")
MODEL_INT8 = os.path.join(MODEL_DIR, "model.int8.onnx")
MODEL_FP32 = os.path.join(MODEL_DIR, "model.onnx")
MODEL = MODEL_FP32 if os.path.isfile(MODEL_FP32) else MODEL_INT8   # 全精度 fp32 优先（准度第一）
TOKENS = os.path.join(MODEL_DIR, "tokens.txt")
SETTINGS_PATH = os.path.join(BASE_DIR, "设置.json")
DICT_PATH = os.path.join(BASE_DIR, "词库_纠错.json")
CONVOS_PATH = os.path.join(BASE_DIR, "对话记录.json")   # 对话记录（发送时落盘）
DRAFT_PATH = os.path.join(BASE_DIR, "草稿.txt")         # 当前输入框自动保存的草稿（意外中断保护）
AUTO_DICT_PATH = os.path.join(BASE_DIR, "词库_自动记住.json")   # 「改一次就记住」的流水（时间/改前/改后）
VERSION = "0.1.22"
SR = 16000
LANG_OPTIONS = [("zh", "中文"), ("en", "English"), ("auto", "自动"), ("ja", "日本語"), ("ko", "한국어"), ("yue", "粤语")]
_LANG_CODE = "zh"

# 消息/意见反馈服务（公告 + 意见与建议）：
#   地址不写进公开源码/仓库 —— 打包时构建脚本把地址混淆后写进下面 _VI_B64（发布包里没有明文地址）；
#   本机开发也可以放同目录「服务器.json」（{"base": "..."}，不进 git）。两者都没有就不联网。
_VI_B64 = ""


def _vi_dec(s):
    try:
        return bytes(b ^ 0x5A for b in base64.b64decode(s)).decode("utf-8").strip().rstrip("/")
    except Exception:
        return ""


def _load_vi_base():
    try:
        with open(os.path.join(BASE_DIR, "服务器.json"), encoding="utf-8") as f:
            v = str(json.load(f).get("base") or "").strip().rstrip("/")
            if v:
                return v
    except Exception:
        pass
    return _vi_dec(_VI_B64)


VI_BASE = _load_vi_base()
NOTIFY_URL = (VI_BASE + "/notify") if VI_BASE else ""
FEEDBACK_URL = (VI_BASE + "/feedback") if VI_BASE else ""
NOTIFY_DEFAULT = "完全本地运行 —— 用着顺手？想要新功能 / 有建议，点左下角「意见与建议」告诉我们，也许下个版本就有 ~"


def _http_json(url, payload=None, timeout=4):
    data = None
    headers = {"User-Agent": "voiceinput/0.1.4"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------- 截屏（Ctrl+Alt+A，QQ 那种框选截图） ----------------
def _grab_screen_bgra():
    """整屏抓图：返回 numpy (h, w, 4) BGRA（top-down）"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    w = int(user32.GetSystemMetrics(0))
    h = int(user32.GetSystemMetrics(1))
    hdc = user32.GetDC(0)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, bmp)
    SRCCOPY = 0x00CC0020
    gdi32.BitBlt(memdc, 0, 0, w, h, hdc, 0, 0, SRCCOPY)

    class BMIH(ctypes.Structure):
        _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG),
                    ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                    ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                    ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                    ('biClrImportant', wintypes.DWORD)]

    bmi = BMIH()
    bmi.biSize = ctypes.sizeof(BMIH)
    bmi.biWidth = w
    bmi.biHeight = -h          # 负数 = top-down 行序
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0      # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    try:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(0, hdc)
    except Exception:
        pass
    arr = np.frombuffer(buf.raw, dtype=np.uint8).reshape(h, w, 4).copy()
    return arr


def _png_bytes(arr):
    """BGRA(或 RGB) 数组 → PNG 字节"""
    import zlib
    import struct
    h, w = int(arr.shape[0]), int(arr.shape[1])
    rgb = arr[:, :, [2, 1, 0]] if arr.shape[2] >= 3 else arr
    rows = b''.join(b'\x00' + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data +
                struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))

    sig = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
    return (sig +
            chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(rows, 6)) +
            chunk(b'IEND', b''))


def _copy_bgra_to_clipboard(arr):
    """把截到的图放进剪贴板（CF_DIB，Ctrl+V 能粘出来）"""
    import ctypes
    import struct
    h, w = int(arr.shape[0]), int(arr.shape[1])
    bgra = arr
    if bgra.shape[2] == 3:
        bgra = np.dstack([bgra[:, :, ::-1], np.full((h, w, 1), 255, np.uint8)])
    pixels = bgra[::-1].tobytes()          # DIB 是 bottom-up
    header = struct.pack('<IiiHHIIiiII', 40, w, h, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    data = header + pixels
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    CF_DIB = 8
    opened = False
    for _ in range(20):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.05)
    if not opened:
        return False
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        if not hmem:
            return False
        p = kernel32.GlobalLock(hmem)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(hmem)
        user32.SetClipboardData(CF_DIB, hmem)
        return True
    except Exception:
        return False
    finally:
        try:
            user32.CloseClipboard()
        except Exception:
            pass

_rec = None
_rec_lock = threading.Lock()
_decode_lock = threading.Lock()

_PUNCT_RE = re.compile(r"[\s。，、！？!?,.\\-…~—;；:：\"'“”‘’()（）]+")
_PUNCT_SET = set("。，、！？!?,.;；:：…—~-·\"'“”‘’()（）【】[]{}<>《》\n\r\t 　")


def _has_punct(s):
    """含标点/空白 -> 这种规则不参与纠错（标点交给模型自己判断）"""
    return any(ch in _PUNCT_SET for ch in s)


# 内置种子词（没词库文件时用这些起底）
SEED_RULES = [
    ["欧卡", "Ollama"], ["欧拉玛", "Ollama"], ["欧拉马", "Ollama"],
    ["迪普西克", "DeepSeek"], ["迪普斯克", "DeepSeek"], ["底普西克", "DeepSeek"],
    ["克劳德", "Claude"], ["吉皮提", "GPT"], ["艾皮艾", "API"], ["吉皮优", "GPU"],
    ["托肯", "token"], ["赫密斯", "Hermes"], ["威斯珀", "Whisper"],
    ["吉特哈勃", "GitHub"], ["多克尔", "Docker"], ["林纳克斯", "Linux"],
    ["派森", "Python"], ["温豆斯", "Windows"],
]


# ---------------- 配置 / 词库 ----------------
def load_settings():
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(d):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def load_rules():
    try:
        with open(DICT_PATH, encoding="utf-8") as f:
            d = json.load(f)
        out = []
        for it in d.get("规则", []):
            if isinstance(it, (list, tuple)) and len(it) == 2 and it[0] and it[1]:
                a_, b_ = str(it[0]), str(it[1])
                if a_ == b_:
                    continue
                out.append([a_, b_])
        if int(d.get("种子版本", 0)) < 1:
            have = {tuple(x) for x in out}
            for s in SEED_RULES:
                if tuple(s) not in have:
                    out.append(list(s))
            save_rules(out)
        return out
    except Exception:
        return [list(x) for x in SEED_RULES]


def load_auto_dict():
    """「改一次就记住」的流水：返回 [{时间, 错, 对, 改了几处}, ...]"""
    try:
        with open(AUTO_DICT_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("记录", []) if isinstance(d, dict) else []
    except Exception:
        return []


def append_auto_dict(a, b, n=0):
    try:
        log = load_auto_dict()
        log.append({"时间": time.strftime("%Y-%m-%d %H:%M:%S"), "错": a, "对": b, "改": int(n)})
        if len(log) > 500:
            log = log[-500:]
        with open(AUTO_DICT_PATH, "w", encoding="utf-8") as f:
            json.dump({"记录": log}, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def save_rules(rules):
    try:
        with open(DICT_PATH, "w", encoding="utf-8") as f:
            json.dump({"说明": "每条规则 [错的写法, 对的写法]；任意字符都行（含标点/数字/单字）。",
                       "种子版本": 1, "规则": rules}, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def load_convos():
    """读对话记录：返回 (对话列表, 当前对话 id)"""
    try:
        with open(CONVOS_PATH, encoding="utf-8") as f:
            d = json.load(f)
        convs = []
        for c in d.get("对话", []):
            if isinstance(c, dict) and c.get("id") is not None and c.get("内容") is not None:
                convs.append({"id": int(c.get("id")), "标题": str(c.get("标题") or ""),
                              "时间": str(c.get("时间") or ""), "内容": str(c.get("内容") or "")})
        cur = d.get("当前")
        try:
            cur = int(cur) if cur is not None else None
        except Exception:
            cur = None
        return convs, cur
    except Exception:
        return [], None


def save_convos(convos, cur_id):
    try:
        with open(CONVOS_PATH, "w", encoding="utf-8") as f:
            json.dump({"当前": cur_id, "对话": convos}, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def apply_corrections(text, rules):
    """按词库把错的写法换成对的写法（长的规则优先）"""
    if not text or not rules:
        return text
    for a, b in sorted(rules, key=lambda x: -len(x[0])):
        if a and a in text:
            text = text.replace(a, b)
    return text


def _squash(s):
    """去掉标点/空白，返回 (纯文字串, 每个字在原文里的下标)。数字里的小数点（5.6）要留着"""
    out = []
    idx = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch not in _PUNCT_SET:
            out.append(ch)
            idx.append(i)
        elif ch in ".．" and 0 < i < n - 1 and s[i - 1].isdigit() and s[i + 1].isdigit():
            out.append('.')
            idx.append(i)
    return ''.join(out), idx


def _protect_terms(final, preview, rules):
    """定稿保护：预览（灰字）里已经是词库『正确词』/阿拉伯数字，定稿却被改坏的 → 按预览改回来。
    （FireRed 定稿的错法可能和 SenseVoice 不同；只要灰字曾给出词库里的正确写法、或数字写法，就保留它）"""
    try:
        if not final or not preview or not rules:
            return final
        canon = {str(b) for a, b in rules if b and str(b) != str(a)}
        P, _ = _squash(preview)
        F, fidx = _squash(final)
        if not P or not F or P == F:
            return final
        import difflib
        ops = [op for op in difflib.SequenceMatcher(None, P, F).get_opcodes() if op[0] != 'equal']
        out = final
        for tag, i1, i2, j1, j2 in reversed(ops):
            pblk = P[i1:i2]
            if not pblk or (pblk not in canon and not any(ch.isdigit() for ch in pblk)):
                continue
            if j1 >= j2:
                continue                      # 定稿在这是“少字”，不在这里补
            a0, a1 = fidx[j1], fidx[j2 - 1] + 1
            out = out[:a0] + pblk + out[a1:]
        return out
    except Exception:
        return final


# ---------------- 识别 ----------------
CUDA_CONF = os.path.join(BASE_DIR, "cuda.conf")   # 显卡显存池策略：只按需扩、不翻倍扩
CHUNK_SEC = 20.0    # 单次喂给模型的最长音频（秒）= sherpa-onnx 官方 silero-VAD 默认 max_speech_duration
VAD_MODEL = os.path.join(MODEL_DIR, "silero_vad.onnx")
# ---------- 定稿通道：FireRedASR-large(中英大模型) + ct-transformer 标点恢复 ----------
# 文件：models\firered\{encoder.int8.onnx,decoder.int8.onnx,tokens.txt}、models\punct\model.onnx
# 没这些文件（或加载失败）→ 自动退回 SenseVoice 的 transcribe()
FINAL_DIR = os.path.join(MODEL_DIR, "firered")
FINAL_PUNCT = os.path.join(MODEL_DIR, "punct", "model.onnx")
_FINAL_ON = True
_rec_fr = None
_rec_fr_lock = threading.Lock()
_punct = None
_punct_lock = threading.Lock()

# ---------- 英文 / 日文 / 韩文：Whisper turbo（多语种；自带大小写、标点、数字写法）------------
# models\whisper-turbo\{encoder.int8.onnx, decoder.int8.onnx, tokens.txt}；没文件/失败 → 退回 SenseVoice
WHISPER_DIR = os.path.join(MODEL_DIR, "whisper-turbo")
WHISPER_LANGS = ("en", "ja", "ko")
_rec_wh = None
_rec_wh_key = ""
_rec_wh_lock = threading.Lock()


def _get_whisper(lang):
    """Whisper turbo 识别器（按语种建、懒加载）→ 对象 或 None（没模型文件/加载失败）"""
    global _rec_wh, _rec_wh_key
    enc = os.path.join(WHISPER_DIR, "encoder.int8.onnx")
    dec = os.path.join(WHISPER_DIR, "decoder.int8.onnx")
    tok = os.path.join(WHISPER_DIR, "tokens.txt")
    if not (os.path.isfile(enc) and os.path.isfile(dec) and os.path.isfile(tok)):
        return None
    try:
        import sherpa_onnx
        with _rec_wh_lock:
            if _rec_wh is None or _rec_wh_key != lang:
                kw = dict(encoder=enc, decoder=dec, tokens=tok, num_threads=4,
                          language=lang, task="transcribe")
                # 固定 CPU：Whisper int8 在 CUDA 上实测偶发把 "5.6" 解成乱码（WUIANLIU），
                # CPU 输出稳定正确且只要 ~1.5s（比 FireRed 还快），不值得赌 CUDA 的 int8 抖动
                _rec_wh = sherpa_onnx.OfflineRecognizer.from_whisper(provider="cpu", **kw)
                _rec_wh_key = lang
            return _rec_wh
    except Exception:
        return None


def _cuda_provider():
    """显卡 provider 串：带 arena_extend_strategy=kSameAsRequested 配置（默认翻倍扩→跳 1G 级）；
    配置文件写不出来就退回纯 cuda（配置路径不存在时 sherpa 会直接退出，所以先确保文件在）"""
    try:
        if not os.path.isfile(CUDA_CONF):
            with open(CUDA_CONF, "w", encoding="utf-8") as f:
                f.write("arena_extend_strategy=kSameAsRequested\n")
        if os.path.isfile(CUDA_CONF):
            return "cuda:" + CUDA_CONF
    except Exception:
        pass
    return "cuda"


def get_recognizer():
    """懒加载识别器（厂家默认参数）——优先显卡 cuda，不行自动退回 CPU"""
    global _rec
    with _rec_lock:
        if _rec is None:
            import sherpa_onnx
            kw = dict(model=MODEL, tokens=TOKENS, num_threads=4, use_itn=True, language=_LANG_CODE)
            try:
                _rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(provider=_cuda_provider(), **kw)
            except Exception:
                _rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(provider="cpu", **kw)
        return _rec


def set_language_code(code, rebuild=True):
    """换识别语言（zh / en / auto / ja / ko / yue）；rebuild=True 时销毁并重建识别器让新语言生效"""
    global _LANG_CODE, _rec, _rec_wh, _rec_wh_key
    if not any(code == c for c, _ in LANG_OPTIONS):
        code = "zh"
    if code == _LANG_CODE:
        return
    _LANG_CODE = code
    if rebuild:
        with _decode_lock:
            _rec = None
            _rec_wh = None
            _rec_wh_key = ""
            try:
                import gc
                gc.collect()
                gc.collect()
            except Exception:
                pass
            try:
                if _LANG_CODE in WHISPER_LANGS:
                    _get_whisper(_LANG_CODE)
                else:
                    get_recognizer()
            except Exception:
                pass


PARA_GAP = 1.5   # 语音段之间停顿 ≥ 这个（秒）→ 文本里另起一段（换行）


def _vad_ranges(audio, sr, max_sec=CHUNK_SEC, para_gap=PARA_GAP):
    """VAD 按语音段/停顿切长音频：相邻语音段归并成 ≤max_sec 的块；遇到长停顿(≥para_gap)另起段。
    返回 [(start, end, new_para_before), ...]；VAD 跑通但没检出语音 → []；VAD 异常 → None"""
    try:
        import sherpa_onnx
        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = VAD_MODEL
        cfg.silero_vad.threshold = 0.5
        cfg.silero_vad.min_silence_duration = 0.25
        cfg.silero_vad.min_speech_duration = 0.25
        cfg.silero_vad.max_speech_duration = float(max_sec)
        cfg.silero_vad.window_size = 512
        vad = sherpa_onnx.VoiceActivityDetector(
            cfg, buffer_size_in_seconds=max(30.0, len(audio) / float(sr) + 5.0))
        segs = []
        step = max(1, int(0.1 * sr))
        for i in range(0, len(audio), step):
            vad.accept_waveform(audio[i:i + step])
            while not vad.empty():
                seg = vad.front
                segs.append((int(seg.start), int(seg.start) + len(seg.samples)))
                vad.pop()
        vad.flush()
        while not vad.empty():
            seg = vad.front
            segs.append((int(seg.start), int(seg.start) + len(seg.samples)))
            vad.pop()
        if not segs:
            return []          # VAD 跑通了但没检出一句语音 → 不硬切去猜（上层返回空 = 没听清）
        m = int(max_sec * sr)
        out = []
        st, en = segs[0]
        for s2, e2 in segs[1:]:
            if e2 - st <= m:
                en = e2
            else:
                out.append((st, en, False))
                st, en = s2, e2
        out.append((st, en, False))
        out = [(s, e, p) for s, e, p in out if e > s]
        return out
    except Exception:
        return None


def _vad_blocks(audio, sr, max_sec=CHUNK_SEC):
    """兼容旧调用：只要 VAD 切出来的音频块"""
    rr = _vad_ranges(audio, sr, max_sec)
    if rr is None:
        return None
    return [audio[s:e] for s, e, _ in rr]


def _split_audio(audio, sr, max_sec=CHUNK_SEC):
    """切段（每段 ≤ max_sec）：优先 VAD 按停顿切；没有 VAD 时退回在区间最安静处硬切"""
    n = len(audio)
    m = int(max_sec * sr)
    if n <= m or m <= 0:
        return [audio]
    b = _vad_blocks(audio, sr, max_sec)
    if b is not None:
        return b
    segs = []
    i = 0
    k = max(1, int(0.02 * sr))
    while n - i > m:
        lo, hi = i + int(m * 0.6), i + m
        e = np.convolve(np.abs(audio[lo:hi]), np.ones(k) / k, mode='same')
        cut = lo + int(np.argmin(e))
        if cut <= i:
            cut = hi
        segs.append(audio[i:cut])
        i = cut
    if i < n:
        segs.append(audio[i:])
    return segs


def _audio_blocks(audio, sr):
    """切成喂模型的块 → [(start, end, para)]：长音频用 VAD 分段（没有 VAD 就按时长切）"""
    n = len(audio)
    m = int(CHUNK_SEC * sr)
    if n > m and m > 0:
        rr = _vad_ranges(audio, sr)
        if rr is not None:
            return [(int(s), int(e), p) for s, e, p in rr]
        out = []
        pos = 0
        for seg in _split_audio(audio, sr):
            out.append((pos, pos + len(seg), False))
            pos += len(seg)
        return out
    return [(0, n, False)]


def _transcribe_sv(audio, sr):
    """SenseVoice 识别 → (全文, 首块语种码, 块列表)。
    块列表 = [(start, end, 文本, 语种码, para)]；语种码来自模型自带的 lang 标签（如 '<|zh|>' → 'zh'）。
    调用方按块语种决定定稿走哪条路（中/英块 → FireRed；其它语种块 → 保留 SenseVoice 文本）。"""
    with _decode_lock:
        wh = _get_whisper(_LANG_CODE) if _LANG_CODE in WHISPER_LANGS else None
        rec = get_recognizer() if wh is None else None
        blocks = []
        for s, e, para in _audio_blocks(audio, sr):
            if e <= s:
                continue
            seg = audio[s:e]
            stream = (wh or rec).create_stream()
            stream.accept_waveform(sr, np.asarray(seg, dtype=np.float32))
            (wh or rec).decode_stream(stream)
            t = stream.result.text.strip()
            if not t:
                continue
            if wh is not None:
                lg = _LANG_CODE
            else:
                try:
                    lg = str(getattr(stream.result, "lang", "") or "").strip("<|> ").lower()
                except Exception:
                    lg = ""
            blocks.append((s, e, t, lg, para))
        # 拼接：接着后面写（不自动换行）；英文块粘一起就补空格；中文不加
        out = ''
        for _, _, t, _, _ in blocks:
            if out and out[-1].isascii() and out[-1].isalnum() and t[0].isascii() and t[0].isalnum():
                out += ' '
            out += t
        lang0 = blocks[0][3] if blocks else ''
        return out, lang0, blocks


def transcribe(audio, sr):
    """兼容旧调用：只要文本"""
    return _transcribe_sv(audio, sr)[0]


def recycle_recognizer():
    """一轮说完：把识别器连同显卡显存池一起放掉、再重建 → 回到刚启动时的占用
    （onnxruntime 的 CUDA 显存池只涨不收，只有销毁 session 才放得掉）"""
    global _rec
    with _decode_lock:
        try:
            _rec = None
            import gc
            gc.collect()
            gc.collect()
            get_recognizer()
        except Exception:
            pass


def _get_punct():
    """标点恢复模型（ct-transformer zh-en）；没有/失败 → None"""
    global _punct
    if _punct is not None:
        return _punct
    try:
        if not os.path.isfile(FINAL_PUNCT):
            return None
        import sherpa_onnx
        with _punct_lock:
            if _punct is None:
                cfg = sherpa_onnx.OfflinePunctuationConfig()
                cfg.model.ct_transformer = FINAL_PUNCT
                cfg.model.num_threads = 4
                cfg.model.provider = "cpu"
                _punct = sherpa_onnx.OfflinePunctuation(cfg)
        return _punct
    except Exception:
        return None


def _get_fr():
    """FireRedASR-large(中英) 识别器（懒加载）→ 对象 或 None（没模型文件）"""
    global _rec_fr
    if not _FINAL_ON:
        return None
    enc = os.path.join(FINAL_DIR, "encoder.int8.onnx")
    dec = os.path.join(FINAL_DIR, "decoder.int8.onnx")
    tok = os.path.join(FINAL_DIR, "tokens.txt")
    if not (os.path.isfile(enc) and os.path.isfile(dec) and os.path.isfile(tok)):
        return None
    try:
        import sherpa_onnx
        with _rec_fr_lock:
            if _rec_fr is None:
                try:
                    _rec_fr = sherpa_onnx.OfflineRecognizer.from_fire_red_asr(
                        encoder=enc, decoder=dec, tokens=tok, num_threads=4,
                        provider=_cuda_provider())
                except Exception:
                    _rec_fr = sherpa_onnx.OfflineRecognizer.from_fire_red_asr(
                        encoder=enc, decoder=dec, tokens=tok, num_threads=4, provider="cpu")
            return _rec_fr
    except Exception:
        return None


def _decode_fr(fr, seg, sr):
    """FireRed 解一段音频 → 文本（失败返回 '')"""
    try:
        st = fr.create_stream()
        st.accept_waveform(sr, np.asarray(seg, dtype=np.float32))
        fr.decode_stream(st)
        return st.result.text.strip()
    except Exception:
        return ''


def _join_parts(parts):
    out = ''
    for t in parts:
        if not t:
            continue
        if out and out[-1].isascii() and out[-1].isalnum() and t[0].isascii() and t[0].isalnum():
            out += ' '
        out += t
    return out


def _add_punct(out):
    if not out:
        return out
    p = _get_punct()
    if p is not None:
        try:
            out = p.add_punctuation(out)
        except Exception:
            pass
    return out


_PUNCT_CHARS = set("。，、！？!?,.;；:：…—~-·\"'“”‘’()（）")


def _strip_punct(s):
    return "".join(ch for ch in (s or "") if ch not in _PUNCT_CHARS and not ch.isspace())


def _punct_from_preview(fr_text, preview):
    """拿灰字（SenseVoice，自带标点、位置准）的标点搬到黑字（FireRed 无标点）上断句。
    对不齐（覆盖 <60%）返回 None → 调用方退回 ct-transformer。
    为什么不用 ct-transformer 单独断句：它会把标点插错位置（「写进什么水位？校验模块」）。"""
    try:
        import difflib
        fr_clean = _strip_punct(fr_text)
        if not fr_clean:
            return None
        sv_chars = []
        marks = {}
        for ch in (preview or ""):
            if ch in _PUNCT_CHARS:
                marks[len(sv_chars)] = marks.get(len(sv_chars), "") + ch
            elif ch in "\n\r":
                marks[len(sv_chars)] = marks.get(len(sv_chars), "") + "\n"
            elif ch.strip():
                sv_chars.append(ch)
        sv_clean = "".join(sv_chars)
        if not sv_clean or not marks:
            return None
        sm = difflib.SequenceMatcher(None, sv_clean, fr_clean)
        mapping = {}
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    mapping[j1 + k] = i1 + k
            elif tag == "replace":
                for k in range(min(i2 - i1, j2 - j1)):
                    mapping[j1 + k] = i1 + k
        if len(mapping) < len(fr_clean) * 0.6:
            return None
        out = []
        for j, ch in enumerate(fr_clean):
            si = mapping.get(j)
            if si is not None and si in marks:
                out.append(marks[si])
            out.append(ch)
        if len(sv_clean) in marks:
            out.append(marks[len(sv_clean)])
        return "".join(out)
    except Exception:
        return None


def transcribe_final(audio, sr):
    """定稿识别（整段走 FireRed）：FireRedASR-large(中英) 解码 → ct-transformer 补标点。
    模型文件不在 / 出错 → 返回 None"""
    if not _FINAL_ON:
        return None
    try:
        fr = _get_fr()
        if fr is None:
            return None
        with _decode_lock:
            parts = []
            for s, e, _ in _audio_blocks(audio, sr):
                t = _decode_fr(fr, audio[s:e], sr)
                if t:
                    parts.append(t)
            out = _join_parts(parts)
        return _add_punct(out)
    except Exception:
        return None


_FOREIGN_SCRIPT_RE = re.compile(r"[\u3040-\u30ff\uac00-\ud7af]")   # 假名 / 谚文


def _has_foreign_script(t):
    """块文本里出现假名/谚文 → 这块是混语（FireRed 只认中英，不能喂给它）"""
    return bool(_FOREIGN_SCRIPT_RE.search(t or ""))


def _final_mixed(audio, sr, blocks):
    """按块分流定稿：
      · 语种标签 zh / en 且块文本里没有假名/谚文 → FireRed 大模型（+整段 ct-transformer 标点）
      · 其它（ja / ko / yue…，或含假名/谚文的混语块）→ 保留 SenseVoice 的块文本，不让 FireRed 硬转
      · 一块能喂 FireRed 的都没有 / FireRed 不可用 → 返回 None（调用方直接用 SenseVoice 全文）
    blocks 来自 _transcribe_sv：[(start, end, 文本, 语种码, para)]"""
    try:
        if not blocks:
            return None
        if _LANG_CODE in WHISPER_LANGS:
            return None      # Whisper turbo 文本就是定稿（自带大小写/标点/数字），不再过 FireRed
        feed_langs = ("zh",) if IS_EN_PKG else ("zh", "en")
        feed = [1 for _, _, t, lg, _ in blocks if lg in feed_langs and t and not _has_foreign_script(t)]
        if not feed:
            return None
        fr = _get_fr()
        if fr is None:
            return None
        parts = []
        with _decode_lock:
            # 串行逐块（跟删前 v0.1.10 一样）：并行 4 线程会多占 ~0.9G 显存、多轮还会涨，不用
            for s_, e_, t_, lg_, _ in blocks:
                if lg_ in feed_langs and not _has_foreign_script(t_):
                    parts.append(_decode_fr(fr, audio[s_:e_], sr) or t_)
                else:
                    parts.append(t_)
        out = _join_parts(parts)
        # 标点：优先把灰字（SenseVoice，标点位置准）的标点搬到黑字上；对不齐才退回 ct-transformer
        try:
            pv = _join_parts([t for _, _, t, _, _ in blocks])
            mapped = _punct_from_preview(out, pv)
            if mapped:
                return mapped
        except Exception:
            pass
        return _add_punct(out)
    except Exception:
        return None


class Recorder:
    def __init__(self):
        self.stream = None
        self.chunks = []
        self.sr = SR
        self.level = 0.0
        self.channels = 1

    def start(self, device=None):
        import sounddevice as sd
        self.chunks = []
        self.sr = SR
        self.level = 0.0
        self.channels = 1
        try:
            if device is not None:
                nm = str(sd.query_devices(device).get("name", ""))
                if ('立体声混音' in nm or 'stereo mix' in nm.lower()
                        or 'what u hear' in nm.lower() or 'loopback' in nm.lower()):
                    self.channels = 2       # 内录（立体声混音）必须 2 声道才有数据
        except Exception:
            pass
        try:
            self.stream = sd.InputStream(samplerate=SR, channels=self.channels, dtype="float32",
                                         device=device, callback=self._cb)
            self.stream.start()
        except Exception:
            info = sd.query_devices(device if device is not None else sd.default.device[0], "input")
            self.sr = int(info.get("default_samplerate") or 48000)
            self.stream = sd.InputStream(samplerate=self.sr, channels=self.channels, dtype="float32",
                                         device=device, callback=self._cb)
            self.stream.start()

    def _cb(self, indata, frames, time_info, status):
        if indata.shape[1] == 1:
            x = indata[:, 0].copy()
        else:
            x = indata.mean(axis=1).astype("float32")
        self.chunks.append(x)
        self.level = float(np.sqrt(np.mean(x ** 2)))

    def snapshot(self):
        """给实时预览用的快照（不打断录音）"""
        if not self.chunks:
            return None, self.sr
        return np.concatenate(self.chunks), self.sr

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        if not self.chunks:
            return None, self.sr
        return np.concatenate(self.chunks), self.sr


# =====================================================================
#  界面（时尚商务风 —— 元宝设计稿）
# =====================================================================
W, H = 1220, 620       # 默认尺寸（=逻辑设计尺寸 LOGW×LOGH，按比例缩放）
LOGW, LOGH = 1220, 620
SW = 236               # 左侧对话栏宽
MINW, MINH = 700, 500

# ---- 皮肤（默认原版时尚商务风；skin=charm 用粉彩皮肤=跟图标一样的软陶粉彩风）----
def _skin_selected():
    try:
        v = (os.environ.get("VI_SKIN") or "").strip().lower()
        if v:
            return v
    except Exception:
        pass
    try:
        v = str((load_settings() or {}).get("skin") or "").strip().lower()
        return v
    except Exception:
        return ""


SKIN = _skin_selected()

INK      = '#1A2536'
INK2     = '#5F6B7E'
INK3     = '#98A3B4'
INK4     = '#B9C2D0'
LINE     = '#E3E8F0'
SOFT     = '#EEF1F6'
BRAND    = '#1E3A5F'
BRAND_L  = '#2A4A75'
SOFTB    = '#EDF2F9'
ACCENT   = '#C2453B'
ACCENT_L = '#D0554B'
WHITE    = '#FFFFFF'

# 粉彩皮肤配色（取自图标：桃橙→蜜桃粉→淡薰衣草紫；米白 + 淡紫）
SK_BG_TOP = '#FFE6CC'      # 左上暖桃橙
SK_BG_MID = '#FFD9E4'      # 中间蜜桃粉
SK_BG_BOT = '#E7DAF8'      # 右下淡薰衣草紫
SK_CARD   = '#FFFCF9'      # 米白卡片
SK_LINE   = '#F1E4F3'
def _mix(c1, c2, k):
    """两色线性混合：k=0 → c1，k=1 → c2（'#RRGGBB'）"""
    try:
        a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
        b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
        return '#%02x%02x%02x' % tuple(int(a[j] + (b[j] - a[j]) * k) for j in range(3))
    except Exception:
        return c1


def _sk(orig):
    """charm 皮肤下把原版硬编码的冷蓝灰色换成粉彩系；原版直接返回原色"""
    if SKIN != 'charm':
        return orig
    return {
        '#35435A': '#4A3A5E', '#4E7099': '#8B6CC9', '#DCE7F5': '#EFE0FB',
        '#BFD6F0': '#FFD6E6', '#C7D0DC': '#E3D5F3', '#AFC0D4': '#D9C9EE',
        '#E6EEF8': '#FFF0F6', '#FDFEFF': '#FFFBF7', '#E8EDF4': '#F3E6FA',
        '#F7FAFD': '#FFF8FB', '#F7F9FC': '#FDF7FF', '#EDF2F9': '#F6ECFD',
        '#DCE2EB': '#EADCF6', '#C9D3E0': '#D9CBE8', '#F6F8FA': '#FFF7FA',
        '#E3E8F0': '#EFE2F2', '#EEF1F6': '#F7ECF7', '#F2F4F8': '#FBF2FA',
        '#EFF2F6': '#FCF4FB', '#EFF1F5': '#FDF6FC', '#EAEDF2': '#F8EEF9',
        '#E0EEFF': '#FDE6F3', '#D7E1EE': '#EADCF7', '#E6EAF0': '#F5EAF7',
        '#98A3B4': '#A794BC', '#B9C2D0': '#C6B5D8', '#5F6B7E': '#6E5E82',
        '#1A2536': '#3B2E4D', '#C2453B': '#F07E92', '#D0554B': '#FF9AAC',
        '#1E3A5F': '#9A72D8', '#2A4A75': '#B48CEA', '#E0573E': '#F0708A',
        '#E8EDF4': '#F3E6FA', '#EDF2F9': '#F6ECFD',
    }.get(orig.upper(), orig)


if SKIN == 'charm':
    INK      = '#3B2E4D'   # 深李子色（代替墨蓝）
    INK2     = '#6E5E82'
    INK3     = '#93809F'
    INK4     = '#B7A4C8'
    LINE     = '#EFE2F2'
    SOFT     = '#F7ECF7'
    BRAND    = '#9A72D8'   # 淡薰衣草紫（主色）
    BRAND_L  = '#B48CEA'
    SOFTB    = '#F4ECFD'
    ACCENT   = '#F07E92'   # 珊瑚粉（强调）
    ACCENT_L = '#FF9AAC'

FONT   = ('Microsoft YaHei',)
F_MONO = ('Consolas',)


def _corner_polys(W_, H_, r, seg=24):
    """四个角外侧区域（用来涂透明色，配合窗口 -transparentcolor → 真圆角）
    圆心跟 _edges 的圆角边框完全一致：边框框住 (1,1)-(W-2,H-2) 半径 r"""
    out = []
    cx, cy = 1 + r, 1 + r                              # 左上
    pts = [(0, 0)]
    for i in range(seg + 1):
        a = math.radians(270 - 90 * i / seg)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out.append(pts)
    cx, cy = W_ - 2 - r, 1 + r                          # 右上
    pts = [(W_, 0)]
    for i in range(seg + 1):
        a = math.radians(270 + 90 * i / seg)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out.append(pts)
    cx, cy = W_ - 2 - r, H_ - 2 - r                     # 右下
    pts = [(W_, H_)]
    for i in range(seg + 1):
        a = math.radians(90 * i / seg)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out.append(pts)
    cx, cy = 1 + r, H_ - 2 - r                          # 左下
    pts = [(0, H_)]
    for i in range(seg + 1):
        a = math.radians(90 + 90 * i / seg)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out.append(pts)
    return out


class BusinessVoice(tk.Tk):
    def __init__(self):
        super().__init__()
        global FONT, F_MONO
        fam = set(tkfont.families(self))
        FONT = (next((f for f in ['Microsoft YaHei', 'WenQuanYi Micro Hei',
                                  'Noto Sans CJK SC', 'PingFang SC', 'SimHei']
                      if f in fam), 'TkDefaultFont'),)
        F_MONO = (next((f for f in ['Consolas', 'DejaVu Sans Mono', 'Courier New']
                        if f in fam), 'TkFixedFont'),)
        self.title("心屿•语音录入")
        try:
            _ico = os.path.join(BASE_DIR, "语音录入.ico")
            if os.path.isfile(_ico):
                self.iconbitmap(_ico)
        except Exception:
            pass
        self.overrideredirect(False)   # 普通窗口（任务栏按钮由系统原生管：点一下收、再点一下出）
        self.W, self.H = W, H
        self.side_open = True
        self.sidew = SW
        self._edge = ''
        self._resizing = False
        self._live_job = None
        self._maximized = False
        self._normal = None
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self._geom(f'{self.W}x{self.H}+{(sw - self.W) // 2}+{(sh - self.H) // 2}')
        self.c = tk.Canvas(self, width=self.W, height=self.H, bd=0,
                           highlightthickness=0, bg='#F7F9FC')
        self.c.pack()

        # ---- 数据 / 状态 ----
        self.settings = load_settings()
        self.font_size = int(self.settings.get("font_size", 13))
        self.language = str(self.settings.get("language") or "zh")
        if not any(self.language == c for c, _ in LANG_OPTIONS):
            self.language = "zh"
        set_language_code(self.language, rebuild=False)
        self.rules = load_rules()
        self.convos, _cur = load_convos()
        self.cur_id = _cur if any(c["id"] == _cur for c in self.convos) else None
        self.cur_page = 0
        self._page_size = 8
        self._force_new = False     # 刚录了新内容 → 下一次发送必须新增一条记录
        self._draft_job = None
        self._pop = None
        self._was_min = False
        self._minimizing = False
        self.notify_text = ''
        self.notify_list = []
        self._prev_text = None
        self._fix_pop = None
        self._fix_job = None
        self._burst_base = None
        self._last_text = None
        self._last_key_t = 0.0
        self._sel_repl = None
        self._sel_off = None
        self._sel_active = False
        self._fix_toast_job = None
        self._notify_idx = 0
        self._notify_t = 0.0
        self.rec = False
        self.state_ = "idle"     # idle | recording | working
        self.auto_copy = bool(self.settings.get("auto_copy", True))
        self.save_audio = bool(self.settings.get("save_audio", False))
        self.remember_fix = bool(self.settings.get("remember_fix", False))   # 改一次就记住（默认关＝原「选改入库」不变）
        self.device_idx = 0
        self.popup = []
        self.wave = []
        self.ids = {}
        self.ui_q = queue.Queue()
        self.recorder = Recorder()
        self._preview_busy = False
        self._preview_last = None
        self._rec_t0 = 0.0
        self._copy_job = None
        self._load_devices()

        self._build_all()
        # self._make_tb_proxy()   # 不再用代理窗口：改成普通窗口（系统原生任务栏按钮）
        self._status("正在加载本地模型…", INK2)
        self._bind_keys()
        # 拖边改窗口大小 + F11 全屏(最大化)
        self.c.bind('<Motion>', self._on_motion)
        self.c.bind('<Button-1>', self._on_edge_press, add='+')
        self.c.bind('<B1-Motion>', self._on_edge_drag, add='+')
        self.c.bind('<ButtonRelease-1>', self._on_edge_release, add='+')
        self.bind('<F11>', lambda e: self._toggle_max())
        self.bind('<Map>', self._on_map)
        self._tick()
        self._laser_loop()
        self._poll()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._preload, daemon=True).start()
        threading.Thread(target=self._hotkey_thread, daemon=True).start()
        threading.Thread(target=self._notify_loop, daemon=True).start()

    def _notify_loop(self):
        """每 60 秒取一次服务器公告（通知栏，支持多条）；没配服务器就不联网"""
        if not NOTIFY_URL:
            return
        while True:
            try:
                d = _http_json(NOTIFY_URL, timeout=4)
                if isinstance(d, dict):
                    lst = d.get("texts")
                    if not isinstance(lst, list) or not lst:
                        t = (d.get("text") or "").strip()
                        lst = [t] if t else []
                    lst = [str(x).strip() for x in lst if str(x).strip()]
                    if lst:
                        self.ui_q.put(("notify", lst))
            except Exception:
                pass
            time.sleep(60)

    def _hotkey_thread(self):
        """全局 Ctrl+空格（窗口没焦点时也能开始/停止录音）"""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            if not u.RegisterHotKey(None, 0x51A1, 0x0001, 0x20):   # MOD_ALT + VK_SPACE（Alt+空格）
                return
            try:
                u.RegisterHotKey(None, 0x51A2, 0x0003, 0x41)       # MOD_CONTROL + MOD_ALT + A（截屏）
            except Exception:
                pass
            msg = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:                            # WM_HOTKEY
                    if msg.wParam == 0x51A2:
                        self.ui_q.put(("snip",))
                    else:
                        self.ui_q.put(("hotkey",))
        except Exception:
            pass

    def _run_build(self):
        """按当前 W/H 搭界面：控件尺寸固定（字不缩不影响阅读），只有中间转写框跟着窗口伸缩"""
        self._paper(); self._titlebar(); self._topbar(); self._panel()
        self._bottom(); self._sidebar(); self._edges()
        self._zkx, self._zky = 1.0, 1.0
        self._rdW, self._rdH = self.W, self.H
        try:
            self.c.config(width=self.W, height=self.H)
        except Exception:
            pass

    def _zoom_apply(self):
        """把逻辑尺寸下搭好的画布（含文字字号、内嵌窗口）缩放/放大到当前 W×H"""
        c = self.c
        kx = self.W / float(LOGW)
        ky = self.H / float(LOGH)
        self._zkx, self._zky = kx, ky
        try:
            c.config(width=self.W, height=self.H)
        except Exception:
            pass
        self._rdW, self._rdH = self.W, self.H
        try:
            self._status_font = tkfont.Font(family=FONT[0], size=-max(9, int(round(12 * kx))))
        except Exception:
            pass
        if abs(kx - 1.0) < 1e-4 and abs(ky - 1.0) < 1e-4:
            return
        try:
            c.scale('all', 0, 0, kx, ky)
        except Exception:
            pass
        # 文字字号跟着缩放（转成像素字号）
        for it in c.find_all():
            try:
                if c.type(it) != 'text':
                    continue
                f = c.itemcget(it, 'font')
                ft = tkfont.Font(font=f)
                a = ft.actual()
                sz = a.get('size', 10)
                if sz < 0:
                    sz = -sz
                nsz = max(6, int(round(sz * kx)))
                fam = a.get('family') or FONT[0]
                spec = [fam, -nsz]
                if a.get('weight') == 'bold':
                    spec.append('bold')
                if a.get('slant') == 'italic':
                    spec.append('italic')
                c.itemconfig(it, font=tuple(spec))
            except Exception:
                pass
        # 内嵌窗口（Text / 通知栏 Canvas）尺寸跟着缩放
        if getattr(self, '_text_win_item', None):
            try:
                c.itemconfigure(self._text_win_item,
                                width=max(60, int(self._text_win_w * kx)),
                                height=max(40, int(self._text_win_h * ky)))
            except Exception:
                pass
        if getattr(self, '_notify_win_item', None):
            try:
                nw = max(40, int(self._notify_win_w * kx))
                nh = max(14, int(self._notify_win_h * ky))
                c.itemconfigure(self._notify_win_item, width=nw, height=nh)
                if getattr(self, '_notify_cv', None) is not None:
                    self._notify_cv.config(width=nw, height=nh)
            except Exception:
                pass
        try:
            self.text.config(font=(*FONT, -max(8, int(round(12 * kx)))))
        except Exception:
            pass
        self._rdW, self._rdH = self.W, self.H

    def _build_all(self):
        self._run_build()
        if self.cur_id is not None:
            self._load_cur_conv()
        # 意外中断保护：上次没发送的内容（草稿）还在框里 → 接着用（不进对话记录）
        try:
            if os.path.isfile(DRAFT_PATH):
                with open(DRAFT_PATH, encoding='utf-8') as f:
                    _d = f.read()
                if _d.strip():
                    self.cur_id = None
                    self.text.delete('1.0', 'end')
                    self.text.insert('1.0', _d)
                    self._update_stats()
        except Exception:
            pass
        self.set_state(self.state_ == "recording")
        self.after(10, self._apply_round_region)

    def _rebuild_ui(self):
        """窗口尺寸变了：按新 W/H 重画一遍（保留文字 / 当前对话）"""
        try:
            content = self.text.get('1.0', 'end-1c')
            cursor = self.text.index('insert')
        except Exception:
            content, cursor = '', '1.0'
        try:
            self.c.delete('all')
        except Exception:
            pass
        try:
            self.text.destroy()
        except Exception:
            pass
        self.popup = []
        self.wave = []
        self._run_build()
        try:
            self.text.insert('1.0', content)
            self.text.mark_set('insert', cursor)
        except Exception:
            pass
        self.set_state(self.state_ == "recording")
        self._update_stats()
        self.after(10, self._apply_round_region)

    # ---------- 窗口缩放 / 最大化 ----------
    def _on_motion(self, e):
        if self._resizing:
            return
        edge = ''
        if e.y <= 9:
            edge += 'n'
        elif e.y >= self.H - 10:
            edge += 's'
        if e.x <= 9:
            edge += 'w'
        elif e.x >= self.W - 10:
            edge += 'e'
        if edge != self._edge:
            self._edge = edge
            cur = {'n': 'sb_v_double_arrow', 's': 'sb_v_double_arrow',
                   'e': 'sb_h_double_arrow', 'w': 'sb_h_double_arrow',
                   'nw': 'size_nw_se', 'se': 'size_nw_se',
                   'ne': 'size_ne_sw', 'sw': 'size_ne_sw'}.get(edge, '')
            try:
                self.c.config(cursor=cur)
            except Exception:
                pass

    def _on_edge_press(self, e):
        # 不依赖先前的 <Motion>：按下时自己再判一次边（鼠标瞬移到边角再点也能中）
        edge = ''
        if e.y <= 9:
            edge += 'n'
        elif e.y >= self.H - 10:
            edge += 's'
        if e.x <= 9:
            edge += 'w'
        elif e.x >= self.W - 10:
            edge += 'e'
        if not edge or self.state_ == "recording":
            return
        self._edge = edge
        self._resizing = True
        self._rx, self._ry = e.x_root, e.y_root
        self._rw, self._rh = self.W, self.H
        self._wx, self._wy = self.winfo_x(), self.winfo_y()

    def _on_edge_drag(self, e):
        if not self._resizing:
            return
        dx, dy = e.x_root - self._rx, e.y_root - self._ry
        nw, nh, nx, ny = self._rw, self._rh, self._wx, self._wy
        if 'e' in self._edge:
            nw = max(MINW, self._rw + dx)
        if 's' in self._edge:
            nh = max(MINH, self._rh + dy)
        if 'w' in self._edge:
            nw = max(MINW, self._rw - dx)
            nx = self._wx + (self._rw - nw)
        if 'n' in self._edge:
            nh = max(MINH, self._rh - dy)
            ny = self._wy + (self._rh - nh)
        self.W, self.H = nw, nh
        self._geom(f'{nw}x{nh}+{nx}+{ny}')
        if getattr(self, '_live_job', None) is None:
            try:
                self._live_job = self.after(30, self._live_resize)
            except Exception:
                pass

    def _live_resize(self):
        self._live_job = None
        try:
            self._rebuild_ui()
        except Exception:
            pass

    def _drag_scale_apply(self, nw, nh):
        """拖动过程中不重建（不闪）：把现有画布整体按比例缩放到新尺寸，松手后再 crisp 重排"""
        try:
            ow = max(1, getattr(self, '_rdW', nw))
            oh = max(1, getattr(self, '_rdH', nh))
            sx, sy = nw / float(ow), nh / float(oh)
            if abs(sx - 1.0) < 1e-4 and abs(sy - 1.0) < 1e-4:
                return
            c = self.c
            c.scale('all', 0, 0, sx, sy)
            c.config(width=nw, height=nh)
            self._rdW, self._rdH = nw, nh
            try:
                if getattr(self, '_text_win_item', None):
                    w0 = float(c.itemcget(self._text_win_item, 'width') or 100)
                    h0 = float(c.itemcget(self._text_win_item, 'height') or 100)
                    c.itemconfigure(self._text_win_item, width=max(20, int(w0 * sx)),
                                    height=max(20, int(h0 * sy)))
                if getattr(self, '_notify_win_item', None):
                    w0 = float(c.itemcget(self._notify_win_item, 'width') or 40)
                    h0 = float(c.itemcget(self._notify_win_item, 'height') or 20)
                    nw2, nh2 = max(20, int(w0 * sx)), max(10, int(h0 * sy))
                    c.itemconfigure(self._notify_win_item, width=nw2, height=nh2)
                    if getattr(self, '_notify_cv', None) is not None:
                        self._notify_cv.config(width=nw2, height=nh2)
            except Exception:
                pass
            self._zkx = getattr(self, '_zkx', 1.0) * sx
            self._zky = getattr(self, '_zky', 1.0) * sy
        except Exception:
            pass

    def _on_edge_release(self, e):
        if not self._resizing:
            return
        self._resizing = False
        try:
            if getattr(self, '_live_job', None) is not None:
                self.after_cancel(self._live_job)
                self._live_job = None
        except Exception:
            pass
        self._rebuild_ui()

    def _toggle_max(self):
        """□ / F11：在窗口尺寸与整个屏幕之间切换"""
        if self._maximized and self._normal:
            self.W, self.H, gx, gy = self._normal
            self._maximized = False
            self._geom(f'{self.W}x{self.H}+{gx}+{gy}')
        else:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self._normal = (self.W, self.H, self.winfo_x(), self.winfo_y())
            self._maximized = True
            self.W, self.H = sw, sh
            self._geom(f'{sw}x{sh}+0+0')
        self.after(60, self._rebuild_ui)

    def _toggle_side(self):
        """收起 / 展开左侧“新建对话 + 对话记录”栏（窗口宽度跟着 -236 / +236）"""
        self.side_open = not self.side_open
        x, y = self.winfo_x(), self.winfo_y()
        if self._maximized:
            self.sidew = SW if self.side_open else 0
            self._rebuild_ui()
            return
        if self.side_open:
            self.sidew = SW
            self.W = min(self.winfo_screenwidth(), self.W + SW)
        else:
            self.sidew = 0
            self.W = max(MINW, self.W - SW)
        self._geom(f'{self.W}x{self.H}+{x}+{y}')
        self._rebuild_ui()

    # ---------- 圆角基础 ----------
    @staticmethod
    def _round_path(x1, y1, x2, y2, r, seg=5):
        r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
        pts = []
        for cx, cy, a0, a1 in [(x1 + r, y1 + r, 180, 270),
                              (x2 - r, y1 + r, 270, 360),
                              (x2 - r, y2 - r, 0, 90),
                              (x1 + r, y2 - r, 90, 180)]:
            for i in range(seg + 1):
                a = math.radians(a0 + (a1 - a0) * i / seg)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return pts

    def _rrect(self, x1, y1, x2, y2, r=7, **kw):
        return self.c.create_polygon([v for p in self._round_path(x1, y1, x2, y2, r)
                                     for v in p], **kw)

    # ---- 粉彩皮肤专用：立体（投影/高光/内阴影）----
    # ---- 粉彩皮肤：用 PIL 画「真高斯投影」的卡片/按钮（贴 RGBA 图片，Q 版立体）----
    def _pil_card_img(self, w, h, r=22, blur=16, dy=8, fill=(255, 253, 250), alpha=64,
                      shade=(203, 168, 216)):
        """返回 PIL RGBA 图（w/blur 边距已算在内）：圆角卡片 + 真高斯投影 + 顶部高光 + 底部内阴影"""
        if not _HAS_PIL:
            return None
        S = 2
        pad = blur * 2
        W, H = (w + pad * 2) * S, (h + pad + dy + pad) * S
        img = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        # 投影
        sh = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        x0, y0 = pad * S, (pad + dy) * S
        x1, y1 = x0 + w * S, y0 + h * S
        _PILDraw.Draw(sh).rounded_rectangle([x0, y0, x1, y1], radius=r * S, fill=shade + (alpha,))
        sh = sh.filter(_PILFilter.GaussianBlur(blur * S / 1.7))
        img.alpha_composite(sh)
        # 卡片本体
        body = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        bx0, by0 = pad * S, pad * S
        bx1, by1 = bx0 + w * S, by0 + h * S
        # 本体：垂直渐变（顶 纯白 → 底 极浅紫），让卡片有"受光"
        g_top = (255, 255, 255)
        g_bot = (250, 243, 253)
        _b = _PILDraw.Draw(body)
        for i in range(h * S):
            t = i / float(max(1, h * S - 1))
            col = tuple(int(g_top[j] + (g_bot[j] - g_top[j]) * t) for j in range(3)) + (255,)
            _b.line([(bx0, by0 + i), (bx1, by0 + i)], fill=col)
        m0 = _PILImage.new("L", (W, H), 0)
        _PILDraw.Draw(m0).rounded_rectangle([bx0, by0, bx1, by1], radius=r * S, fill=255)
        body.putalpha(m0)
        # 内渐变：顶部白高光 → 中部透明 → 底部淡紫内阴影
        grad = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = _PILDraw.Draw(grad)
        hh = h * S
        for i in range(hh):
            t = i / float(hh)
            if t < 0.26:
                a = int(56 * (1 - t / 0.26))
                gd.line([(bx0, by0 + i), (bx1, by0 + i)], fill=(255, 255, 255, a))
            elif t > 0.84:
                a = int(40 * ((t - 0.84) / 0.16))
                gd.line([(bx0, by0 + i), (bx1, by0 + i)], fill=(176, 148, 208, a))
        mask = _PILImage.new("L", (W, H), 0)
        _PILDraw.Draw(mask).rounded_rectangle([bx0, by0, bx1, by1], radius=r * S, fill=255)
        ga = _PILImage.composite(grad.getchannel("A"), _PILImage.new("L", (W, H), 0), mask)
        grad.putalpha(ga)
        body.alpha_composite(grad)
        # 描边
        edge = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        _PILDraw.Draw(edge).rounded_rectangle([bx0, by0, bx1, by1], radius=r * S,
                                              outline=(243, 233, 249, 255), width=S)
        body.alpha_composite(edge)
        img.alpha_composite(body)
        return img.resize((W // S, H // S), _PILImage.LANCZOS)

    def _pil_btn_img(self, w, h, r=14, blur=8, dy=4, base=(154, 114, 216), prim=True):
        """立体按钮图：投影 + 上亮下暗渐变 + 顶边高光 + 底边暗线"""
        if not _HAS_PIL:
            return None
        S = 2
        pad = blur * 2
        W, H = (w + pad * 2) * S, (h + pad + dy + pad) * S
        img = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        x0, y0 = pad * S, (pad + dy) * S
        x1, y1 = x0 + w * S, y0 + h * S
        # 投影
        sh = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        _PILDraw.Draw(sh).rounded_rectangle([x0, y0, x1, y1], radius=r * S, fill=(163, 126, 196, 56 if prim else 48))
        sh = sh.filter(_PILFilter.GaussianBlur(blur * S / 2.2))
        img.alpha_composite(sh)
        # 本体：垂直渐变
        body = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        bx0, by0 = pad * S, pad * S
        bx1, by1 = bx0 + w * S, by0 + h * S
        top = tuple(min(255, int(c + (255 - c) * (0.11 if prim else 0.0))) for c in base)
        bot = tuple(max(0, int(c * (0.94 if prim else 0.98))) for c in base)
        gd = _PILDraw.Draw(body)
        hh = h * S
        for i in range(hh):
            t = i / float(hh)
            col = tuple(int(top[j] + (bot[j] - top[j]) * t) for j in range(3)) + (255,)
            gd.line([(bx0, by0 + i), (bx1, by0 + i)], fill=col)
        # 圆角遮罩
        m = _PILImage.new("L", (W, H), 0)
        _PILDraw.Draw(m).rounded_rectangle([bx0, by0, bx1, by1], radius=r * S, fill=255)
        body.putalpha(m)
        # 顶边高光（1px 亮线）
        hi = _PILImage.new("RGBA", (W, H), (0, 0, 0, 0))
        _PILDraw.Draw(hi).rounded_rectangle([bx0 + S, by0 + S, bx1 - S, by1 - S], radius=(r - 1) * S,
                                            outline=(255, 255, 255, 52 if prim else 240), width=S)
        body.alpha_composite(hi)
        img.alpha_composite(body)
        return img.resize((W // S, H // S), _PILImage.LANCZOS)

    def _charm_put(self, pilimg, w, h, x1, y1, r, tags=()):
        """把 PIL 图贴到 canvas（左上角对齐 x1,y1；图片自带 pad 边距 → 用 x1-pad 放）"""
        if pilimg is None:
            return None
        try:
            pad = pilimg.width - w
            pad = max(0, pad // 2)
            ph = _PILImageTk.PhotoImage(pilimg)
            if not hasattr(self, '_pil_refs'):
                self._pil_refs = []
            self._pil_refs.append(ph)
            return self.c.create_image(x1 - pad, y1 - pad, anchor="nw", image=ph, tags=tuple(tags))
        except Exception:
            return None

    def _charm_card(self, x1, y1, x2, y2, r=10, fill='#FFFCF9', outline=None, tags=(), depth=6):
        """立体卡片（PIL 真高斯投影版）；PIL 不可用就退回旧的多边形版"""
        w, h = int(x2 - x1), int(y2 - y1)
        img = self._pil_card_img(w, h, r=16, blur=22, dy=11) if _HAS_PIL else None
        if img is None:
            # 无 PIL → 简单圆角卡片（不画假阴影）
            return self._rrect(x1, y1, x2, y2, r, fill=fill, outline='#F0E2F6', tags=tuple(tags))
        self._charm_put(img, w, h, x1, y1, r, tags=tags)

    def _charm_btn(self, tag, x1, y1, x2, y2, label, kind='tool', cmd=None, r=8):
        """立体按钮（PIL 版）"""
        prim = (kind == 'primary')
        w, h = int(x2 - x1), int(y2 - y1)
        base = (154, 114, 216) if prim else (255, 252, 255)
        img = self._pil_btn_img(w, h, r=max(8, h // 2 - 2), blur=8, dy=4, base=base, prim=prim) if _HAS_PIL else None
        if img is not None:
            self._charm_put(img, w, h, x1, y1, r, tags=(tag,))
        else:
            self._rrect(x1, y1, x2, y2, r, fill=_mix('#%02x%02x%02x' % base, '#FFFFFF', 0.2), outline='', tags=tag)
        fg = '#FFFFFF' if prim else _sk('#35435A')
        t = self.c.create_text((x1 + x2) / 2, (y1 + y2) / 2 + 1, text=label,
                               fill=fg, font=(*FONT, 10 if prim else 9, 'bold' if prim else 'normal'), tags=tag)
        if not hasattr(self, '_btn_base'):
            self._btn_base = {}
        self._btn_base[tag] = BRAND if prim else '#FFFDFB'

        def _go(e, _c=cmd, _t=tag):
            self._flash_btn(_t)
            if _c:
                _c()
        self.c.tag_bind(tag, '<Button-1>', _go)
        return t

    def _button(self, tag, x1, y1, x2, y2, label, kind='tool', cmd=None, r=7):
        """圆角按钮：极淡阴影线 + 细边 + 白渐变近似 + 文字"""
        if SKIN == 'charm':
            return self._charm_btn(tag, x1, y1, x2, y2, label, kind, cmd, r=max(r, 9))
        edge = BRAND if kind == 'primary' else LINE
        fill = BRAND if kind == 'primary' else '#FCFDFE'
        fg = '#FFFFFF' if kind == 'primary' else _sk('#35435A')
        self._rrect(x1 - 1, y1 + 2, x2 + 1, y2 + 3, r + 1, fill='#EEF1F6', outline='')
        self._rrect(x1, y1, x2, y2, r, fill=fill, outline=edge, tags=tag)
        t = self.c.create_text((x1 + x2) / 2, (y1 + y2) / 2 + 1, text=label,
                               fill=fg, font=(*FONT, 10 if kind == 'primary' else 9), tags=tag)
        if not hasattr(self, '_btn_base'):
            self._btn_base = {}
        self._btn_base[tag] = fill

        def _go(e, _c=cmd, _t=tag):
            self._flash_btn(_t)
            if _c:
                _c()
        self.c.tag_bind(tag, '<Button-1>', _go)
        return t

    def _flash_btn(self, tag):
        """按键按下反馈：变浅 + 整体下沉 2px 闪一下再恢复"""
        base = getattr(self, '_btn_base', {}).get(tag, '#FCFDFE')
        lite = _sk('#4E7099') if base == BRAND else _sk('#DCE7F5')
        try:
            for it in self.c.find_withtag(tag):
                if self.c.type(it) == 'polygon':
                    self.c.itemconfig(it, fill=lite)
            self.c.move(tag, 0, 2)
            self.after(150, lambda: self._btn_unflash(tag, base))
        except Exception:
            pass

    def _btn_unflash(self, tag, base):
        try:
            self.c.move(tag, 0, -2)
            for it in self.c.find_withtag(tag):
                if self.c.type(it) == 'polygon':
                    self.c.itemconfig(it, fill=base)
        except Exception:
            pass

    # ---------- 纸面背景 ----------
    def _paper(self):
        W_, H_ = self.W, self.H
        if SKIN == 'charm' and _HAS_PIL:
            # 粉彩皮肤：用 PIL 画真渐变（24 条色带有色阶线，这里一次成图，过渡顺滑）
            try:
                w, h = max(2, int(W_)), max(2, int(H_))
                img = _PILImage.new("RGB", (w, h))
                gd = _PILDraw.Draw(img)
                tp = tuple(int(SK_BG_TOP[i:i + 2], 16) for i in (1, 3, 5))
                mp = tuple(int(SK_BG_MID[i:i + 2], 16) for i in (1, 3, 5))
                bt = tuple(int(SK_BG_BOT[i:i + 2], 16) for i in (1, 3, 5))
                for i in range(h):
                    k = i / float(h - 1)
                    if k < 0.5:
                        a, bq, t = tp, mp, k * 2
                    else:
                        a, bq, t = mp, bt, (k - 0.5) * 2
                    col = tuple(int(a[j] + (bq[j] - a[j]) * t) for j in range(3))
                    gd.line([(0, i), (w, i)], fill=col)
                ph = _PILImageTk.PhotoImage(img)
                if not hasattr(self, '_pil_refs'):
                    self._pil_refs = []
                self._pil_refs.append(ph)
                self.c.create_image(0, 0, anchor="nw", image=ph)
                return
            except Exception:
                pass
        if SKIN == 'charm':
            # 粉彩皮肤：桃橙 → 蜜桃粉 → 淡薰衣草紫（横向+纵向都带一点，跟图标一样柔）
            bands = 24
            top = tuple(int(SK_BG_TOP[i:i + 2], 16) for i in (1, 3, 5))
            mid = tuple(int(SK_BG_MID[i:i + 2], 16) for i in (1, 3, 5))
            bot = tuple(int(SK_BG_BOT[i:i + 2], 16) for i in (1, 3, 5))
            for i in range(bands):
                y1 = H_ * i / bands
                y2 = H_ * (i + 1) / bands
                k = (i + 0.5) / bands
                if k < 0.5:
                    a, bq, t = top, mid, k * 2
                else:
                    a, bq, t = mid, bot, (k - 0.5) * 2
                col = '#%02x%02x%02x' % tuple(int(a[j] + (bq[j] - a[j]) * t) for j in range(3))
                self.c.create_rectangle(0, y1, W_, y2 + 1, fill=col, outline='')
            # 柔和外圈（用浅色描边代替硬阴影）
            for i, col in enumerate(['#F6E3EE', '#FAEDF4', '#FDF5F8']):
                self._rrect(i + 2, i + 3, W_ - i - 2, H_ - i - 1, 14, fill='', outline=col)
            return
        top, bot = (0xFF, 0xFF, 0xFF), (0xF5, 0xF7, 0xFB)
        # 16 条宽色带近似渐变（canvas.scale 缩放时不会像 1px 细线那样露出横条纹）
        bands = 16
        for i in range(bands):
            y1 = H_ * i / bands
            y2 = H_ * (i + 1) / bands
            k = (i + 0.5) / bands
            col = '#%02x%02x%02x' % tuple(int(top[j] + (bot[j] - top[j]) * k) for j in range(3))
            self.c.create_rectangle(0, y1, W_, y2 + 1, fill=col, outline='')
        # 窗口外圈极淡投影（几层递减灰线，不发光）
        for i, col in enumerate(['#E6EAF0', '#EAEDF2', '#EFF1F5']):
            self._rrect(i + 2, i + 3, W_ - i - 2, H_ - i - 1, 12, fill='', outline=col)

    def _apply_round_region(self):
        """用系统窗口区域把窗口四角切成圆角（CreateRoundRectRgn，比涂透明色干净）"""
        try:
            import ctypes
            u = ctypes.windll.user32
            g = ctypes.windll.gdi32
            g.CreateRoundRectRgn.restype = ctypes.c_void_p
            g.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
            u.SetWindowRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
            u.GetParent.argtypes = [ctypes.c_void_p]
            u.GetParent.restype = ctypes.c_void_p
            u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            u.GetAncestor.restype = ctypes.c_void_p
            hwnd = self.winfo_id()
            root = u.GetAncestor(hwnd, 2) or hwnd        # GA_ROOT：真正的顶层窗口句柄
            r = 26                                  # 2*r ≈ 圆角直径
            for h in {hwnd, root}:
                if not h:
                    continue
                rgn = g.CreateRoundRectRgn(0, 0, self.W + 1, self.H + 1, r, r)
                u.SetWindowRgn(ctypes.c_void_p(h), ctypes.c_void_p(rgn), True)
        except Exception:
            pass
        try:
            self._strip_chrome()        # 去掉系统标题栏/边框（保持普通窗口 → 任务栏原生可用）
        except Exception:
            pass

    def _win_hwnd(self):
        import ctypes
        u = ctypes.windll.user32
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u.GetAncestor.restype = ctypes.c_void_p
        return u.GetAncestor(self.winfo_id(), 2) or self.winfo_id()

    def _geom(self, spec):
        """设窗口位置/大小：直接 Win32 SetWindowPos。
        Tk 的 wm geometry 会按旧 border 给窗口多算 16px、且混合“尺寸+位置”时位置不生效
        （拖上边 → 下边动；拖左边 → 右边动）→ 所以自己算、自己设。"""
        try:
            import re
            import ctypes
            s = str(spec).strip().replace('+-', '-')
            w = h = x = y = None
            m = re.search(r'(\d+)x(\d+)', s)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
            m = re.search(r'([+-]\d+)([+-]\d+)$', s)
            if m:
                x, y = int(m.group(1)), int(m.group(2))
            flags = 0x0004 | 0x0010                    # NOZORDER | NOACTIVATE
            if x is None:
                flags |= 0x0002                        # NOMOVE
                x = y = 0
            if w is None:
                flags |= 0x0001                        # NOSIZE
                w = h = 0
            u = ctypes.windll.user32
            u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
            u.SetWindowPos(ctypes.c_void_p(self._win_hwnd()), None, x, y, w, h, flags)
        except Exception:
            pass

    def _win_trim(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            u.GetAncestor.restype = ctypes.c_void_p
            h = u.GetAncestor(self.winfo_id(), 2) or self.winfo_id()
            u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
            u.SetWindowPos(ctypes.c_void_p(h), None, 0, 0, int(self.W), int(self.H),
                           0x0002 | 0x0004 | 0x0010 | 0x0020)
        except Exception:
            pass

    def _strip_chrome(self, force=False):
        """把窗口的系统标题栏/边框去掉，但保持普通应用窗口（任务栏里一直可见）"""
        if getattr(self, '_chrome_done', False) and not force:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            u.GetAncestor.restype = ctypes.c_void_p
            hwnd = self.winfo_id()
            root = u.GetAncestor(hwnd, 2) or hwnd
            GWL_STYLE = -16
            GWL_EXSTYLE = -20
            u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            st = u.GetWindowLongPtrW(ctypes.c_void_p(root), GWL_STYLE)
            st &= ~(0x00C00000 | 0x00040000 | 0x00080000)  # 去标题栏/边框/系统菜单；保留最小化/最大化位（任务栏点击靠它）
            u.SetWindowLongPtrW(ctypes.c_void_p(root), GWL_STYLE, st)
            ex = u.GetWindowLongPtrW(ctypes.c_void_p(root), GWL_EXSTYLE)
            ex = (ex | 0x00040000) & ~0x00000080
            u.SetWindowLongPtrW(ctypes.c_void_p(root), GWL_EXSTYLE, ex)
            u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            u.SetWindowPos(ctypes.c_void_p(root), None, 0, 0, 0, 0, 0x0037)
            try:
                # 去掉标题栏后 client 区域会变大 → 重新按 W×H 设一遍尺寸（保证左右边缘可拖）
                self._geom(f'{self.W}x{self.H}+{self.winfo_x()}+{self.winfo_y()}')
                self.update_idletasks()
            except Exception:
                pass
            self._chrome_done = True
            try:
                self.after(0, self._win_trim)
            except Exception:
                pass
        except Exception:
            pass

    # ---------- 边框：1px 冷灰 + 内圈白高光 + 顶部品牌细线 ----------
    def _edges(self):
        c = self.c
        # 不能用 fill='' 的全窗口 polygon 画边框：Tk 的 pick 仍会命中它内部，
        # 它盖在最上层 → 把下面所有按钮的点击全挡掉（点不动/关不掉的根因）。
        # 改用闭合折线描边：只命中线本身，不占内部面积。
        W_, H_ = self.W, self.H
        for (x1, y1, x2, y2, r, col) in [(1, 1, W_ - 2, H_ - 2, 12, '#DCE2EB'),
                                          (2, 2, W_ - 3, H_ - 3, 11, '#FFFFFF')]:
            pts = self._round_path(x1, y1, x2, y2, r, seg=24)
            pts.append(pts[0])
            c.create_line([v for p in pts for v in p], fill=col, width=1)
        # 顶部“激光”：亮蓝渐变光束，只走左半（从最左缓缓走到中间），每 30 秒一轮（见 _laser_tick）
        self._laser_items = []
        self._laser_t0 = time.time()
        for i in range(24):
            self._laser_items.append(c.create_line(0, 1, 1, 1, fill='#E0EEFF', width=4))
        self.ids['topline'] = c.create_line(0, 0, 0, 0, fill=BRAND, width=1)   # 占位（兼容 set_state）
        self._laser_tick()

    def _laser_loop(self):
        try:
            self._laser_tick()
        except Exception:
            pass
        try:
            self._notify_tick()
        except Exception:
            pass
        try:
            self.after(16, self._laser_loop)
        except Exception:
            pass

    def _laser_tick(self):
        items = getattr(self, '_laser_items', None)
        if not items:
            return
        W_ = self.W
        n = len(items)
        kx = 1.0
        ky = 1.0
        region_x1 = 12.0
        region_w = max(80.0, (W_ - 24.0) / 2.0)     # 只走左半：从左边一直到中间
        p = ((time.time() - getattr(self, '_laser_t0', time.time())) % 20.0) / 20.0
        head = region_x1 + p * region_w
        tail_len = max(60.0, region_w * 0.45)
        x_start = max(region_x1, head - tail_len)
        seg = (head - x_start) / n if head > x_start else 0.0
        c = self.c
        for i, it in enumerate(items):
            if seg <= 0:
                c.coords(it, -20, ky, -19, ky)
                continue
            k = (i + 0.5) / n                       # 0 尾（浅）→ 1 头（亮蓝）
            x1 = x_start + i * seg
            c.coords(it, x1 * kx, ky, (x1 + seg + 0.6) * kx, ky)
            cr = int(0xE0 + (0x1E - 0xE0) * k)
            cg = int(0xEE + (0x7B - 0xEE) * k)
            cb = int(0xFF + (0xFF - 0xFF) * k)
            c.itemconfig(it, fill='#%02x%02x%02x' % (cr, cg, cb))

    def _open_notices(self):
        """点通知栏 → 弹出「通知公告」：多条按序显示"""
        lst = list(getattr(self, 'notify_list', None) or [])
        if not lst and getattr(self, 'notify_text', ''):
            lst = [self.notify_text]
        if not lst:
            lst = [NOTIFY_DEFAULT]
        win = tk.Toplevel(self)
        win.title('通知公告')
        try:
            _ico = os.path.join(BASE_DIR, "语音录入.ico")
            if os.path.isfile(_ico):
                win.iconbitmap(_ico)
        except Exception:
            pass
        win.configure(bg='#FFFFFF')
        try:
            win.resizable(True, True)
        except Exception:
            pass
        w, h = 520, 320
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = min(max(0, self.winfo_rootx() + (self.W - w) // 2), max(0, sw - w))
        y = min(max(0, self.winfo_rooty() + (self.H - h) // 2), max(0, sh - h - 60))
        win.geometry(f'{w}x{h}+{x}+{y}')
        tk.Label(win, text='通知公告', bg='#FFFFFF', fg=INK,
                 font=(*FONT, 11, 'bold')).pack(anchor='w', padx=12, pady=(10, 4))
        txt = tk.Text(win, font=(*FONT, 10), wrap='word', bg='#F7FAFD', fg=INK,
                      relief='flat', bd=0, highlightthickness=1, highlightbackground=LINE)
        txt.pack(fill='both', expand=True, padx=12, pady=(0, 12))
        for i, s in enumerate(lst, 1):
            txt.insert('end', f'{i}. {s}\n\n')
        txt.configure(state='disabled')

    def _notify_draw(self):
        """顶部通知栏文字：放得下就静态显示；太长 → 像素级平滑滚动（33ms 一帧）"""
        cv = getattr(self, '_notify_cv', None)
        if cv is None or getattr(self, '_notify_item', None) is None:
            return
        txt = getattr(self, 'notify_text', '') or NOTIFY_DEFAULT
        ky = getattr(self, '_zky', 1.0)
        want = -max(9, int(round(12 * getattr(self, '_zkx', 1.0))))
        f = getattr(self, '_notify_font', None)
        if f is None or getattr(self, '_notify_fsz', None) != want:
            try:
                self._notify_font = tkfont.Font(family=FONT[0], size=want)
            except Exception:
                self._notify_font = None
            self._notify_fsz = want
            f = self._notify_font
            try:
                cv.itemconfig(self._notify_item, font=self._notify_font)
            except Exception:
                pass
        try:
            cv.itemconfig(self._notify_item, text=txt)
            try:
                w = int(cv['width'])
            except Exception:
                w = cv.winfo_width() or 400
            tw = f.measure(txt) if f else len(txt) * 12
            self._notify_w = tw + 16
            self._notify_scroll = self._notify_w > w
            self._notify_x = float(w) if self._notify_scroll else 2.0
            cv.coords(self._notify_item, self._notify_x, 11 * ky)
        except Exception:
            pass

    def _notify_tick(self):
        if not getattr(self, '_notify_scroll', False):
            return
        cv = getattr(self, '_notify_cv', None)
        if cv is None:
            return
        try:
            self._notify_x -= 0.65
            if self._notify_x + self._notify_w < 0:
                try:
                    self._notify_x = float(int(cv['width']))
                except Exception:
                    self._notify_x = 400.0
            cv.coords(self._notify_item, self._notify_x, 11 * getattr(self, '_zky', 1.0))
        except Exception:
            pass

    # ---------- 标题栏（46px） ----------
    def _titlebar(self):
        c = self.c
        W_ = self.W
        c.create_rectangle(2, 3, W_ - 3, 45, fill=('#FFFCF8' if SKIN == 'charm' else '#FDFEFF'), outline='', tags='titlebar')
        c.create_line(2, 45, W_ - 3, 45, fill=SOFT, tags='titlebar')
        # 折叠键：侧栏图标（白底蓝框 + 实心块）—— 展开时实心在左、收起时实心在右
        self._rrect(14, 13, 40, 33, 4, fill='#FFFFFF', outline=BRAND, width=1.4, tags='b_side')
        if self.side_open:
            self._rrect(16, 15, 25, 31, 2, fill=BRAND, outline='', tags='b_side')
        else:
            self._rrect(29, 15, 38, 31, 2, fill=BRAND, outline='', tags='b_side')
        c.tag_bind('b_side', '<Button-1>', lambda e: self._toggle_side())
        # 品牌长条：左边白色波形 + 右边白字「语音录入」
        self._rrect(54, 8, 176, 38, 7, fill=BRAND, outline=BRAND, tags='titlebar')
        for i, hh in enumerate([6, 13, 9, 15, 7]):
            xx = 66 + i * 3
            c.create_line(xx, 23 - hh / 2, xx, 23 + hh / 2,
                          fill=_sk('#E6EEF8'), width=2, tags='titlebar')
        c.create_text(88, 23, text='语音录入', anchor='w', fill='#FFFFFF',
                      font=(*FONT, 11, 'bold'), tags='titlebar')
        # 顶部通知栏（圆角弧框 + 内嵌 Canvas 文字平滑滚动）
        nx1, nx2 = 190, W_ - 215
        oldcv = getattr(self, '_notify_cv', None)
        if oldcv is not None:
            try:
                oldcv.destroy()
            except Exception:
                pass
            self._notify_cv = None
        if nx2 > nx1 + 60:
            self._rrect(nx1, 10, nx2, 36, 12, fill='#F7FAFD', outline='#D7E1EE', tags='notifybox')
            self._notify_cv = tk.Canvas(self.c, width=nx2 - nx1 - 16, height=22,
                                        bg='#F7FAFD', highlightthickness=0, bd=0)
            self._notify_win_w = nx2 - nx1 - 16
            self._notify_win_h = 22
            self._notify_win_item = self.c.create_window(nx1 + 8, 12, anchor='nw',
                                                         width=self._notify_win_w,
                                                         height=self._notify_win_h,
                                                         window=self._notify_cv)
            self._notify_item = self._notify_cv.create_text(2, 11, anchor='w', text='',
                                                            fill=INK2, font=(*FONT, 9))
            self.c.tag_bind('notifybox', '<Button-1>', lambda e: self._open_notices())
            self._notify_cv.bind('<Button-1>', lambda e: self._open_notices())
        else:
            self._notify_cv = None
            self._notify_item = None
        self._notify_draw()
        self.ids['sysdot'] = c.create_oval(W_ - 205, 20, W_ - 199, 26, fill=BRAND, outline='')
        self.ids['sys'] = c.create_text(W_ - 191, 23, text='READY', anchor='w',
                                       fill=INK2, font=(*F_MONO, 9))
        for i, (ch, cmd) in enumerate([('−', self._minimize), ('□', self._toggle_max), ('×', self._on_close)]):
            x = W_ - 118 + i * 36
            self._rrect(x, 12, x + 28, 34, 4, fill=_sk('#FDFEFF'),
                        outline='#EFDCD9' if i == 2 else LINE, tags=f'win{i}')
            c.create_text(x + 14, 23, text=ch, fill=ACCENT if i == 2 else INK3,
                          font=(*F_MONO, 11), tags=f'win{i}')
            c.tag_bind(f'win{i}', '<Button-1>', lambda e, f=cmd: f())
        c.tag_bind('titlebar', '<Button-1>', self._drag_start)
        c.tag_bind('titlebar', '<B1-Motion>', self._drag_move)

    def _minimize(self):
        try:
            self.iconify()          # 普通窗口：原生最小化到任务栏（任务栏再点一下还原）
        except Exception:
            pass

    # ---------- 任务栏常驻代理（无边框主窗口自己在任务栏不显示 → 用一个小代理窗口挂任务栏按钮） ----------
    def _make_tb_proxy(self):
        try:
            p = tk.Toplevel(self)
            p.title("心屿•语音录入")
            try:
                _ico = os.path.join(BASE_DIR, "语音录入.ico")
                if os.path.isfile(_ico):
                    p.iconbitmap(_ico)
            except Exception:
                pass
            p.geometry("160x40+-4000+-4000")
            p.resizable(False, False)
            self._tb_proxy = p
            self.after(800, lambda: self._setup_proxy(True))
        except Exception:
            pass

    def _setup_proxy(self, bind=False):
        p = getattr(self, '_tb_proxy', None)
        if p is None:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            u.GetAncestor.restype = ctypes.c_void_p
            u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            h = u.GetAncestor(p.winfo_id(), 2) or p.winfo_id()
            ex = u.GetWindowLongPtrW(ctypes.c_void_p(h), -20)
            u.SetWindowLongPtrW(ctypes.c_void_p(h), -20, ex | 0x00040000)   # WS_EX_APPWINDOW
            try:
                u.SetWindowLongPtrW(ctypes.c_void_p(h), -8, 0)      # 去掉 owner（有 owner 的窗口不进任务栏）
            except Exception:
                pass
        except Exception:
            pass
        if bind:
            try:
                p.bind('<Unmap>', self._proxy_unmap)
                p.bind('<Map>', self._proxy_map)
            except Exception:
                pass

    def _proxy_unmap(self, e=None):
        """任务栏按钮被点成最小化 → 藏主窗口"""
        try:
            if str(self._tb_proxy.state()) == 'iconic':
                if str(self.state()) != 'withdrawn':
                    self.withdraw()
        except Exception:
            pass

    def _proxy_map(self, e=None):
        """任务栏按钮被点还原 → 还原主窗口（不设防抖：连点几下也要每次都响应）"""
        try:
            if str(self._tb_proxy.state()) == 'iconic':
                return
            if str(self.state()) in ('withdrawn', 'iconic'):
                self.deiconify()
                self.overrideredirect(True)
                self._geom(f'{self.W}x{self.H}+{self.winfo_x()}+{self.winfo_y()}')
                self.update_idletasks()
                self.lift()
                self.attributes('-topmost', True)
                self.after(120, lambda: self.attributes('-topmost', False))
                try:
                    self.focus_force()
                except Exception:
                    pass
        except Exception:
            pass

    def _on_map(self, e=None):
        if getattr(self, '_minimizing', False):
            return
        try:
            if getattr(self, '_was_min', False) and str(self.state()) == 'normal':
                self._was_min = False
                self.after(80, self._after_restore)
        except Exception:
            pass

    def _after_restore(self):
        try:
            self._geom(f'{self.W}x{self.H}+{self.winfo_x()}+{self.winfo_y()}')
            self.attributes('-topmost', True)
            self.after(150, lambda: self.attributes('-topmost', False))
            self._rebuild_ui()
        except Exception:
            pass

    def _drag_start(self, e):
        self._dx = e.x_root - self.winfo_x()
        self._dy = e.y_root - self.winfo_y()

    def _drag_move(self, e):
        try:
            self._geom(f'+{int(e.x_root - self._dx)}+{int(e.y_root - self._dy)}')
        except Exception:
            pass

    # ---------- 顶部控制行（66px） ----------
    def _load_devices(self):
        names = ["系统默认麦克风"]
        ids = [None]
        try:
            import sounddevice as sd
            inputs = []
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0:
                    inputs.append((i, d["name"]))
            lb = None
            for i, nm in inputs:
                if ('立体声混音' in nm or 'stereo mix' in nm.lower()
                        or 'what u hear' in nm.lower() or 'loopback' in nm.lower()):
                    lb = (i, nm)
                    break
            if lb:
                names.append('🔊 内录：系统声音（' + lb[1] + '）')
                ids.append(lb[0])
            for i, nm in inputs:
                names.append(nm)
                ids.append(i)
        except Exception:
            pass
        self._dev_names = names
        self._dev_ids = ids

    @staticmethod
    def _short(s, n=22):
        s = str(s)
        return s if len(s) <= n else s[:n - 1] + '…'

    def _topbar(self):
        c = self.c
        mx = self.sidew + 20   # 主区左边界（左侧留出对话栏）
        mx2 = self.W - 20      # 主区右边界
        avail = max(100, mx2 - mx)
        _k = min(1.0, avail / 640.0)

        def S(v):
            return v * _k
        # 「＋ 新建对话」放主区（折叠侧栏也能用）
        self._button('b_new', mx, 59, mx + S(114), 97, '＋ 新建对话', 'primary', self._new_conv)

        # 主按钮：宽度刚好包住「说完了，停」+ 左图标（左右留白对称）
        _bx1 = mx + S(130)
        _bw = S(136)
        self.ids['btn_shadow'] = self._rrect(_bx1 - 2, 58, _bx1 + _bw + 2, 104, 8, fill='#E8EDF4', outline='')
        self.ids['btn'] = self._rrect(_bx1, 56, _bx1 + _bw, 98, 7, fill=BRAND, outline=BRAND)
        self.ids['btn_ico'] = c.create_text(_bx1 + S(16), 77, text='●', fill=_sk('#BFD6F0'),
                                           font=(*FONT, 11, 'bold'))
        self.ids['btn_label'] = c.create_text(_bx1 + S(32), 77, anchor='w', text='开始说话',
                                             fill='#FFFFFF', font=(*FONT, 12, 'bold'))
        for it in [self.ids['btn'], self.ids['btn_ico'], self.ids['btn_label']]:
            c.addtag_withtag('recbtn', it)
        c.tag_bind('recbtn', '<Button-1>', lambda e: self.toggle())

        # 识别语言（中文 / English / 自动 …）——太窄就不画
        if avail >= 640:
            self.ids['langbtn'] = c.create_text(_bx1 + _bw + S(14), 77, anchor='w',
                                                text='语言：%s ▾' % self._lang_name(),
                                                fill=INK2, font=(*FONT, 10), tags='langbtn')
            c.tag_bind('langbtn', '<Button-1>', lambda e: self._show_langs(e))
            self.ids['savebtn'] = c.create_text(_bx1 + _bw + S(124), 77, anchor='w',
                                                text='保存录音：%s' % ('开' if self.save_audio else '关'),
                                                fill=(BRAND if self.save_audio else INK2),
                                                font=(*FONT, 10), tags='savebtn')
            c.tag_bind('savebtn', '<Button-1>', lambda e: self._toggle_save_audio())
        else:
            self.ids.pop('langbtn', None)
            self.ids.pop('savebtn', None)

        # 复选框（靠主区右边；太窄就不画它了，省得和按钮打挤）
        if avail >= 640:
            _c_col = BRAND if self.auto_copy else _sk('#C7D0DC')
            self.ids['chk'] = self._rrect(mx2 - 130, 70, mx2 - 114, 86, 4, fill=_c_col, outline=_c_col, tags='chk')
            self.ids['chktick'] = c.create_text(mx2 - 122, 78, text='✓' if self.auto_copy else '', fill='#FFFFFF',
                                               font=(*FONT, 10, 'bold'), tags='chk')
            c.create_text(mx2 - 105, 78, anchor='w', text='自动复制到剪贴板', fill=INK2,
                          font=(*FONT, 10), tags='chk')
            c.tag_bind('chk', '<Button-1>', lambda e: self._toggle_chk())
        else:
            self.ids.pop('chk', None)
            self.ids.pop('chktick', None)

    def _toggle_chk(self):
        self.auto_copy = not self.auto_copy
        col = BRAND if self.auto_copy else _sk('#C7D0DC')
        try:
            self.c.itemconfig(self.ids['chk'], fill=col, outline=col)
            self.c.itemconfig(self.ids['chktick'], text='✓' if self.auto_copy else '')
        except Exception:
            pass
        try:
            self.settings["auto_copy"] = self.auto_copy
            save_settings(self.settings)
        except Exception:
            pass
        self._status('自动复制到剪贴板：' + ('已开启' if self.auto_copy else '已关闭'))

    def _toggle_save_audio(self):
        """保存最近录音（wav）开关：开了之后每次录音存到 录音\rec_年月日_时分秒.wav，关就啥也不写"""
        self.save_audio = not self.save_audio
        try:
            self.c.itemconfig(self.ids['savebtn'],
                              text='保存录音：%s' % ('开' if self.save_audio else '关'),
                              fill=(BRAND if self.save_audio else INK2))
        except Exception:
            pass
        try:
            self.settings["save_audio"] = self.save_audio
            save_settings(self.settings)
        except Exception:
            pass
        self._status('保存录音：' + ('已开启（存到 录音\\ 文件夹）' if self.save_audio else '已关闭'))

    def _lang_name(self):
        for c, n in LANG_OPTIONS:
            if c == getattr(self, "language", "zh"):
                return n
        return "中文"

    def _pick_lang(self, code, name):
        self.language = code
        try:
            self.c.itemconfig(self.ids['langbtn'], text='语言：%s ▾' % name)
        except Exception:
            pass
        try:
            self.settings["language"] = code
            save_settings(self.settings)
        except Exception:
            pass
        self._status('识别语言：' + name + ('（自动判断）' if code == 'auto' else ''))
        threading.Thread(target=set_language_code, args=(code,), daemon=True).start()

    def _show_langs(self, e=None):
        """语言下拉：用系统菜单（Tk Menu）——点外面自然收起、点选项即选，不会卡住/乱飘"""
        try:
            self._close_popup()
            m = tk.Menu(self, tearoff=0)
            for code, name in LANG_OPTIONS:
                m.add_command(label=('● ' if code == getattr(self, "language", "zh") else '　　') + name,
                              command=lambda cd=code, nm=name: self._pick_lang(cd, nm))
            try:
                tx = int(e.x_root)
                ty = int(e.y_root) + 6
            except Exception:
                tx = self.winfo_rootx() + self.sidew + 280
                ty = self.winfo_rooty() + 100
            try:
                m.tk_popup(tx, ty)
            finally:
                try:
                    m.grab_release()
                except Exception:
                    pass
        except Exception:
            pass

    def _show_devices(self):
        if getattr(self, '_pop', None) is not None:   # 已经开着 → 再点箭头就收起
            self._close_popup()
            return
        self._close_popup()
        names = self._dev_names[:12]
        # 用 Toplevel 做下拉列表：canvas 上画会被 Text 输入框盖住 → 必须独立窗口
        pop = tk.Toplevel(self)
        pop.overrideredirect(True)
        w, h = 236, 30 * len(names) + 12
        x = self.winfo_rootx() + 12
        y = self.winfo_rooty() + 100
        pop.geometry(f'{w}x{h}+{x}+{y}')
        cv = tk.Canvas(pop, width=w, height=h, bg='#FFFFFF', bd=0,
                       highlightthickness=1, highlightbackground=LINE)
        cv.pack()
        cv.create_rectangle(1, 1, w - 1, h - 1, fill='#FFFFFF', outline='')

        def pick(i):
            self.device_idx = i
            try:
                self.c.itemconfig(self.ids['device'], text=self._short(self._dev_names[i]))
            except Exception:
                pass
            self._close_popup()
            self._status('输入设备：' + self._short(self._dev_names[i], 24))

        for i, line in enumerate(names):
            yy = 19 + i * 30
            t = cv.create_text(14, yy, anchor='w', text=self._short(line, 20),
                               fill=_sk('#35435A'), font=(*FONT, 10), tags=f'pop{i}')
            cv.tag_bind(f'pop{i}', '<Enter>', lambda e, t=t, c=cv: c.itemconfig(t, fill=BRAND))
            cv.tag_bind(f'pop{i}', '<Leave>', lambda e, t=t, c=cv: c.itemconfig(t, fill=_sk('#35435A')))
            cv.tag_bind(f'pop{i}', '<Button-1>', lambda e, n=i: pick(n))
        pop.bind('<Escape>', lambda e: self._close_popup())
        pop.bind('<FocusOut>', lambda e: self._close_popup())
        pop.focus_force()
        self._pop = pop

    def _close_popup(self):
        p = getattr(self, '_pop', None)
        if p is not None:
            try:
                p.destroy()
            except Exception:
                pass
            self._pop = None
        for it in self.popup:
            try:
                self.c.delete(it)
            except Exception:
                pass
        self.popup = []

    # ---------- 主文字面板 ----------
    def _panel(self):
        c = self.c
        x1, x2 = self.sidew + 20, self.W - 20
        y1, y2 = 112, self.H - 70
        if SKIN == 'charm':
            self._charm_card(x1, y1, x2, y2, 14, fill='#FFFCF9')
        else:
            # 三层极淡投影
            for i, col in enumerate(['#EFF2F6', '#F2F4F8', '#F6F8FA']):
                self._rrect(x1 + 1, y1 + i + 2, x2 + 1, y2 + i + 2, 10, fill='', outline=col)
            self._rrect(x1, y1, x2, y2, 10, fill='#FFFFFF', outline=LINE)
            c.create_line(x1 + 10, y1 + 1, x2 - 10, y1 + 1, fill='#FFFFFF')
        # 左侧竖条：以前是蓝色强调线（老板嫌“左边比右边多一条边”）→ 改成跟边框同色同宽，看不出多一条
        self.ids['spine'] = c.create_line(x1, y1 + 10, x1, y2 - 10, fill=LINE,
                                          width=1.0, capstyle='butt')

        # 面板头 36px（右侧只留状态：● 已出字 · 就绪 / ● 录音中 · mm:ss）
        c.create_rectangle(x1 + 1, y1 + 1, x2 - 1, y1 + 36, fill='#FDFEFF', outline='')
        c.create_line(x1 + 1, y1 + 36, x2 - 1, y1 + 36, fill=SOFT)
        self.ids['bar'] = c.create_line(x1 + 22, y1 + 12, x1 + 22, y1 + 26, fill=BRAND, width=3)
        self.ids['head'] = c.create_text(x1 + 32, y1 + 19, anchor='w', text='转写结果', fill=INK,
                                        font=(*FONT, 10, 'bold'))
        self.ids['hud'] = c.create_text(x2 - 14, y1 + 19, anchor='e', text='● 已出字 · 就绪',
                                       fill=BRAND, font=(*FONT, 9))
        # 行号紧贴左边框（34px）
        c.create_rectangle(x1 + 3, y1 + 37, x1 + 37, y2 - 39, fill=_sk('#FDFEFF'), outline='')
        th = (y2 - 39) - (y1 + 37)
        nrows = max(4, th // 34)
        for i in range(1, nrows + 1):
            c.create_text(x1 + 19, y1 + 53 + (i - 1) * 34, anchor='center', text=f'{i:02d}',
                          fill='#C6CFDC', font=(*F_MONO, 9))
        # 多行文字框
        self.text = tk.Text(self.c, wrap='word', bd=0, highlightthickness=0,
                            bg='#FFFFFF', fg='#26334A', insertbackground=ACCENT,
                            selectbackground=_sk('#DCE7F5'), selectforeground=INK,
                            font=(*FONT, self.font_size), padx=6, pady=6,
                            spacing1=4, spacing2=5, spacing3=5, undo=True)
        self._text_win_w = max(100, x2 - (x1 + 38) - 20)
        self._text_win_h = max(60, th)
        self._text_win_item = c.create_window(x1 + 38, y1 + 37, anchor='nw',
                                              width=self._text_win_w,
                                              height=self._text_win_h, window=self.text)
        self.text.tag_configure('dim', foreground='#B4BECC')
        self.text.tag_configure('caret', foreground=ACCENT)
        self.text.bind('<KeyRelease>', self._on_text_edit)
        # 录音中：在文本框里敲键盘 / 点鼠标 → 立刻停止录音（老板要改东西了）
        self.text.bind('<KeyPress>', self._on_text_key, add='+')
        self.text.bind('<Button-1>', self._on_text_click, add='+')
        # 选中文字可拖动移动；鼠标右键菜单 / 中键粘贴
        self.text.bind('<ButtonPress-1>', self._on_text_press, add='+')
        self.text.bind('<B1-Motion>', self._on_text_drag, add='+')
        self.text.bind('<ButtonRelease-1>', self._on_text_release, add='+')
        self.text.bind('<Button-3>', self._text_menu)
        self.text.bind('<Button-2>', self._on_text_mid)
        # 面板脚 38px
        c.create_line(x1 + 1, y2 - 39, x2 - 1, y2 - 39, fill=SOFT)
        c.create_rectangle(x1 + 1, y2 - 38, x2 - 1, y2 - 1, fill=_sk('#FDFEFF'), outline='')
        heights = [4,6,9,5,11,14,8,5,10,16,12,7,4,10,15,18,12,7,5,13,17,10,6,4,9,14,
                   16,8,5,11,14,7,4,10,12,6]
        for i in range(56):
            hh = heights[i % len(heights)]
            xx = x1 + 20 + i * 5
            self.wave.append(c.create_rectangle(xx, y2 - 12 - hh, xx + 2, y2 - 12,
                                               fill=_sk('#AFC0D4'), outline=''))
        self.ids['stats'] = c.create_text(x2 - 8, y2 - 19, anchor='e',
                                         text='字数 0',
                                         fill=INK3, font=(*F_MONO, 9))

    # ---------- 底部工具行（62px） ----------
    def _bottom(self):
        c = self.c
        mx, mx2 = self.sidew + 20, self.W - 20
        avail = max(100, mx2 - mx)
        _k = min(1.0, avail / 640.0)

        def S(v):
            return v * _k
        y0 = self.H - 62
        bt, bb = self.H - 46, self.H - 10
        c.create_line(mx, y0, mx2, y0, fill=SOFT)
        self._button('b_copy', mx, bt, mx + S(96), bb, '复制全部', 'primary', self._copy_all)
        self._button('b_clear', mx + S(107), bt, mx + S(185), bb, '清空', cmd=self._clear)
        self._button('b_minus', mx + S(196), bt, mx + S(240), bb, 'A-', cmd=lambda: self._font(-1))
        self._button('b_plus', mx + S(251), bt, mx + S(295), bb, 'A+', cmd=lambda: self._font(1))
        self.ids['dict_btn'] = self._button('b_dict', mx + S(306), bt, mx + S(404), bb,
                                            f'词库({len(self.rules)})', cmd=self._dict)
        c.create_oval(mx + S(398), bt + 4, mx + S(403), bt + 9, fill=ACCENT, outline='')
        # 「发送」放左边一点（不挡"录音中/完事"提示）；「就绪」挪到版本号旁边
        self.ids['send_btn'] = self._button('b_send', mx + S(420), bt, mx + S(520), bb, '发送', 'primary', self._send)
        self._send_right = mx + S(520)
        try:
            self._status_font = tkfont.Font(family=FONT[0], size=9)
        except Exception:
            self._status_font = None
        self.ids['statusdot'] = c.create_oval(mx2 - 50, self.H - 31, mx2 - 44, self.H - 25, fill=BRAND, outline='')
        self.ids['status'] = c.create_text(mx2 - 56, self.H - 28, anchor='e',
                                          text='就绪', fill=INK2, font=(*FONT, 9))
        c.create_text(mx2, self.H - 28, anchor='e', text='v' + VERSION, fill=INK4,
                      font=(*F_MONO, 9))

    # ---------- 左侧：对话记录栏（新建对话 / 发送记录） ----------
    def _sidebar(self):
        if self.sidew <= 0:
            return
        c = self.c
        x1, x2 = 12, self.sidew - 12
        # 麦克风选择（移到左栏顶部原来「新建对话」的位置）
        self._rrect(x1 - 1, 61, x2 + 1, 99, 7, fill='#E8EDF4', outline='')
        self._rrect(x1, 59, x2, 97, 7, fill=BRAND, outline=BRAND, tags='combo')
        self.ids['device'] = c.create_text(x1 + 12, 78, anchor='w',
                                          text=self._short(self._dev_names[0]),
                                          fill='#FFFFFF', font=(*FONT, 10), tags='combo')
        c.create_line(x2 - 22, 75, x2 - 18, 79, x2 - 22, 83, fill='#FFFFFF', width=2, tags='combo')
        c.tag_bind('combo', '<Button-1>', lambda e: self._show_devices())
        # 面板：底边往上留出「意见与建议」外框的位置
        py2 = self.H - 54
        if SKIN == 'charm':
            self._charm_card(x1, 112, x2, py2, 14, fill='#FFFCF9')
        else:
            self._rrect(x1, 112, x2, py2, 10, fill='#FFFFFF', outline=LINE)
            c.create_line(x1 + 10, 113, x2 - 10, 113, fill='#FFFFFF')
        c.create_rectangle(x1 + 1, 114, x2 - 1, 148, fill=_sk('#FDFEFF'), outline='')
        c.create_line(x1 + 1, 148, x2 - 1, 148, fill=SOFT)
        c.create_line(x1 + 20, 124, x1 + 20, 138, fill=BRAND, width=3)
        c.create_text(x1 + 30, 131, anchor='w', text='对话记录', fill=INK,
                      font=(*FONT, 10, 'bold'))
        self.ids['convcount'] = c.create_text(x2 - 12, 131, anchor='e', text='',
                                              fill=INK3, font=(*F_MONO, 9))
        # 翻页（在对话记录框里、靠底）
        fy = py2 - 38
        self._button('b_prev', x1 + 10, fy, x1 + 48, fy + 28, '▲', cmd=lambda: self._page(-1))
        self._button('b_next', x2 - 48, fy, x2 - 10, fy + 28, '▼', cmd=lambda: self._page(1))
        self.ids['pageno'] = c.create_text((x1 + x2) / 2, fy + 14, text='',
                                           fill=INK3, font=(*F_MONO, 9))
        self._page_size = max(1, (fy - 6 - 154) // 44)
        # 「意见与建议」：在对话记录框外面（下面），外面套一个跟对话记录框同宽的框（高度同“复制全部”）
        oy1, oy2 = self.H - 46, self.H - 10
        if SKIN == 'charm':
            self._charm_card(x1, oy1, x2, oy2, 14, fill='#FFFCF9', depth=4)
        else:
            self._rrect(x1, oy1, x2, oy2, 10, fill='#FFFFFF', outline=LINE)
        self._button('b_fb', x1 + 4, oy1 + 3, x2 - 4, oy2 - 3, '意见与建议', 'primary', self._feedback)
        self._refresh_convlist()

    @staticmethod
    def _auto_title(s):
        return (' '.join(str(s).split()) or '（空）')[:14]

    @staticmethod
    def _conv_title(conv):
        t = (conv.get("标题") or "").strip()
        return t if t else BusinessVoice._auto_title(conv.get("内容") or "")

    def _refresh_convlist(self):
        if self.sidew <= 0:
            return
        c = self.c
        x1, x2 = 12, self.sidew - 12
        try:
            c.delete('convrow')
        except Exception:
            pass
        n = len(self.convos)
        pages = max(1, (n + self._page_size - 1) // self._page_size)
        self.cur_page = max(0, min(self.cur_page, pages - 1))
        ordered = sorted(self.convos, key=lambda d: -int(d.get("id") or 0))
        start = self.cur_page * self._page_size
        for i, conv in enumerate(ordered[start:start + self._page_size]):
            y = 154 + i * 44
            cid = int(conv.get("id") or 0)
            on = (cid == self.cur_id)
            bg = '#EDF2F9' if on else '#FFFFFF'
            tags = ('convrow', f'conv{cid}')
            self._rrect(x1 + 8, y, x2 - 8, y + 42, 6, fill=bg,
                        outline='#C9D8EC' if on else '', tags=tags)
            c.create_text(x1 + 20, y + 14, anchor='w',
                          text=self._short(self._conv_title(conv), 14),
                          fill=BRAND if on else _sk('#35435A'),
                          font=(*FONT, 9, 'bold' if on else 'normal'), tags=tags)
            meta = (conv.get("时间") or "")[-11:] + f' · {len(conv.get("内容") or "")} 字'
            c.create_text(x1 + 20, y + 30, anchor='w', text=meta, fill=INK3,
                          font=(*F_MONO, 8), tags=tags)
            # ✕ 删除这条对话记录（只挂自己的 tag，不叠 conv 的点击）
            dtag = f'del{cid}'
            cx = x2 - 20
            c.create_text(cx, y + 20, text='✕', fill='#C9D3E0', font=(*FONT, 9, 'bold'),
                          tags=('convdel', dtag))
            c.tag_bind(dtag, '<Button-1>', lambda e, k=cid: self._ask_del_conv(k))
            c.tag_bind(f'conv{cid}', '<Button-1>', lambda e, k=cid: self._open_conv(k))
            # ✕ 悬停变红（只是视觉提示）
            c.tag_bind(dtag, '<Enter>', lambda e, t=dtag: c.itemconfig(t, fill='#E0573E'))
            c.tag_bind(dtag, '<Leave>', lambda e, t=dtag: c.itemconfig(t, fill='#C9D3E0'))
        try:
            c.itemconfig(self.ids['convcount'], text=f'{n} 条')
            c.itemconfig(self.ids['pageno'], text=f'{self.cur_page + 1}/{pages}')
        except Exception:
            pass

    def _page(self, d):
        self.cur_page += d
        self._refresh_convlist()

    def _load_cur_conv(self):
        conv = next((c for c in self.convos if c.get("id") == self.cur_id), None)
        if conv is None:
            return
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', conv.get("内容") or "")
        self.text.edit_reset()
        self._sync_prev_text()
        self._update_stats()
        self._draft_save()

    def _commit(self):
        """把文本框内容存成当前对话记录（发送 / 新建 / 切换时用）"""
        content = self.text.get('1.0', 'end-1c')
        if not content.strip():
            return False, None
        now = time.strftime('%Y-%m-%d %H:%M')
        conv = None
        if self._force_new:
            # 刚录了新内容：不管当前停在哪条历史，都必须新增一条（不覆盖历史）
            self.cur_id = None
        if self.cur_id is not None:
            conv = next((c for c in self.convos if c.get("id") == self.cur_id), None)
        if conv is None:
            nid = max([int(c.get("id") or 0) for c in self.convos] + [0]) + 1
            conv = {"id": nid, "标题": self._auto_title(content.strip()),
                    "时间": now, "内容": content}
            self.convos.append(conv)
            self.cur_id = nid
            self._force_new = False
        elif conv.get("内容") != content:
            conv["内容"] = content
            conv["时间"] = now
            conv["标题"] = self._auto_title(content.strip())   # 摘要跟着改
        else:
            return True, conv
        save_convos(self.convos, self.cur_id)
        self._draft_clear()
        return True, conv

    def _send(self):
        ok, conv = self._commit()
        if not conv:
            self._status('没有内容可发送（先说话）', ACCENT)
            return
        # 发送完自动开一条新的空白对话
        self.cur_id = None
        self._force_new = False
        self.text.delete('1.0', 'end')
        self._sync_prev_text()
        self._update_stats()
        self._refresh_convlist()
        save_convos(self.convos, self.cur_id)
        self._status(f"已记录 · 第{conv['id']}条 · 新对话已开", BRAND)

    def _new_conv(self):
        saved = False
        if self.text.get('1.0', 'end-1c').strip():
            ok, conv = self._commit()
            saved = bool(ok and conv)
        self.cur_id = None
        self.cur_page = 0
        self.text.delete('1.0', 'end')
        self._sync_prev_text()
        self._draft_clear()
        self._update_stats()
        self._refresh_convlist()
        save_convos(self.convos, self.cur_id)
        self._status(('上一条已保存 · ' if saved else '') + '新对话 · 说完了点发送')

    def _open_conv(self, cid):
        if cid == self.cur_id:
            return
        if self.text.get('1.0', 'end-1c').strip():
            self._commit()
        conv = next((c for c in self.convos if c.get("id") == cid), None)
        if conv is None:
            self._refresh_convlist()
            return
        self.cur_id = cid
        self._load_cur_conv()
        self._refresh_convlist()
        save_convos(self.convos, self.cur_id)
        self._status(f"已打开第 {cid} 条对话")

    def _ask_del_conv(self, cid):
        """点 ✕ → 问一句「删除这条对话记录？」→ 确认才删"""
        conv = next((c for c in self.convos if c.get("id") == cid), None)
        if conv is None:
            return
        title = self._conv_title(conv)
        try:
            ok = messagebox.askyesno("删除对话记录", f"删除这条对话记录？\n\n「{self._short(title, 20)}」",
                                    parent=self)
        except Exception:
            ok = False
        if not ok:
            return
        self._delete_conv(cid)

    def _delete_conv(self, cid):
        """从对话记录里删掉一条；删的是当前条 → 清空文本框、cur_id 置 None"""
        try:
            self.convos = [c for c in self.convos if int(c.get("id") or 0) != int(cid)]
            if self.cur_id == cid:
                self.cur_id = None
                self.text.delete('1.0', 'end')
                self._sync_prev_text()
                self._draft_clear()
                self._update_stats()
            save_convos(self.convos, self.cur_id)
            self._refresh_convlist()
            self._status("已删除对话记录第 %s 条" % cid, BRAND)
        except Exception:
            pass

    # ---------- 意见反馈 ----------
    def _feedback(self):
        old = getattr(self, '_fb_win', None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
        win = tk.Toplevel(self)
        self._fb_win = win
        fb_title = '意见与建议（我们会认真听取您的意见与建议，并及时反馈）'
        win.title(fb_title)
        try:
            _ico = os.path.join(BASE_DIR, "语音录入.ico")
            if os.path.isfile(_ico):
                win.iconbitmap(_ico)
        except Exception:
            pass
        win.configure(bg='#FFFFFF')
        try:
            win.resizable(True, True)
        except Exception:
            pass
        w, h = 640, 360
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = min(max(0, self.winfo_rootx() + (self.W - w) // 2), max(0, sw - w))
        y = min(max(0, self.winfo_rooty() + (self.H - h) // 2), max(0, sh - h - 60))
        win.geometry(f'{w}x{h}+{x}+{y}')

        def rbutton(parent, text, cmd, primary=False, bw=80, bh=28, side='left'):
            fill = BRAND if primary else '#EDF2F9'
            fg = '#FFFFFF' if primary else BRAND
            cv = tk.Canvas(parent, width=bw, height=bh, bg='#FFFFFF',
                           highlightthickness=0, bd=0)
            pts = self._round_path(1, 1, bw - 1, bh - 1, 7, seg=6)
            poly = cv.create_polygon([v for p in pts for v in p], fill=fill, outline=fill, tags='b')
            cv._tid = cv.create_text(bw / 2, bh / 2, text=text, fill=fg, font=(*FONT, 9), tags='b')
            lite = _sk('#4E7099') if primary else _sk('#DCE7F5')

            def _restore():
                try:
                    cv.move('b', 0, -1)
                    cv.itemconfig(poly, fill=fill)
                except Exception:
                    pass

            def _on(e):
                try:
                    cv.move('b', 0, 1)
                    cv.itemconfig(poly, fill=lite)
                except Exception:
                    pass
                cv.after(150, _restore)
                cmd()
            cv.tag_bind('b', '<Button-1>', _on)
            cv.pack(side=side, padx=4)
            return cv

        def rentry(parent, width=None, expand=True):
            cv = tk.Canvas(parent, height=30, bg='#FFFFFF', highlightthickness=0, bd=0)
            if width:
                cv.configure(width=width)
            ent = tk.Entry(cv, font=(*FONT, 10), relief='flat', bd=0, highlightthickness=0,
                           bg='#F7FAFD', fg=INK, insertbackground=ACCENT)
            wnd = cv.create_window(8, 15, anchor='w', window=ent, height=20, width=60)

            def redraw(e=None):
                try:
                    W_ = max(20, cv.winfo_width())
                    cv.delete('r')
                    pts = self._round_path(1, 1, W_ - 1, 29, 7, seg=6)
                    cv.create_polygon([v for p in pts for v in p],
                                      fill='#F7FAFD', outline=LINE, tags='r')
                    cv.tag_lower('r')
                    cv.coords(wnd, 8, 15)
                    cv.itemconfigure(wnd, width=max(10, W_ - 16))
                except Exception:
                    pass

            cv.bind('<Configure>', redraw)
            cv.after(10, redraw)
            if expand:
                cv.pack(side='left', fill='x', expand=True, padx=(2, 8))
            else:
                cv.pack(side='left', padx=(2, 2))
            return ent

        tk.Label(win, text='我们的联系方式：hunteryangzm@outlook.com', bg='#FFFFFF', fg=INK,
                 font=(*FONT, 10, 'bold')).pack(anchor='w', padx=12, pady=(10, 4))
        # 文本框：圆角外框 + 内嵌 Text
        tcv = tk.Canvas(win, height=110, bg='#FFFFFF', highlightthickness=0, bd=0)
        tcv.pack(fill='both', expand=True, padx=12)
        txt = tk.Text(tcv, font=(*FONT, 11), wrap='word', bg='#F7FAFD', fg=INK,
                      relief='flat', bd=0, highlightthickness=0, height=4)
        twnd = tcv.create_window(8, 8, anchor='nw', window=txt, width=60, height=40)

        def tredraw(e=None):
            try:
                W_ = max(40, tcv.winfo_width())
                H_ = max(40, tcv.winfo_height())
                tcv.delete('r')
                pts = self._round_path(1, 1, W_ - 1, H_ - 1, 8, seg=6)
                tcv.create_polygon([v for p in pts for v in p],
                                   fill='#F7FAFD', outline=LINE, tags='r')
                tcv.tag_lower('r')
                tcv.coords(twnd, 8, 8)
                tcv.itemconfigure(twnd, width=max(20, W_ - 16), height=max(20, H_ - 16))
            except Exception:
                pass

        tcv.bind('<Configure>', tredraw)
        tcv.after(10, tredraw)
        files = []
        arow = tk.Frame(win, bg='#FFFFFF')
        arow.pack(fill='x', padx=12, pady=4)
        albl = tk.Label(arow, text='（可附图片 / 视频）', bg='#FFFFFF', fg=INK3, font=(*FONT, 8))
        albl.pack(side='left')

        def add_file(kind):
            from tkinter import filedialog
            if kind == 'img':
                p = filedialog.askopenfilename(
                    title='选图片', filetypes=[('图片', '*.png *.jpg *.jpeg *.gif *.bmp'), ('全部', '*.*')])
            else:
                p = filedialog.askopenfilename(
                    title='选视频', filetypes=[('视频', '*.mp4 *.mov *.avi *.mkv'), ('全部', '*.*')])
            if p:
                try:
                    if os.path.getsize(p) > 18 * 1024 * 1024:
                        albl.config(text='文件太大（>18MB）')
                        return
                except Exception:
                    pass
                files.append(p)
                albl.config(text=f'已添加 {len(files)} 个附件')

        rbutton(arow, '＋图片', lambda: add_file('img'), bw=70)
        rbutton(arow, '＋视频', lambda: add_file('vid'), bw=70)
        # 底部一行：发送（右） 邮箱[框] 电话 [区号]-[号码]
        brow = tk.Frame(win, bg='#FFFFFF')
        brow.pack(fill='x', padx=12, pady=(6, 10))
        cv_send = rbutton(brow, '发送', lambda: send(), primary=True, bw=74, side='right')
        tk.Label(brow, text='邮箱：', bg='#FFFFFF', fg=INK2,
                 font=(*FONT, 9)).pack(side='left')
        ce = rentry(brow, width=150, expand=False)
        tk.Label(brow, text='电话：', bg='#FFFFFF', fg=INK2,
                 font=(*FONT, 9)).pack(side='left')
        cq = rentry(brow, width=52, expand=False)
        tk.Label(brow, text='-', bg='#FFFFFF', fg=INK2, font=(*FONT, 9)).pack(side='left')
        cp = rentry(brow, width=184, expand=False)

        def set_btn_text(t):
            try:
                cv_send.itemconfig(cv_send._tid, text=t)
            except Exception:
                pass

        def send():
            content = txt.get('1.0', 'end-1c').strip()
            if not content:
                set_btn_text('写点内容')
                win.after(1200, lambda: set_btn_text('发送'))
                return
            if not FEEDBACK_URL:
                set_btn_text('未配置反馈服务器')
                win.after(1500, lambda: set_btn_text('发送'))
                return
            contact = []
            if ce.get().strip():
                contact.append('邮箱: ' + ce.get().strip())
            if cp.get().strip() or cq.get().strip():
                _ph = (cq.get().strip() + '-' if cq.get().strip() else '') + cp.get().strip()
                contact.append('电话: ' + _ph)
            payload = {"content": content, "contact": '  '.join(contact), "files": [],
                       "ts": time.strftime('%Y-%m-%d %H:%M:%S')}
            for p in files:
                try:
                    with open(p, 'rb') as f:
                        payload["files"].append({"name": os.path.basename(p),
                                                 "b64": base64.b64encode(f.read()).decode('ascii')})
                except Exception:
                    pass
            set_btn_text('发送中…')

            def _work():
                try:
                    r = _http_json(FEEDBACK_URL, payload, timeout=25)
                    ok = bool(isinstance(r, dict) and r.get('ok'))
                except Exception:
                    ok = False
                try:
                    win.after(0, lambda: _done(ok))
                except Exception:
                    pass

            def _done(ok):
                if ok:
                    set_btn_text('已发送 ✓')
                    win.after(700, win.destroy)
                else:
                    set_btn_text('发送失败')
                    win.after(1500, lambda: set_btn_text('发送'))

            threading.Thread(target=_work, daemon=True).start()

    # ---------- 状态外观 ----------
    def set_state(self, rec):
        """只切界面外观（颜色/文案），不动文字内容"""
        self.rec = rec
        c = self.c
        accent = ACCENT if rec else BRAND
        self.c.itemconfig(self.ids['topline'], fill=accent)
        c.itemconfig(self.ids['btn'], fill=accent, outline=accent)
        c.itemconfig(self.ids['btn_ico'], text='■' if rec else '●',
                     fill='#FFE1DE' if rec else _sk('#BFD6F0'))
        c.itemconfig(self.ids['btn_label'], text='说完了，停' if rec else '开始说话')
        c.itemconfig(self.ids['sys'], text='RECORDING' if rec else 'READY',
                     fill='#A34A43' if rec else INK2)
        c.itemconfig(self.ids['sysdot'], fill=accent)
        # spine 不再随状态变蓝（跟边框同色，老板嫌左边多一条边）
        c.itemconfig(self.ids['bar'], fill=accent)
        c.itemconfig(self.ids['head'], text='实时转写' if rec else '转写结果')
        c.itemconfig(self.ids['hud'], text='● 录音中 · 00:00' if rec else '● 已出字 · 就绪',
                     fill=accent)
        c.itemconfig(self.ids['statusdot'], fill=accent)

    def _status(self, msg, color=INK2):
        try:
            msg = str(msg)
            # 自适应：按像素量宽，超了就截断 + …（往右缩），不压到发送按钮
            try:
                kx = getattr(self, '_zkx', 1.0)
                avail = (self.W - 86 * kx) - (getattr(self, '_send_right', 0) * kx + 10)
                f = getattr(self, '_status_font', None)
                if f is not None and avail > 24 and f.measure(msg) > avail:
                    s = msg
                    while s and f.measure(s + '…') > avail:
                        s = s[:-1]
                    msg = s + '…'
            except Exception:
                pass
            self.c.itemconfig(self.ids['status'], text=msg, fill=color)
        except Exception:
            pass

    def _update_stats(self, secs=None):
        try:
            txt = self.text.get('1.0', 'end-1c').replace('\n', '').replace('　', '')
            n = len(txt)
            if secs is not None:
                self.c.itemconfig(self.ids['stats'], text=f'{n} 字    本次 {secs*1000:.0f} ms')
            else:
                self.c.itemconfig(self.ids['stats'], text=f'{n} 字')
        except Exception:
            pass

    # ---------- 模型加载 / 轮询 ----------
    def _preload(self):
        try:
            get_recognizer()
            try:
                transcribe(np.zeros(SR, dtype=np.float32), SR)   # 预热（GPU 首次要编内核）
            except Exception:
                pass
            self.ui_q.put(("status", "就绪", INK2))
        except Exception:
            self.ui_q.put(("status", "模型加载失败：" + traceback.format_exc(limit=2), ACCENT))

    def _poll(self):
        try:
            while True:
                item = self.ui_q.get_nowait()
                kind = item[0]
                if kind == "status":
                    self._status(item[1], item[2] if len(item) > 2 else INK2)
                elif kind == "result":
                    self._show_result(item[1], item[2])
                elif kind == "error":
                    self._clear_preview()
                    self._status(item[1], ACCENT)
                    self.state_ = "idle"
                    self.set_state(False)
                elif kind == "preview":
                    self._apply_preview(item[1])
                elif kind == "hotkey":
                    self.toggle()
                elif kind == "snip":
                    self._start_snip()
                elif kind == "notify":
                    lst = item[1] if isinstance(item[1], list) else [item[1]]
                    if lst != getattr(self, 'notify_list', None):
                        self.notify_list = list(lst)
                        self.notify_text = '　　·　　'.join(lst)
                        self._notify_idx = 0
                        self._notify_draw()
        except queue.Empty:
            pass
        except Exception:
            self._status("界面刷新出错：" + traceback.format_exc(limit=2), ACCENT)
        finally:
            if self.rec and self.state_ == "recording":
                lv = min(1.0, getattr(self.recorder, "level", 0.0) * 12)
                n = int(lv * 5)
                self._status("录音中 · 音量 " + "▮" * n + "·" * (5 - n) +
                             " · 按 Ctrl+空格 结束", ACCENT)
            self.after(80, self._poll)

    # ---------- 录音 ----------
    def toggle(self):
        if self.state_ == "recording":
            self.stop_rec()
        elif self.state_ == "idle":
            self.start_rec()

    def start_rec(self):
        if self.state_ != "idle":
            return
        try:
            self.recorder.start(self._dev_ids[self.device_idx])
        except Exception as e:
            self._status("麦克风打不开：" + str(e), ACCENT)
            return
        self.state_ = "recording"
        self._rec_t0 = time.time()
        self._preview_busy = False
        self._preview_last = None
        self._clear_preview()
        self.text.mark_set("preview_start", self.text.index("insert"))
        self.text.mark_gravity("preview_start", "left")
        self.set_state(True)
        self._status("录音中 · 正在监听麦克风 · 按 Ctrl+空格 结束并出字", ACCENT)
        self.after(400, self._preview_tick)

    def _preview_tick(self):
        if self.state_ != "recording":
            return
        elapsed = time.time() - self._rec_t0
        if not self._preview_busy:
            audio, sr = self.recorder.snapshot()
            if audio is not None and len(audio) > sr * 0.45:
                self._preview_busy = True
                threading.Thread(target=self._preview_work, args=(audio, sr), daemon=True).start()
        interval = 2000 if elapsed > 15 else (1000 if elapsed > 6 else 500)
        self.after(interval, self._preview_tick)

    def _preview_work(self, audio, sr):
        try:
            txt = transcribe(audio, sr)
            if txt and _PUNCT_RE.sub("", txt):
                self.ui_q.put(("preview", txt))
        except Exception:
            pass
        finally:
            self._preview_busy = False

    def _clear_preview(self):
        try:
            rng = self.text.tag_ranges("dim")
            if rng:
                self.text.delete(rng[0], rng[1])
        except Exception:
            pass

    def _apply_preview(self, txt):
        if self.state_ != "recording":
            return
        try:
            rng = self.text.tag_ranges("dim")
            if rng:
                self.text.delete(rng[0], rng[1])
            disp = apply_corrections(txt, self.rules)
            self._preview_last = disp
            self.text.insert("preview_start", disp, ("dim",))
            # 预览长到框底要自己往上滚，始终让最新一行可见
            try:
                self.text.see(self.text.index("preview_start + %dc" % len(disp)))
            except Exception:
                pass
        except Exception:
            pass

    def stop_rec(self):
        audio, sr = self.recorder.stop()
        self._clear_preview()
        if audio is None or len(audio) < sr * 0.15:
            self.state_ = "idle"
            self.set_state(False)
            self._status("没录到声音（太短），重来", ACCENT)
            return
        rms = float(np.sqrt(np.mean(audio ** 2)))
        self.state_ = "working"
        self.c.itemconfig(self.ids['btn_label'], text='识别中…')
        self._status("识别中…", INK2)
        threading.Thread(target=self._work, args=(audio, sr, rms), daemon=True).start()

    def _work(self, audio, sr, rms):
        t0 = time.time()
        try:
            self._save_rec_audio(audio, sr)
        except Exception:
            pass
        try:
            # 静音门：没说话（rms 极小）就别送去识别——模型会对静音「幻听」出字（实测旧模型吐「我。」）
            if rms < 0.01:
                self.ui_q.put(("error", "没听清（像是静音，rms=%.4f）" % rms))
                return
            # 先跑 SenseVoice（和灰字预览同一个模型）：全文 + 分块 + 每块语种标签
            sv_text, _lang0, blocks = _transcribe_sv(audio, sr)
            # 定稿：逐块按语种分流——zh/en 块走 FireRed 大模型+标点；其它语种块保留 SenseVoice 文本
            text = _final_mixed(audio, sr, blocks)
            if text is None:
                text = sv_text
            secs = time.time() - t0
            if not text or not _PUNCT_RE.sub("", text):
                self.ui_q.put(("error", "没听清（只有标点或声音太小，rms=%.4f）" % rms))
                return
            self.ui_q.put(("result", text, secs))
        except Exception:
            self.ui_q.put(("error", "识别出错：" + traceback.format_exc(limit=2)))
        finally:
            # 这一轮说完：放掉显卡显存池重建识别器（回到刚启动时的占用，后台做不卡界面）
            threading.Thread(target=recycle_recognizer, daemon=True).start()

    def _save_rec_audio(self, audio, sr):
        """保存录音 开关开着才存：存到 BASE_DIR\\录音\\rec_YYYYmmdd_HHMMSS.wav"""
        if not getattr(self, "save_audio", False):
            return None
        try:
            import soundfile as sf
            d = os.path.join(BASE_DIR, "录音")
            os.makedirs(d, exist_ok=True)
            fn = os.path.join(d, time.strftime("rec_%Y%m%d_%H%M%S") + ".wav")
            sf.write(fn, np.asarray(audio, dtype=np.float32), int(sr), subtype="FLOAT")
            return fn
        except Exception:
            return None

    def _show_result(self, text, secs):
        try:
            _r = load_rules()          # 识别前重读词库文件（词库里刚加的规则立即生效）
            if _r:
                self.rules = _r
        except Exception:
            pass
        display = apply_corrections(text, self.rules)
        try:
            display = _protect_terms(display, getattr(self, '_preview_last', None), self.rules)
        except Exception:
            pass
        try:
            start = self.text.index("preview_start")
        except Exception:
            start = self.text.index("insert")
        self.text.insert(start, display)
        end = self.text.index("%s + %dc" % (start, len(display)))
        self.text.mark_set("insert", end)
        self._sync_prev_text()
        self.text.see("insert")
        if self.auto_copy:
            self._do_copy(silent=True)
        self.state_ = "idle"
        self.set_state(False)
        self._force_new = True          # 新录的内容：发送时一定新增一条记录
        self._draft_save()
        self._status(f"完事：{len(display)} 字 / {secs*1000:.0f} ms · 已复制到剪贴板，去粘贴吧", BRAND)
        self._update_stats(secs)

    # ---------- 草稿自动保存（意外中断保护） ----------
    def _draft_save(self):
        self._draft_job = None
        try:
            with open(DRAFT_PATH, 'w', encoding='utf-8') as f:
                f.write(self.text.get('1.0', 'end-1c'))
        except Exception:
            pass

    def _draft_clear(self):
        try:
            with open(DRAFT_PATH, 'w', encoding='utf-8') as f:
                f.write('')
        except Exception:
            pass

    # ---------- 改完 3 秒自动复制最新 ----------
    def _on_text_edit(self, event=None):
        if self._copy_job:
            try:
                self.after_cancel(self._copy_job)
            except Exception:
                pass
        self._copy_job = self.after(3000, self._auto_copy_now)
        if self._draft_job:
            try:
                self.after_cancel(self._draft_job)
            except Exception:
                pass
        self._draft_job = self.after(800, self._draft_save)
        if getattr(self, '_fix_job', None) is not None:
            try:
                self.after_cancel(self._fix_job)
            except Exception:
                pass
        _d = 1800 if getattr(self, '_sel_active', False) else 450
        self._fix_job = self.after(_d, self._delayed_word_check)
        # 连续编辑算一个“改动段”：段内先记下原文，删完再敲也能对上（删除+重敲 = 整词替换）
        try:
            cur = self.text.get('1.0', 'end-1c')
            now = time.time()
            if self._last_text is None:
                self._last_text = cur
            if self._burst_base is None:
                self._burst_base = self._last_text
            self._last_text = cur
            self._last_key_t = now
        except Exception:
            pass
        self._update_stats()

    def _auto_copy_now(self):
        self._copy_job = None
        if self.auto_copy:
            self._do_copy(silent=True)
            self._status("已自动复制最新文字到剪贴板（改后 3 秒）", BRAND)

    # ---------- 同错词批量更正（改一处 → 全篇同词跟改 + 记入词库） ----------
    @staticmethod
    def _is_word(s):
        """中文≥2字 或 英文≥2字母（整串就是这个词）；单字/单字母不算"""
        if not s:
            return False
        if re.fullmatch(r'[\u4e00-\u9fff]{2,}', s):
            return True
        if re.fullmatch(r'[A-Za-z]{2,}', s):
            return True
        return False

    @staticmethod
    def _count_word(text, w):
        if re.fullmatch(r'[A-Za-z]{2,}', w):
            return len(re.findall(r'(?<![A-Za-z])' + re.escape(w) + r'(?![A-Za-z])', text))
        return text.count(w)

    def _delayed_word_check(self):
        self._fix_job = None
        self._check_word_fix()

    def _sync_prev_text(self):
        try:
            t = self.text.get('1.0', 'end-1c')
            self._prev_text = t
            self._burst_base = t
            self._last_text = t
            self._last_key_t = 0.0
            self._sel_active = False
            self._sel_repl = None
            self._sel_off = None
        except Exception:
            pass

    def _check_word_fix(self):
        """【选改入库】选中改字（停手后）拿最终结果问：后面同样的要不要一起改 / 要不要记入词库
        —— 只有「选中后改字」才提示；普通打字、删除重敲都不提示"""
        try:
            new = self.text.get('1.0', 'end-1c')
            old = getattr(self, '_burst_base', None) or getattr(self, '_prev_text', None)
            sel = getattr(self, '_sel_repl', None)
            off = getattr(self, '_sel_off', None)
            act = getattr(self, '_sel_active', False)
            self._sel_repl = None
            self._sel_off = None
            self._sel_active = False
            if old is None:
                self._prev_text = new
                self._burst_base = new
                return
            if old == new:
                return
            self._prev_text = new
            self._burst_base = new
            if not act or not sel or off is None or len(sel) > 40:
                return
            if old[off:off + len(sel)] != sel:
                return
            A = sel
            L = len(new) - len(old) + len(sel)
            B = new[off:off + L] if L > 0 else ''
            if not B or A == B or '\n' in A or '\n' in B or len(B) > 60:
                return
            cnt = self._count_word(new, A)
            if self._remember_can(A, B):
                self._remember_rule(A, B, cnt)    # 改一次就记住：直接记 + 全篇改
                return
            self._show_fix_prompt(A, B, cnt)      # cnt=0 → 问「要不要记入词库」
        except Exception:
            pass

    def _close_fix_prompt(self):
        j = getattr(self, '_fix_toast_job', None)
        if j is not None:
            try:
                self.after_cancel(j)
            except Exception:
                pass
            self._fix_toast_job = None
        p = getattr(self, '_fix_pop', None)
        if p is not None:
            try:
                p.destroy()
            except Exception:
                pass
            self._fix_pop = None
        try:
            self._burst_base = self.text.get('1.0', 'end-1c')
            self._last_text = self._burst_base
        except Exception:
            pass

    def _show_fix_prompt(self, a, b, n):
        self._close_fix_prompt()
        self._fix_a, self._fix_b = a, b
        pop = tk.Toplevel(self)
        pop.overrideredirect(True)
        try:
            pop.attributes('-topmost', True)
        except Exception:
            pass
        self._fix_pop = pop
        w, h = 500, 44
        x = min(max(10, self.winfo_rootx() + (self.W - w) // 2), max(10, self.winfo_screenwidth() - w - 10))
        y = self.winfo_rooty() + self.H - 132
        pop.geometry(f'{w}x{h}+{x}+{y}')
        cv = tk.Canvas(pop, width=w, height=h, bg='#FFFFFF', highlightthickness=0, bd=0)
        cv.pack()
        pts = self._round_path(1, 1, w - 1, h - 1, 12, seg=8)
        cv.create_polygon([v for p in pts for v in p], fill='#F7FAFD', outline='#D7E1EE')
        if n > 0:
            txt = f'还有 {n} 处同样的「{self._short(a, 10)}」，一起改成「{self._short(b, 10)}」？'
        else:
            txt = f'记入词库：「{self._short(a, 10)}」 → 「{self._short(b, 10)}」？'
        cv.create_text(14, h / 2, anchor='w', text=txt, fill=INK, font=(*FONT, 9))

        def mk_btn(x1, label, fill, fg, cmd, bw=62):
            rr = self._round_path(x1, 9, x1 + bw, 35, 7, seg=6)
            tg = f'fbx{x1}'
            cv.create_polygon([v for p in rr for v in p], fill=fill, outline=fill, tags=tg)
            cv.create_text(x1 + bw / 2, 22, text=label, fill=fg, font=(*FONT, 9), tags=tg)
            cv.tag_bind(tg, '<Button-1>', lambda e: cmd())

        if n > 0:
            mk_btn(w - 150, '全部改', BRAND, '#FFFFFF', self._apply_fix_all)
        else:
            mk_btn(w - 172, '记入词库', BRAND, '#FFFFFF', self._confirm_add_rule, bw=72)
        mk_btn(w - 82, '不用', '#EDF2F9', BRAND, self._close_fix_prompt)

    def _confirm_add_rule(self):
        a = getattr(self, '_fix_a', '')
        b = getattr(self, '_fix_b', '')
        self._close_fix_prompt()
        if not a or not b:
            return
        self._add_dict_rule(a, b)
        self._status(f'已记入词库：「{self._short(a, 8)}」→「{self._short(b, 8)}」', BRAND)

    # ---------- 改一次就记住（自动记入词库） ----------
    _AUTO_STOP = {'的', '了', '是', '我', '你', '他', '她', '它', '这', '那', '就', '也', '都', '很', '在',
                  '和', '有', '不', '吗', '吧', '呢', '啊', '哦', '嗯', '一个', '这个', '那个', '什么',
                  '怎么', '时候', '东西', '可以', '没有', '就是', '然后', '因为', '所以', '但是', '如果',
                  '一样', '一下', '自己', '我们', '你们', '他们', '之前', '以后', '现在', '里面'}

    def _remember_can(self, a, b):
        """能不能自动记：(a→b) 像一次「听错词→改对」而不是普通编辑"""
        try:
            if not getattr(self, 'remember_fix', False):
                return False
            if not a or not b or a == b:
                return False
            if '\n' in a or '\n' in b or len(a) > 40 or len(b) > 60:
                return False
            # 单字不自动记（风险大：闸→难 这种要人工确认）
            if not self._is_word(a):
                return False
            if a in self._AUTO_STOP or b in self._AUTO_STOP:
                return False
            if any(ch in '。，、！？!?,.;；:：…—~-·"\'“”‘’()（）' for ch in a):
                return False
            if [a, b] in self.rules:
                return False
            # 一天最多 20 条（防失控）
            today = time.strftime('%Y-%m-%d')
            log = load_auto_dict()
            n_today = sum(1 for x in log if str(x.get('时间', ''))[:10] == today)
            if n_today >= 20:
                return False
            return True
        except Exception:
            return False

    def _remember_rule(self, a, b, cnt=0):
        """改一次就记住：记入词库 + 正文里其它同样的也一起改 + 留一条流水"""
        try:
            self._add_dict_rule(a, b)
            n = self._replace_all_text(a, b)
            append_auto_dict(a, b, n)
            self._status(f'已记住：「{self._short(a,8)}」→「{self._short(b,8)}」' +
                         (f'（全篇改了 {n} 处）' if n else ''), BRAND)
            self._update_stats()
            self._sync_prev_text()
        except Exception:
            pass

    def _replace_all_text(self, a, b):
        """把正文里所有 a 改成 b（英文整词匹配），返回改了处数"""
        try:
            self.text.edit_separator()
            cnt = 0
            idx = '1.0'
            _is_en = bool(re.fullmatch(r'[A-Za-z]{2,}', a))
            while True:
                pos = self.text.search(a, idx, stopindex='end')
                if not pos:
                    break
                if _is_en:
                    pv = self.text.get(f'{pos}-1c', pos) if self.text.compare(pos, '>', '1.0') else ''
                    nx = self.text.index(f'{pos}+{len(a)}c')
                    nv = self.text.get(nx, f'{nx}+1c') if self.text.compare(nx, '<', 'end-1c') else ''
                    if (pv.isascii() and pv.isalpha()) or (nv.isascii() and nv.isalpha()):
                        idx = f'{pos}+1c'
                        continue
                end = f'{pos}+{len(a)}c'
                self.text.delete(pos, end)
                self.text.insert(pos, b)
                idx = f'{pos}+{len(b)}c'
                cnt += 1
            self.text.edit_separator()
            return cnt
        except Exception:
            return 0

    def _apply_fix_all(self):
        a = getattr(self, '_fix_a', '')
        b = getattr(self, '_fix_b', '')
        self._close_fix_prompt()
        if not a or not b:
            return
        try:
            cnt = self._replace_all_text(a, b)
            if cnt:
                self._status(f'已全改 {cnt} 处「{self._short(a,8)}」→「{self._short(b,8)}」，并记入词库', BRAND)
                self._add_dict_rule(a, b)
            self._update_stats()
            self._sync_prev_text()
        except Exception:
            pass

    def _add_dict_rule(self, a, b):
        try:
            still_there = True
            if [a, b] not in self.rules:
                self.rules.append([a, b])
                save_rules(self.rules)
                if self.ids.get('dict_btn') is not None:
                    self.c.itemconfig(self.ids['dict_btn'], text=f'词库({len(self.rules)})')
        except Exception:
            pass

    def _apply_rule_in_text(self, a, b):
        """按一条规则改正文里所有出现的地方（词库窗口加规则时同步改已说完的正文）"""
        try:
            if not a or not b or a == b:
                return 0
            t = self.text.get('1.0', 'end-1c')
            if a not in t:
                return 0
            self.text.edit_separator()
            cnt = 0
            idx = '1.0'
            while True:
                pos = self.text.search(a, idx, stopindex='end')
                if not pos:
                    break
                end = f'{pos}+{len(a)}c'
                self.text.delete(pos, end)
                self.text.insert(pos, b)
                idx = f'{pos}+{len(b)}c'
                cnt += 1
            self.text.edit_separator()
            if cnt:
                self._update_stats()
                self._sync_prev_text()
            return cnt
        except Exception:
            return 0

    def _txt_off(self, idx):
        """index → 距文首的字符偏移（Tk count 有时返回 tuple）"""
        try:
            c = self.text.count('1.0', idx)
            if isinstance(c, (tuple, list)):
                c = c[0] if c else 0
            return int(c or 0)
        except Exception:
            return 0

    def _on_text_key(self, e):
        # 敲键前若文本框里有选中的字 → 记下（这个字会替换选区 = 一次明确的更正）
        # 后面继续敲的键不要把记录清掉（“选中→改”常是逐字母敲的，比如选 CPU 敲 G P U）
        try:
            r = self.text.tag_ranges('sel')
            if r and len(r) >= 2:
                self._sel_repl = self.text.get(str(r[0]), str(r[1]))
                self._sel_off = self._txt_off(str(r[0]))
                self._sel_active = True
        except Exception:
            pass
        if self.state_ == "recording":
            self.stop_rec()

    def _on_text_click(self, e):
        if self.state_ == "recording":
            self.stop_rec()

    # ---------- 选中文字拖动移动 / 鼠标粘贴 ----------
    def _sel_range(self):
        try:
            r = self.text.tag_ranges('sel')
            if r and len(r) >= 2:
                return str(r[0]), str(r[1])
        except Exception:
            pass
        return None

    def _on_text_press(self, e):
        self._drag_sel = None
        self._drag_xy = None
        self._drag_moved = False
        r = self._sel_range()
        if not r:
            return None
        try:
            idx = self.text.index(f'@{e.x},{e.y}')
            a, b = r
            if self.text.compare(a, '<=', idx) and self.text.compare(idx, '<', b):
                self._drag_sel = (a, b)
                self._drag_xy = (e.x, e.y)
                try:
                    self.text.focus_set()
                except Exception:
                    pass
                return 'break'      # 让默认的“划选”别动，先当拖动候选
        except Exception:
            pass
        return None

    def _on_text_drag(self, e):
        if not getattr(self, '_drag_sel', None):
            return None
        x0, y0 = self._drag_xy
        if abs(e.x - x0) + abs(e.y - y0) >= 6:
            self._drag_moved = True
            try:
                self.text.config(cursor='fleur')
            except Exception:
                pass
        return 'break'

    def _on_text_release(self, e):
        sel = getattr(self, '_drag_sel', None)
        moved = getattr(self, '_drag_moved', False)
        self._drag_sel = None
        try:
            self.text.config(cursor='xterm')
        except Exception:
            pass
        if not sel:
            return None
        a, b = sel
        try:
            idx = self.text.index(f'@{e.x},{e.y}')
        except Exception:
            idx = None
        if not moved or idx is None:
            # 只是点了一下选区内：光标落到点击处、取消选中（和普通点击一致）
            try:
                self.text.tag_remove('sel', '1.0', 'end')
                if idx is not None:
                    self.text.mark_set('insert', idx)
                self.text.focus_set()
            except Exception:
                pass
            return 'break'
        try:
            self._move_sel_to(a, b, idx)
        except Exception:
            pass
        return 'break'

    def _move_sel_to(self, a, b, tgt):
        """把选中的文字挪到 tgt 位置（前移/后移都行）"""
        txt = self.text.get(a, b)
        if not txt:
            return
        s_off = self._txt_off(a)
        e_off = self._txt_off(b)
        t_off = self._txt_off(tgt)
        if s_off <= t_off <= e_off:      # 拖到自己身上：不算移动
            return
        self.text.edit_separator()
        self.text.delete(a, b)
        if t_off > e_off:
            t_off -= (e_off - s_off)
        ins = self.text.index(f'1.0+{t_off}c')
        self.text.insert(ins, txt)
        self.text.edit_separator()
        new_b = self.text.index(f'1.0+{t_off + len(txt)}c')
        self.text.tag_remove('sel', '1.0', 'end')
        self.text.tag_add('sel', ins, new_b)
        self.text.mark_set('insert', new_b)
        self.text.focus_set()
        self._sync_prev_text()
        self._update_stats()

    def _paste_clip(self, index=None):
        """把剪贴板文字粘贴进来（先在 index 处放光标；有选区就先替换选区）"""
        try:
            data = self.clipboard_get()
        except Exception:
            return
        if not data:
            return
        try:
            r = self._sel_range()
            if r:
                index = r[0]
                self.text.delete(r[0], r[1])
            if index is not None:
                self.text.mark_set('insert', index)
            self.text.edit_separator()
            self.text.insert('insert', data)
            self.text.edit_separator()
            self.text.see('insert')
            self.text.focus_set()
            self._update_stats()
            self._sync_prev_text()
        except Exception:
            pass

    def _on_text_mid(self, e):
        """鼠标滚轮按下（中键）→ 粘贴到光标/点击处"""
        try:
            idx = self.text.index(f'@{e.x},{e.y}')
        except Exception:
            idx = None
        self._paste_clip(idx)
        return 'break'

    def _text_menu(self, e):
        """鼠标右键菜单（左键点菜单项即可粘贴/复制）"""
        try:
            idx = self.text.index(f'@{e.x},{e.y}')
        except Exception:
            idx = None
        try:
            m = tk.Menu(self, tearoff=0)
            m.add_command(label='剪切', command=lambda: self.text.event_generate('<<Cut>>'))
            m.add_command(label='复制', command=lambda: self.text.event_generate('<<Copy>>'))
            m.add_command(label='粘贴', command=lambda: self._paste_clip(idx))
            m.add_separator()
            m.add_command(label='全选', command=lambda: self.text.tag_add('sel', '1.0', 'end'))
            m.add_command(label='清空', command=self._clear)
            m.tk_popup(e.x_root, e.y_root)
        except Exception:
            pass

    # ---------- 工具按钮 ----------
    def _do_copy(self, silent=False):
        s = self.text.get('1.0', 'end-1c')
        try:
            self.clipboard_clear()
            self.clipboard_append(s)
            self.update_idletasks()
            if not silent:
                self._status(f"已复制 {len(s)} 字到剪贴板", BRAND)
        except Exception as e:
            if not silent:
                self._status("复制失败：" + str(e), ACCENT)

    def _copy_all(self):
        self._do_copy()

    def _clear(self):
        self.text.delete('1.0', 'end')
        self._sync_prev_text()
        self._draft_clear()
        self._update_stats()
        self._status("文字区已清空")

    def _font(self, delta):
        self.font_size = max(10, min(20, self.font_size + delta))
        self.text.configure(font=(*FONT, self.font_size))
        self.settings["font_size"] = self.font_size
        save_settings(self.settings)
        self._status(f"正文字号：{self.font_size} pt")

    # ---------- 截屏（Ctrl+Alt+A，QQ 那种框选截图） ----------
    def _start_snip(self):
        try:
            if getattr(self, '_snip_win', None) is not None:
                return
            arr = _grab_screen_bgra()
            self._snip_arr = arr
            h, w = arr.shape[0], arr.shape[1]
            d = os.path.join(BASE_DIR, "截图")
            os.makedirs(d, exist_ok=True)
            tmp = os.path.join(d, "_tmp_preview.png")
            with open(tmp, "wb") as f:
                f.write(_png_bytes(arr))
            img = tk.PhotoImage(file=tmp)
            try:
                os.remove(tmp)
            except Exception:
                pass
            top = tk.Toplevel(self)
            self._snip_win = top
            top.overrideredirect(True)
            try:
                top.attributes('-topmost', True)
            except Exception:
                pass
            top.geometry(f"{w}x{h}+0+0")
            cv = tk.Canvas(top, width=w, height=h, bd=0, highlightthickness=0,
                           cursor='crosshair', bg='black')
            cv.pack(fill='both', expand=True)
            cv.create_image(0, 0, anchor='nw', image=img)
            self._snip_img = img
            self._snip_start = None
            self._snip_rect = None
            top.update()

            def on_down(e):
                self._snip_start = (e.x, e.y)
                if self._snip_rect is not None:
                    try:
                        cv.delete(self._snip_rect)
                    except Exception:
                        pass
                self._snip_rect = cv.create_rectangle(e.x, e.y, e.x, e.y,
                                                      outline='#FF3B30', width=2)

            def on_move(e):
                if self._snip_start and self._snip_rect is not None:
                    x0, y0 = self._snip_start
                    cv.coords(self._snip_rect, x0, y0, e.x, e.y)

            def on_up(e):
                if not self._snip_start:
                    return
                x0, y0 = self._snip_start
                x1, y1 = e.x, e.y
                self._snip_start = None
                ax, bx = min(x0, x1), max(x0, x1)
                ay, by = min(y0, y1), max(y0, y1)
                if bx - ax < 4 or by - ay < 4:
                    return
                self._snip_finish(ax, ay, bx, by)

            def on_cancel(e=None):
                self._snip_close()

            cv.bind('<Button-1>', on_down)
            cv.bind('<B1-Motion>', on_move)
            cv.bind('<ButtonRelease-1>', on_up)
            cv.bind('<Button-3>', on_cancel)
            top.bind('<Escape>', on_cancel)
            top.focus_force()
        except Exception:
            self._snip_close()
            try:
                self._status('截屏失败：' + traceback.format_exc(limit=1), ACCENT)
            except Exception:
                pass

    def _snip_close(self):
        w = getattr(self, '_snip_win', None)
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass
            self._snip_win = None
        self._snip_start = None
        self._snip_rect = None

    def _snip_finish(self, ax, ay, bx, by):
        try:
            arr = self._snip_arr
            crop = arr[ay:by, ax:bx].copy()
            self._snip_close()
            d = os.path.join(BASE_DIR, "截图")
            os.makedirs(d, exist_ok=True)
            fn = os.path.join(d, time.strftime("Screenshot_%Y%m%d_%H%M%S") + ".png")
            with open(fn, "wb") as f:
                f.write(_png_bytes(crop))
            ok = _copy_bgra_to_clipboard(crop)
            self._status('已截图 %d×%d，%s · 截图\\%s' %
                         (bx - ax, by - ay, '已复制到剪贴板' if ok else '已存文件',
                          os.path.basename(fn)), BRAND)
        except Exception:
            self._snip_close()
            try:
                self._status('截屏出错：' + traceback.format_exc(limit=1), ACCENT)
            except Exception:
                pass

    # ---------- 词库 ----------
    def _dict(self):
        self._close_popup()
        old = getattr(self, '_dict_win', None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.deiconify()
                    old.lift()
                    old.focus_force()
                    return
            except Exception:
                pass
        win = tk.Toplevel(self)
        self._dict_win = win
        win.configure(bg='#FFFFFF')
        win.title("纠错词库（错的写法 → 对的写法）")
        win.geometry("560x420")
        lb = tk.Listbox(win, font=(*FONT, 11), bg='#F7F9FC', fg=INK,
                        selectbackground=BRAND, selectforeground='#FFFFFF',
                        highlightthickness=1, highlightbackground=LINE, bd=0, activestyle='none')
        lb.pack(fill='both', expand=True, padx=10, pady=8)

        def refresh(to_bottom=True):
            lb.delete(0, 'end')
            for a, b in self.rules:
                lb.insert('end', f'{a}   →   {b}')
            if to_bottom:
                try:
                    lb.see('end')              # 最新加的在最下面 → 打开就滚到底
                    lb.yview_moveto(1.0)
                except Exception:
                    pass

        # 「改一次就记住」开关（默认开）
        _chk_row = tk.Frame(win, bg='#FFFFFF', padx=10, pady=2)
        _chk_row.pack(fill='x')
        _chk_var = tk.BooleanVar(value=getattr(self, 'remember_fix', False))

        def _toggle_remember():
            self.remember_fix = bool(_chk_var.get())
            try:
                self.settings["remember_fix"] = self.remember_fix
                save_settings(self.settings)
            except Exception:
                pass
            self._status('改一次就记住：' + ('已开启' if self.remember_fix else '已关闭'))
        _cb = tk.Checkbutton(_chk_row, text='改一次就记住（选中改字，停手后自动记入词库 + 全篇改）',
                             variable=_chk_var, command=_toggle_remember,
                             bg='#FFFFFF', fg=INK, activebackground='#FFFFFF', font=(*FONT, 10),
                             highlightthickness=0, bd=0)
        _cb.pack(side='left')

        refresh()
        # 窗口刚映射时 Listbox 还没布局完，yview_moveto 可能不生效 → 空闲后再滚一次到最底
        win.after(80, lambda: (lb.yview_moveto(1.0), lb.see("end")))
        row = tk.Frame(win, bg='#FFFFFF', padx=10, pady=4)
        row.pack(fill='x')
        e1 = tk.Entry(row, width=14, font=(*FONT, 11), bg='#F7F9FC', fg=INK, insertbackground=BRAND,
                      relief='flat', highlightthickness=1, highlightbackground=BRAND)
        e1.pack(side='left')
        tk.Label(row, text='→', bg='#FFFFFF', fg=INK, font=(*FONT, 12)).pack(side='left', padx=4)
        e2 = tk.Entry(row, width=22, font=(*FONT, 11), bg='#F7F9FC', fg=INK, insertbackground=BRAND,
                      relief='flat', highlightthickness=1, highlightbackground=BRAND)
        e2.pack(side='left')

        def set_btn():
            self.c.itemconfig(self.ids['dict_btn'], text=f'词库({len(self.rules)})')

        def add():
            a = e1.get().strip()
            b = e2.get().strip()
            if not a or not b:
                return
            if a == b:
                return
            if [a, b] not in self.rules:
                self.rules.append([a, b])
                save_rules(self.rules)
                set_btn()
            n = self._apply_rule_in_text(a, b)      # 正文里已说完的也跟着改
            if n:
                self._status(f'词库已加，正文同步改了 {n} 处「{self._short(a, 8)}」→「{self._short(b, 8)}」', BRAND)
            e1.delete(0, 'end')
            e2.delete(0, 'end')
            refresh()

        def delete():
            sel = lb.curselection()
            if sel:
                i = sel[0]
                self.rules.pop(i)
                save_rules(self.rules)
                set_btn()
                refresh(to_bottom=True)        # 删完回到底部（不跳最上面）
                try:
                    j = min(i, len(self.rules) - 1)
                    if j >= 0:
                        lb.selection_set(j)
                        lb.activate(j)
                        lb.see(j)
                        lb.yview_moveto(1.0)
                except Exception:
                    pass

        tk.Button(row, text='添加', command=add, bg=BRAND, fg='#FFFFFF',
                  font=(*FONT, 10, 'bold'), relief='flat').pack(side='left', padx=6)
        tk.Button(win, text='删除选中', command=delete, bg=ACCENT, fg='#FFFFFF',
                  font=(*FONT, 10, 'bold'), relief='flat').pack(pady=(0, 8))

    # ---------- 键盘 / 动画 ----------
    def _bind_keys(self):
        def esc(e):
            self._close_popup()
            self._close_fix_prompt()
            if self._maximized:
                self._toggle_max()
        self.bind('<Escape>', esc)

    def _tick(self):
        wave_bottom = self.H - 82          # 面板脚底 y2-12（之前写死 538，窗口高度变了就跑位）
        if self.rec and self.state_ == "recording":
            lv = min(1.0, getattr(self.recorder, "level", 0.0) * 14)
            for i, it in enumerate(self.wave):
                x1, _, x2, _ = self.c.coords(it)
                hh = max(2, int(2 + lv * 12 * (0.4 + 0.6 * abs(math.sin(i * 0.7 + time.time() * 8)))))
                self.c.coords(it, x1, wave_bottom - hh, x2, wave_bottom)
                self.c.itemconfig(it, fill=random.choice(['#D97970', ACCENT, ACCENT_L]))
            try:
                el = int(time.time() - self._rec_t0)
                self.c.itemconfig(self.ids['hud'], text=f'● 录音中 · {el//60:02d}:{el%60:02d}')
            except Exception:
                pass
        else:
            for it in self.wave:
                self.c.itemconfig(it, fill=_sk('#AFC0D4'))
        self.after(140, self._tick)

    def _on_close(self):
        try:
            if self.recorder.stream is not None:
                self.recorder.stop()
        except Exception:
            pass
        self.destroy()


if __name__ == '__main__':
    BusinessVoice().mainloop()
