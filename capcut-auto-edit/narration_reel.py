"""ナレーション動画型（縦 1080x1920）
AI音声のナレーションに合わせて動画素材をつなぎ、話している内容をテロップで見せるリール。
最初はイトコー様（シンケンスタイルに学ぶ上質な木の家）用に作った。

使い方:
  python narration_reel.py 台本.csv 素材フォルダ "CapCutのプロジェクト名" --folder 作品フォルダ名
  （--gothic を付けると、テロップとサムネの書体がゴシックになる）
  （--no-voice を付けると、AIの声を入れない。カットの長さは作ってある声に合わせたまま）
  （--rec フォルダ を付けると、自分で録った声（01.wav〜、1文ずつ）をAIの声の代わりに入れる）
  （--config 設定.json で、上の見出し・サムネの地域名・読み方などを作品ごとに変える）

台本の列:
  動画      素材フォルダ内の動画（ナレCTAは動画でも写真でもよい）
  開始,終了 その動画の使ってよい範囲（秒）。カットはこの範囲から切り出し、はみ出さない
            ナレCTAの動画では、くり返す区間（ここから流し、終了まで来たら開始に戻る）
  種類      ナレ表紙（最初のつかみ）／ナレシーン／ナレCTA
  テキスト  テロップ。改行は「／」、【】で囲んだ言葉は色を変えて強調
  ナレーション 読み上げる文。素材フォルダの「ナレーション」に AI音声（01.wav, 02.wav…）を作って並べる
"""
import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capcut_gen as cg  # noqa: E402

W, H = cg.W, cg.H
SEC = cg.SEC

VOICE = {"name": "ja-JP-NanamiNeural", "rate": "+3%", "pitch": "-2Hz",  # 自然な女性の声。少しゆっくり、落ち着いた高さ
         # "capcut"：AI音声は置かず、CapCutの「テキスト読み上げ」で声を当てる用の見えない文字を置く
         # （カットの長さはAI音声の長さで決める）。"edge"：AI音声をそのまま置く
         "mode": "edge",
         # "aivis"：無料の音声合成ソフト AivisSpeech のエンジン（PCで起動、localhost:10101）で作る
         "engine": "aivis", "aivis_speaker": 808373283,  # ほのか・ふつう（リアボVC。ACML 1.0＝商用可・クレジット任意）
         "aivis_speed": 1.0, "aivis_intonation": 0.8, "aivis_pitch": 0.0}  # 抑揚は控えめ（トーンが変に上下しない）
NARR = {"lead": 0.2, "tail": 0.45, "min_cut": 2.0, "cta_tail": 0.8, "first_lead": 0.15, "min_speed": 0.75,
        # 文と文の間：聞きやすいよう、ほんの少し空ける。見どころと締めは少し長めに見せる（強弱）
        "tail_by_kind": {"ナレシーン": 0.35, "ナレ強調": 0.6, "ナレ締め": 0.9, "ナレ表紙": 0.5}}
TRANS = 400_000  # カットの切り替え（ミックス）の長さ
REEL = {
    "font_weight": (700, 800),  # 小さい行・大きい行の太さ（Noto Sans JP）
    "small": 54, "big": 76, "accent": (255, 214, 140),
    "emph_scale": 1.32,  # 【】の言葉の大きさ（白のまま大きくして強調）
    "caption_y": 0.60,  # テロップの中心の高さ。下はリールの説明文がかぶるので少し上に
    "halo": 0.25, "halo_grow": 3, "halo_blur": 8,  # 文字のまわりの薄い影（四角なしの文字だけ）
    "drop": {"dx": 3, "dy": 4, "blur": 6, "alpha": 0.6},  # 右下に落ちる影（四角なしの文字だけ）
    "box": {"alpha": 0.30, "pad_x": 26, "pad_y": 12},  # 文字の裏の薄い四角（濃さ・左右と上下の余白）
    "label": "シンケンスタイルに学ぶ　上質な木の家",  # 上に出し続ける小さい見出し（空なら出さない）
}
TIMING = {"line2": 0.14, "fade_in": 350_000, "fade_out": 300_000}


# ---- 音声 ---------------------------------------------------------------------------

def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True).stdout
    return float(out)


# AivisSpeech の読み方の辞書：{"書き方": ("読み（カタカナ）", アクセントの位置。0は平板)}
# 「家づくり」を「やずくり」、「冊子」を「サッシ」のアクセントで読む、などの崩れを防ぐ
AIVIS_DICT = {
    "シンケンスタイル": ("シンケンスタイル", 6),
    "シンケン": ("シンケン", 1),
    "家づくり": ("イエヅクリ", 3),
    "冊子": ("サッシ", 0),
    "年月": ("ネンゲツ", 1),        # 「としつき」でなく「ねんげつ」
    "雨の日": ("アメノヒ", 1),      # 標準語の「ア↓メノヒ」
    "ウッドデッキ": ("ウッドデッキ", 4),
}


def make_voice_aivis(rows, folder):
    """AivisSpeech Engine で1行ずつ声を作る。前後に自然な間（息継ぎの長さ）を付け、端をやわらかくフェード"""
    import json
    import urllib.parse
    import urllib.request
    import wave
    import numpy as np
    base = "http://127.0.0.1:10101"
    out_dir = os.path.join(folder, "ナレーション")
    os.makedirs(out_dir, exist_ok=True)
    texts = [(r.get("ナレーション") or "").strip() for r in rows]
    key = "aivis|" + "|".join(str(VOICE[k]) for k in ("aivis_speaker", "aivis_speed", "aivis_intonation", "aivis_pitch"))
    paths = [os.path.join(out_dir, f"{i + 1:02d}.wav") if t else None for i, t in enumerate(texts)]

    def post(path, data=None):
        req = urllib.request.Request(base + path, data=data, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()

    # 読み間違い・アクセントの崩れを防ぐ単語（読み方とアクセントの位置）をエンジンに登録する
    have = json.loads(urllib.request.urlopen(base + "/user_dict", timeout=30).read())
    def _norm(s):  # エンジンは全角に直して保存するので、比べるときは半角にそろえる
        return unicodedata.normalize("NFKC", s or "")
    have_by_surface = {_norm(w.get("surface")): (uid, w) for uid, w in have.items()}
    for surface, (yomi, accent) in AIVIS_DICT.items():
        q = urllib.parse.urlencode({"surface": surface, "pronunciation": yomi, "accent_type": accent,
                                    "word_type": "PROPER_NOUN", "priority": 10})
        found = have_by_surface.get(_norm(surface))
        if found:
            uid, w = found
            if w.get("accent_type") == accent and w.get("pronunciation") == yomi:
                continue
            # 読みやアクセントを変えたときは、登録済みの単語を書き換える
            req = urllib.request.Request(base + f"/user_dict_word/{uid}?{q}", method="PUT")
            urllib.request.urlopen(req, timeout=30).read()
            continue
        post(f"/user_dict_word?{q}")
    key += "|dict:" + ",".join(f"{a}={b[0]}{b[1]}" for a, b in sorted(AIVIS_DICT.items()))

    for t, p in zip(texts, paths):
        if not p:
            continue
        stamp = p + ".txt"
        k = key + "|" + t
        if os.path.exists(p) and os.path.exists(stamp) and open(stamp, encoding="utf-8").read() == k:
            continue
        sid = VOICE["aivis_speaker"]
        q = json.loads(post(f"/audio_query?text={urllib.parse.quote(t)}&speaker={sid}"))
        q.update({"speedScale": VOICE["aivis_speed"], "intonationScale": VOICE["aivis_intonation"],
                  "pitchScale": VOICE["aivis_pitch"], "prePhonemeLength": 0.05, "postPhonemeLength": 0.25,
                  "outputSamplingRate": 48000, "outputStereo": False})
        raw = p + ".raw.wav"
        open(raw, "wb").write(post(f"/synthesis?speaker={sid}", json.dumps(q).encode("utf-8")))
        with wave.open(raw) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
        os.remove(raw)
        fi, fo = int(0.01 * sr), int(0.1 * sr)
        x[:fi] *= np.linspace(0, 1, fi)
        x[-fo:] *= np.linspace(1, 0, fo)
        with wave.open(p, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
        open(stamp, "w", encoding="utf-8").write(k)
    return paths


def make_voice(rows, folder):
    """全文を1回で読み上げて（文から文への抑揚が自然につながる）、行ごとに切り出したwavにする。
    切る位置は読み上げの「文の区切り」情報から決め、語尾の余韻を少し残してやわらかく消す"""
    if VOICE.get("engine") == "aivis":
        return make_voice_aivis(rows, folder)
    import json
    import re
    import wave
    import edge_tts
    import numpy as np
    out_dir = os.path.join(folder, "ナレーション")
    os.makedirs(out_dir, exist_ok=True)
    texts = [(r.get("ナレーション") or "").strip() for r in rows]
    key = f"full|{VOICE['name']}|{VOICE['rate']}|{VOICE.get('pitch')}|" + "\n".join(texts)
    stamp = os.path.join(out_dir, "full.txt")
    paths = [os.path.join(out_dir, f"{i + 1:02d}.wav") if t else None for i, t in enumerate(texts)]
    if os.path.exists(stamp) and open(stamp, encoding="utf-8").read() == key and all(
            p is None or os.path.exists(p) for p in paths):
        return paths

    full_mp3 = os.path.join(out_dir, "full.mp3")
    events = []

    async def gen():
        com = edge_tts.Communicate("".join(t for t in texts if t), VOICE["name"], rate=VOICE["rate"],
                                   pitch=VOICE.get("pitch", "+0Hz"), boundary="SentenceBoundary")
        with open(full_mp3, "wb") as f:
            async for chunk in com.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "SentenceBoundary":
                    events.append((chunk["offset"] / 1e7, (chunk["offset"] + chunk["duration"]) / 1e7, chunk["text"]))

    asyncio.run(gen())
    sr = 48000
    full_wav = os.path.join(out_dir, "full.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", full_mp3, "-ac", "1", "-ar", str(sr), full_wav], check=True)
    with wave.open(full_wav) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    # 行ごとの文の数（「。」などで区切る）に合わせて、文の区切りを行にまとめる
    k = 0
    spans = []
    for t in texts:
        n = len([s for s in re.split(r"[。！？!?]", t) if s.strip()]) if t else 0
        if n == 0:
            spans.append(None)
            continue
        group = events[k:k + n]
        k += n
        spans.append((group[0][0], group[-1][1]))
    # 切り出し：文の頭の少し前から、語尾の余韻を少し残したところまで。前後はやわらかくフェード
    pre, post = 0.06, 0.22
    for i, (p, sp) in enumerate(zip(paths, spans)):
        if not p or not sp:
            continue
        # 区切り情報には文のあとの間も含まれるので、実際に声がある範囲を音量で調べる
        lo, hi = int(sp[0] * sr), min(len(x), int(sp[1] * sr))
        win = int(0.02 * sr)
        env = np.array([np.abs(x[j:j + win]).max() if j + win <= hi else 0 for j in range(lo, hi, win)])
        thr = max(env.max() * 0.03, 60) if len(env) else 0
        loud = np.nonzero(env > thr)[0]
        if len(loud):
            s0, s1 = lo + loud[0] * win, lo + (loud[-1] + 1) * win
        else:
            s0, s1 = lo, hi
        a = max(0, s0 - int(pre * sr))
        b = min(len(x), s1 + int(post * sr), hi)
        seg = x[a:b].copy()
        fi, fo = int(0.015 * sr), int(0.12 * sr)
        seg[:fi] *= np.linspace(0, 1, fi)
        seg[-fo:] *= np.linspace(1, 0, fo)
        with wave.open(p, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(np.clip(seg, -32768, 32767).astype("<i2").tobytes())
    json.dump({"events": events}, open(os.path.join(out_dir, "full_events.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    open(stamp, "w", encoding="utf-8").write(key)
    return paths


def add_audio(draft, path, start, dur, track_no, volume=1.0, track="voice"):
    """音声トラックに音を置く（CapCutの「音声を抽出」と同じ形）"""
    total = int(duration(path) * SEC)
    mid = cg.uid()
    mat = {
        "app_id": 0, "category_id": "", "category_name": "local", "check_flag": 1,
        "copyright_limit_type": "none", "duration": total, "effect_id": "", "formula_id": "", "id": mid,
        "intensifies_path": "", "is_ai_clone_tone": False, "is_text_edit_overdub": False, "is_ugc": False,
        "local_material_id": mid.lower(), "music_id": mid.lower(), "name": os.path.basename(path),
        "path": path.replace("\\", "/"), "query": "", "request_id": "", "resource_id": "", "search_id": "",
        "source_from": "", "source_platform": 0, "team_id": "", "text_id": "", "tone_category_id": "",
        "tone_category_name": "", "tone_effect_id": "", "tone_effect_name": "", "tone_platform": "",
        "tone_second_category_id": "", "tone_second_category_name": "", "tone_speaker": "", "tone_type": "",
        "type": "extract_music", "video_id": "", "wave_points": [],
    }
    draft._add("audios", mat)
    dur = min(dur, total)
    refs = [
        draft._add("speeds", {"id": cg.uid(), "type": "speed", "mode": 0, "speed": 1.0, "curve_speed": None}),
        draft._add("placeholder_infos", {"id": cg.uid(), "type": "placeholder_info", "meta_type": "none",
                                         "res_path": "", "res_text": "", "error_path": "", "error_text": ""}),
        draft._add("audio_fades", {"id": cg.uid(), "type": "audio_fade", "fade_type": 0,
                                   "fade_in_duration": 0, "fade_out_duration": 0}),
        draft._add("beats", {"id": cg.uid(), "type": "beats", "mode": 404, "gear": 404, "gear_count": 0,
                             "enable_ai_beats": False, "user_beats": [], "user_delete_ai_beats": None,
                             "ai_beats": {"beat_speed_infos": [], "beats_path": "", "beats_url": "",
                                          "melody_path": "", "melody_percents": [0.0], "melody_url": ""}}),
        draft._add("sound_channel_mappings", {"id": cg.uid(), "type": "none", "audio_channel_mapping": 0,
                                              "is_config_open": False}),
        draft._add("vocal_separations", {"id": cg.uid(), "type": "vocal_separation", "choice": 0,
                                         "removed_sounds": [], "time_range": None, "production_path": "",
                                         "final_algorithm": "", "enter_from": ""}),
    ]
    seg = cg.base_segment(mid, start, dur, refs, 0, 0, track_no)
    seg.update({"clip": None, "uniform_scale": None, "hdr_settings": None, "source_timerange": cg.tr(0, dur),
                "volume": volume, "last_nonzero_volume": volume})
    if not hasattr(draft, "audio_tracks"):
        draft.audio_tracks = {}
    if track not in draft.audio_tracks:
        draft.audio_tracks[track] = draft._track("audio")
    draft.audio_tracks[track]["segments"].append(seg)


# ---- 効果音（控えめな音を、その場で合成して作る） ------------------------------------
SFX = {"on": True, "chime": 0.22, "tap": 0.45, "tap_at": 0.68}  # 音量（1.0が元の大きさ）


def _write_wav(path, x, sr=48000):
    import wave
    import numpy as np
    x = np.clip(x, -1, 1)
    data = (np.stack([x, x], 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data)


def make_sfx(folder, sr=48000):
    """切り替えの「スッ」、つかみのチャイム、CTAのタップ音を作る"""
    import numpy as np
    rng = np.random.default_rng(7)
    out = {}
    # スッ：ノイズを、低い音から高い音へ動くフィルターに通し、ふくらんで消える音量にする
    n = int(0.7 * sr)
    t = np.arange(n) / sr
    noise = rng.standard_normal(n)
    y, lp = np.zeros(n), 0.0
    for k in range(n):
        a = 0.02 + 0.25 * (t[k] / 0.7) ** 1.5  # 少しずつ明るく
        lp += a * (noise[k] - lp)
        y[k] = lp
    env = np.sin(np.pi * np.clip(t / 0.7, 0, 1)) ** 2
    y = y * env
    out["whoosh"] = y / (np.abs(y).max() + 1e-9) * 0.5
    # つかみの音：低めの1音だけ、すぐ消えるやわらかい音（ピアノの弱音のような）
    n = int(1.0 * sr)
    t = np.arange(n) / sr
    f0 = 659.3
    e = np.exp(-t * 4.5) * (1 - np.exp(-t * 120))
    y = e * (np.sin(2 * np.pi * f0 * t) + 0.12 * np.sin(2 * np.pi * f0 * 2 * t))
    out["chime"] = y / np.abs(y).max() * 0.4
    # タップ：短くて丸い「ポッ」
    n = int(0.2 * sr)
    t = np.arange(n) / sr
    f = 900 * np.exp(-t * 18) + 300
    y = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 40)
    out["tap"] = y / np.abs(y).max() * 0.5
    paths = {}
    for k, v in out.items():
        p = os.path.join(folder, f"sfx_{k}.wav")
        _write_wav(p, v, sr)
        paths[k] = p
    return paths


# ---- BGM（著作権の心配がないよう、その場で作曲・合成する） ------------------------------
BGM = {"on": True, "volume": 0.30, "bpm": 80, "fade_in": 1.5, "fade_out": 2.5,
       "style": "felt", "simple": True, "felt_bpm": 66}  # "guitar"：ギター / "epiano"：エレピ。simple＝分散和音なしの静かな形
# 落ち着いた4和音の進行（Cmaj7 → Am7 → Fmaj7 → G6）。音名はMIDI番号
BGM_CHORDS = [[48, 55, 59, 64, 67], [45, 52, 55, 60, 64], [41, 48, 52, 57, 60], [43, 50, 55, 59, 64]]


def make_bgm(path, seconds, sr=44100):
    """エレピの和音と分散和音、やわらかいパッドとベースに、残響をかけたゆったりした曲"""
    import numpy as np
    rng = np.random.default_rng(3)
    n = int((seconds + 3) * sr)
    L, R = np.zeros(n), np.zeros(n)
    beat = 60 / BGM["bpm"]
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)

    def epiano(f, dur, vel):
        t = np.arange(int(dur * sr)) / sr
        idx = 1.6 * np.exp(-t * 3.0)  # 打った瞬間だけ明るく、すぐ丸くなる
        tone = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
        tone += 0.18 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 2)
        env = (1 - np.exp(-t * 400)) * np.exp(-t * 1.1)
        return tone * env * vel

    def put(buf, x, at):
        i = int(at * sr)
        j = min(n, i + len(x))
        if i < n:
            buf[i:j] += x[: j - i]

    bar = 4 * beat
    k = 0
    t0 = 0.0
    while t0 < seconds + bar:
        ch = BGM_CHORDS[k % len(BGM_CHORDS)]
        # 和音（小節の頭、左右に少し広げる）
        for m in ch[1:4]:
            x = epiano(hz(m), bar * 1.4, 0.10)
            put(L, x * 1.1, t0 + rng.uniform(0, 0.02))
            put(R, x * 0.9, t0 + rng.uniform(0, 0.02))
        # ベース（やわらかいサイン）
        tb = np.arange(int(bar * sr)) / sr
        b = np.sin(2 * np.pi * hz(ch[0] - 12) * tb) * (1 - np.exp(-tb * 30)) * np.exp(-tb * 0.6) * 0.11
        put(L, b, t0)
        put(R, b, t0)
        if BGM.get("simple"):
            # シンプル：分散和音はやめ、小節の真ん中にやさしく1音だけ
            x = epiano(hz(ch[3] + 12), bar * 0.9, 0.04)
            at = t0 + 2 * beat + rng.uniform(0, 0.015)
            put(L, x * 0.8, at)
            put(R, x, at + 0.01)
            arp = []
        else:
            # 分散和音（8分音符、1オクターブ上を小さく）
            arp = [ch[2] + 12, ch[3] + 12, ch[4] + 12, ch[3] + 12]
        for s8 in (range(8) if arp else []):
            if s8 in (0, 5):
                continue  # 少し間を空けて機械っぽさを減らす
            m = arp[s8 % 4]
            x = epiano(hz(m), beat * 1.5, 0.045 * rng.uniform(0.75, 1.0))
            at = t0 + s8 * beat / 2 + rng.uniform(-0.01, 0.015)
            put(L if s8 % 2 else R, x, at)
            put(R if s8 % 2 else L, x * 0.5, at + 0.012)
        # パッド（ゆっくり立ち上がる、少しずらした音の重なり）
        tp = np.arange(int(bar * 1.3 * sr)) / sr
        envp = np.minimum(1, tp / 1.2) * np.minimum(1, (bar * 1.3 - tp) / 1.0)
        for m in ch[1:4]:
            for det, side in ((-0.15, L), (0.15, R)):
                f = hz(m) * 2 ** (det / 12)
                put(side, np.sin(2 * np.pi * f * tp) * envp * 0.022, t0)
        t0 += bar
        k += 1
    # 残響：減衰するノイズを畳み込む
    ir_n = int(2.2 * sr)
    ti = np.arange(ir_n) / sr
    out = []
    for ch_, seed in ((L, 1), (R, 2)):
        ir = np.random.default_rng(seed).standard_normal(ir_n) * np.exp(-ti * 2.6)
        ir[0] = 0
        size = 1 << int(np.ceil(np.log2(n + ir_n)))
        wet = np.fft.irfft(np.fft.rfft(ch_, size) * np.fft.rfft(ir, size), size)[:n]
        wet *= 0.9 * np.abs(ch_).max() / (np.abs(wet).max() + 1e-9)
        y = ch_ * 0.75 + wet * 0.45
        # 高い音を少し丸める
        y = np.convolve(y, np.ones(6) / 6, mode="same")
        out.append(y)
    L, R = out
    m = int(seconds * sr)
    L, R = L[:m], R[:m]
    t = np.arange(m) / sr
    fade = np.minimum(1, t / BGM["fade_in"]) * np.minimum(1, (seconds - t) / BGM["fade_out"])
    L, R = L * fade, R * fade
    peak = max(np.abs(L).max(), np.abs(R).max())
    L, R = L / peak * 0.8, R / peak * 0.8
    import wave
    data = (np.stack([L, R], 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data)
    return path


def _pluck(f, dur, sr, vel, rng, bright=0.5):
    """弦をはじいた音（カープラス・ストロング法）。1周期ずつまとめて計算して速くする"""
    import numpy as np
    n = int(dur * sr)
    N = max(2, int(round(sr / f)))
    y = np.zeros(n + N + 1)
    burst = rng.uniform(-1, 1, N)
    # はじく強さで明るさを変える（ノイズを少しならして、やわらかい音に）
    for _ in range(int(6 - 4 * bright)):  # はじいた瞬間のノイズをならして、やわらかい音に
        burst = 0.5 * (burst + np.roll(burst, 1))
    burst -= burst.mean()
    y[:N] = burst
    decay = 0.996
    k = N
    while k < n + N:
        e = min(k + N, n + N)
        a = y[k - N:e - N]
        b = y[k - N - 1:e - N - 1] if k - N - 1 >= 0 else np.concatenate(([0.0], y[k - N:e - N - 1]))
        y[k:e] = decay * 0.5 * (a + b)
        k = e
    out = y[:n] * vel
    env = np.minimum(1, (n - np.arange(n)) / (0.08 * sr))  # 最後だけ少しフェード
    return out * env


def make_bgm_guitar(path, seconds, sr=44100):
    """アコースティックギターの指弾き（ゆったり76BPM）に、ごく薄いパッド。C → G/B → Am → F"""
    import numpy as np
    import wave
    rng = np.random.default_rng(11)
    n = int((seconds + 3) * sr)
    L, R = np.zeros(n), np.zeros(n)
    beat = 60 / 76
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    # 低音（親指）と、上の3音（人差し指・中指・薬指）
    chords = [(36, [55, 60, 64]), (35, [55, 59, 62]), (33, [57, 60, 64]), (29, [57, 60, 65])]
    pattern = [("b", 0), (2, 0.5), (1, 1.0), (2, 1.5), ("b2", 2.0), (2, 2.5), (1, 3.0), (0, 3.5)]

    def put(buf, x, at):
        i = int(at * sr)
        j = min(n, i + len(x))
        if 0 <= i < n:
            buf[i:j] += x[: j - i]

    t0, k = 0.0, 0
    while t0 < seconds + 4 * beat:
        bass, top = chords[k % 4]
        for which, pos in pattern:
            at = t0 + pos * beat + rng.normal(0, 0.008)  # 手で弾いたような、わずかなずれ
            if which in ("b", "b2"):
                m = bass + (12 if which == "b" else 19)
                x = _pluck(hz(m), 3.0, sr, 0.55 * rng.uniform(0.85, 1.0), rng, 0.3)
                put(L, x * 0.9, at)
                put(R, x * 0.8, at)
            else:
                m = top[which]
                x = _pluck(hz(m), 2.5, sr, 0.32 * rng.uniform(0.75, 1.0), rng, 0.6)
                pan = 0.35 + 0.3 * (which / 2)
                put(L, x * (1 - pan), at)
                put(R, x * pan, at + 0.004)
        # ごく薄いパッド（和音を後ろで支える）
        tp = np.arange(int(4 * beat * 1.2 * sr)) / sr
        envp = np.minimum(1, tp / 1.5) * np.minimum(1, (4 * beat * 1.2 - tp) / 1.2)
        for m in top:
            pad = np.sin(2 * np.pi * hz(m - 12) * tp) * envp * 0.018
            put(L, pad, t0)
            put(R, pad, t0)
        t0 += 4 * beat
        k += 1
    # 部屋の響き：短い残響
    ir_n = int(1.4 * sr)
    ti = np.arange(ir_n) / sr
    outs = []
    for ch, seed in ((L, 5), (R, 6)):
        ir = np.random.default_rng(seed).standard_normal(ir_n) * np.exp(-ti * 4.0)
        ir[0] = 0
        size = 1 << int(np.ceil(np.log2(n + ir_n)))
        wet = np.fft.irfft(np.fft.rfft(ch, size) * np.fft.rfft(ir, size), size)[:n]
        wet *= 0.8 * np.abs(ch).max() / (np.abs(wet).max() + 1e-9)
        y = ch * 0.85 + wet * 0.25
        # 高い音をなだらかに落として、温かい音にする（3kHzあたりから下げる）
        Y = np.fft.rfft(y, size)
        fr = np.fft.rfftfreq(size, 1 / sr)
        Y *= 1 / (1 + (fr / 3000) ** 4)
        Y *= np.where(fr < 60, (fr / 60) ** 2, 1)  # こもった低音も少し整理
        outs.append(np.fft.irfft(Y, size)[:n])
    L, R = outs
    m = int(seconds * sr)
    L, R = L[:m], R[:m]
    t = np.arange(m) / sr
    fade = np.minimum(1, t / BGM["fade_in"]) * np.minimum(1, (seconds - t) / BGM["fade_out"])
    L, R = L * fade, R * fade
    peak = max(np.abs(L).max(), np.abs(R).max())
    L, R = L / peak * 0.8, R / peak * 0.8
    data = (np.stack([L, R], 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data)
    return path


def make_bgm_felt(path, seconds, sr=44100):
    """フェルトピアノ（ハンマーをやわらかくした、こもった温かいピアノ）と、ゆっくり息づくパッド。
    和音は Fmaj9 → Em7 → Dm9 → Cmaj7 をゆったり。メロディはまばらに数音だけ。長めの残響で空気感を出す"""
    import numpy as np
    import wave
    rng = np.random.default_rng(21)
    n = int((seconds + 4) * sr)
    L, R = np.zeros(n), np.zeros(n)
    beat = 60 / BGM.get("felt_bpm", 66)
    bar = 4 * beat
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    chords = [(41, [57, 60, 64, 67]), (40, [55, 59, 62, 67]), (38, [57, 60, 64, 65]), (36, [55, 59, 64, 67])]
    melody = [(76, 2.0), (74, 2.0), (72, 2.5), (71, 1.5)]  # 各小節で1音だけ（音の高さ, 拍）

    def felt(f, dur, vel):
        t = np.arange(int(dur * sr)) / sr
        out = np.zeros_like(t)
        for k, amp in ((1, 1.0), (2, 0.45), (3, 0.22), (4, 0.11), (5, 0.05)):
            fk = f * k * (1 + 0.0004 * k * k)  # 弦のわずかなずれ
            out += amp * np.sin(2 * np.pi * fk * t) * np.exp(-t * (0.9 + 1.4 * k))
        env = (1 - np.exp(-t * 160)) * np.exp(-t * 0.55)
        return out * env * vel

    def put(buf, x, at):
        i = int(at * sr)
        j = min(n, i + len(x))
        if 0 <= i < n:
            buf[i:j] += x[: j - i]

    t0, k = 0.0, 0
    while t0 < seconds + bar:
        bass, top = chords[k % 4]
        # 和音：低い音から順に、少しずつずらして鳴らす（手で弾いたような柔らかさ）
        put(L, felt(hz(bass), bar * 1.6, 0.20) * 0.9, t0)
        put(R, felt(hz(bass), bar * 1.6, 0.20) * 0.8, t0 + 0.01)
        for j, m in enumerate(top):
            x = felt(hz(m), bar * 1.5, 0.085 * rng.uniform(0.85, 1.0))
            at = t0 + 0.05 + j * 0.06 + rng.uniform(0, 0.02)
            put(L, x * (1.1 - 0.15 * j), at)
            put(R, x * (0.8 + 0.15 * j), at + 0.006)
        # まばらなメロディ
        m, pos = melody[k % 4]
        if k % 2 == 1 or k > 3:
            x = felt(hz(m), bar, 0.07)
            put(L, x * 0.9, t0 + pos * beat)
            put(R, x, t0 + pos * beat + 0.008)
        # パッド：ゆっくりふくらんで消える、少しずらした2つの音
        tp = np.arange(int(bar * 1.4 * sr)) / sr
        envp = np.sin(np.pi * np.clip(tp / (bar * 1.4), 0, 1)) ** 1.5
        trem = 1 + 0.08 * np.sin(2 * np.pi * 0.25 * tp)
        for m in top[:3]:
            for det, side in ((-0.08, L), (0.08, R)):
                f = hz(m - 12) * 2 ** (det / 12)
                put(side, np.sin(2 * np.pi * f * tp) * envp * trem * 0.016, t0 - 0.3)
        t0 += bar
        k += 1
    # 長めの残響と、高い音のロールオフで、やわらかく空気感のある音に
    ir_n = int(3.0 * sr)
    ti = np.arange(ir_n) / sr
    outs = []
    for ch, seed in ((L, 31), (R, 32)):
        ir = np.random.default_rng(seed).standard_normal(ir_n) * np.exp(-ti * 2.0)
        ir[: int(0.02 * sr)] = 0  # 響きの立ち上がりを少し遅らせる（部屋の広さ）
        size = 1 << int(np.ceil(np.log2(n + ir_n)))
        wet = np.fft.irfft(np.fft.rfft(ch, size) * np.fft.rfft(ir, size), size)[:n]
        wet *= 0.9 * np.abs(ch).max() / (np.abs(wet).max() + 1e-9)
        y = ch * 0.7 + wet * 0.5
        Y = np.fft.rfft(y, size)
        fr = np.fft.rfftfreq(size, 1 / sr)
        Y *= 1 / (1 + (fr / 4200) ** 4)
        Y *= np.where(fr < 70, (fr / 70) ** 2, 1)
        outs.append(np.fft.irfft(Y, size)[:n])
    L, R = outs
    m = int(seconds * sr)
    L, R = L[:m], R[:m]
    t = np.arange(m) / sr
    fade = np.minimum(1, t / 2.0) * np.minimum(1, (seconds - t) / 3.0)
    L, R = L * fade, R * fade
    peak = max(np.abs(L).max(), np.abs(R).max())
    L, R = L / peak * 0.8, R / peak * 0.8
    data = (np.stack([L, R], 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data)
    return path

# ---- テロップ -----------------------------------------------------------------------

# テロップ・サムネの日本語の書体："mincho"＝明朝（Noto Serif JP）、"gothic"＝ゴシック（Noto Sans JP）。
# コマンドに --gothic を付けるとゴシックになる
FONT_STYLE = "mincho"
# 明朝のときの調整：細くする量・タイトル（サムネ・冒頭）の大きさの倍率
MINCHO = {"lighter": 100, "title_scale": 0.88, "title_lighter": 100, "foot_gap": 30}  # title_lighter：タイトルだけさらに細く
# ゴシックのときの調整：大きさの倍率・細くする量・いちばん細い太さ
GOTHIC = {"scale": 0.92, "lighter": 200, "min_weight": 500,
          "box": {"pad_x": 30, "pad_y": 18},
          "foot_gap": 30}  # サムネ・冒頭のタイトルと地域名の枠のあいだを広げる量  # 文字の裏の四角の余白（ゴシックは上下を少し広く）
# --no-voice を付けると、AIの声は入れない（自分で声を録って入れる用）。
# カットの長さは、作ってある声の長さに合わせたまま（テロップの間も同じ）
NO_VOICE = False
# --rec フォルダ を付けると、そのフォルダの 01.wav, 02.wav … （自分で録った声を1文ずつに分けたもの）を
# AIの声の代わりに入れる。カットの長さはAIの声に合わせたまま、各文の頭（テロップが出るところ）から読み始める
REC_DIR = None


def _jp(size, weight=700):
    """テロップの文字：ふだんは太めの明朝（Noto Serif JP。参考の伸びている投稿に近い見た目）"""
    weight = max(200, min(900, int(weight)))
    if FONT_STYLE == "gothic":
        # ゴシックは明朝より大きく太く見えるので、少し小さく・細くして、こぎれいに見せる
        g = GOTHIC
        return cg._heavy(int(size * g["scale"]), max(g["min_weight"], weight - g["lighter"]))
    return cg._serif(int(size), max(400, weight - MINCHO["lighter"]))


def _parts(line):
    """「【】」で囲んだところを強調として分ける → [(文字, 強調か), ...]"""
    out, buf, hi = [], "", False
    for c in line:
        if c in "【】":
            if buf:
                out.append((buf, hi))
            buf, hi = "", c == "【"
        else:
            buf += c
    if buf:
        out.append((buf, hi))
    return out


def _halo_layer(mask, color_mask=None, box=True):
    """白文字の透明画像。box=True：文字の裏に薄い四角（影なし）。box=False：四角なしで、文字の裏に影"""
    from PIL import Image, ImageDraw, ImageFilter
    base = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    bb = mask.getbbox()
    if box and bb:
        b = REEL["box"]
        ImageDraw.Draw(base).rectangle((bb[0] - b["pad_x"], bb[1] - b["pad_y"], bb[2] + b["pad_x"], bb[3] + b["pad_y"]),
                                       fill=(0, 0, 0, int(255 * b["alpha"])))
        tx = Image.new("RGBA", mask.size, (255, 255, 255, 0))
        tx.putalpha(mask)
        return Image.alpha_composite(base, tx)
    halo = mask.filter(ImageFilter.MaxFilter(REEL["halo_grow"] * 2 + 1))
    halo = halo.filter(ImageFilter.GaussianBlur(REEL["halo_blur"])).point(lambda v: int(v * REEL["halo"]))
    img = Image.new("RGBA", mask.size, (10, 8, 6, 0))
    img.putalpha(halo)
    img = Image.alpha_composite(base, img)
    # 右下に落ちる影（参考の投稿のように、文字がくっきり浮いて見える）
    d = REEL["drop"]
    drop = mask.filter(ImageFilter.GaussianBlur(d["blur"])).point(lambda v: int(v * d["alpha"]))
    drop = drop.transform(mask.size, Image.AFFINE, (1, 0, -d["dx"], 0, 1, -d["dy"]))
    sh = Image.new("RGBA", mask.size, (8, 6, 4, 0))
    sh.putalpha(drop)
    img = Image.alpha_composite(img, sh)
    tx = Image.new("RGBA", mask.size, (255, 255, 255, 0))
    tx.putalpha(mask)
    img = Image.alpha_composite(img, tx)
    if color_mask is not None:
        col = Image.new("RGBA", mask.size, (*REEL["accent"], 0))
        col.putalpha(color_mask)
        img = Image.alpha_composite(img, col)
    return img


def _swoosh(mask, x0, x1, y, thick=6.0):
    """筆で払ったような、なめらかな線。両端は細く、少し右寄りが一番太い。ゆるく弧を描いて右上へ抜ける。
    4倍の大きさで描いてから縮め、ふちのギザギザを消す"""
    import math
    from PIL import Image, ImageChops, ImageDraw
    S = 4
    pad = 30
    bw, bh = int((x1 - x0) + pad * 2), 90
    big = Image.new("L", (bw * S, bh * S), 0)
    n = 120
    top, bot = [], []
    for k in range(n + 1):
        u = k / n
        cx = pad + (x1 - x0) * u
        cy = bh * 0.55 - 10 * math.sin(math.pi * u) * 0.9 - 9 * u  # ゆるい弧で、右へ行くほど少し上がる
        half = thick * (math.sin(math.pi * min(1, u * 1.08)) ** 0.7) * (0.55 + 0.45 * u)
        # 線の向きに直角な方向へ太さをとる
        du = 1 / n
        dx = (x1 - x0) * du
        dy = (-10 * math.cos(math.pi * u) * math.pi * 0.9 - 9) * du
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln, dx / ln
        top.append(((cx + nx * half) * S, (cy + ny * half) * S))
        bot.append(((cx - nx * half) * S, (cy - ny * half) * S))
    ImageDraw.Draw(big).polygon(top + bot[::-1], fill=255)
    small = big.resize((bw, bh), Image.LANCZOS)
    region = (int(x0 - pad), int(y - bh * 0.55))
    layer = Image.new("L", mask.size, 0)
    layer.paste(small, region)
    mask.paste(ImageChops.lighter(mask, layer))


def _line_image(line, font, cy, tracking=0.04, swoosh=False, box=True, plain=False):
    """1行分の画像（画面サイズ）。【】の言葉は白のまま一回り大きくして強調する（参考：伸びている投稿）。
    swoosh=True で文字の下に、手書き風のゆるい曲線を引く"""
    from PIL import Image, ImageDraw
    parts = _parts(line)
    big = _jp(int(font.size * REEL["emph_scale"]), 900)
    seq = [(t, big if hi else font) for t, hi in parts]
    widths = [cg._spaced_width(f, t, tracking) for t, f in seq]
    w = sum(widths) + font.size * tracking * max(0, len(seq) - 1)
    x = (W - w) / 2
    base = cy + font.size * 0.36  # 大きさの違う文字の下端（ベースライン）をそろえる
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    for (t, f), tw in zip(seq, widths):
        xx = x
        for ch in t:
            d.text((xx, base), ch, font=f, fill=255, anchor="ls")
            xx += f.getlength(ch) + f.size * tracking
        x += tw + font.size * tracking
    if swoosh:
        _swoosh(mask, (W - w) / 2 - 36, (W + w) / 2 + 20, cy + font.size * 0.62 + 14)
    if plain:
        from PIL import Image as _I
        tx = _I.new("RGBA", mask.size, (255, 255, 255, 0))
        tx.putalpha(mask)
        return tx
    return _halo_layer(mask, box=box)


# テロップの強弱：種類ごとの大きさ・高さ・太さ（小さい行, 大きい行）
CAPTION_STYLES = {
    "ナレ表紙": {"sizes": (64, 96), "y": 0.20, "gap": 132, "weight": (700, 800)},
    "ナレ強調": {"sizes": (60, 92), "y": 0.56, "gap": 112, "weight": (700, 900)},  # こだわり：大きく、真ん中寄り
    "ナレシーン": {"sizes": (50, 50), "y": 0.70, "gap": 76, "weight": (700, 700)},  # 補足：控えめに（2行のときは行の間をあける）
    "ナレ締め": {"sizes": (54, 74), "y": 0.50, "gap": 100, "weight": (600, 800)},
}


def _emph_width(line, font, tracking=0.04):
    big = _jp(int(font.size * REEL["emph_scale"]), 900)
    return sum(cg._spaced_width(big if hi else font, t, tracking) for t, hi in _parts(line)) + font.size * 0.1


def badge_layer(text, cy, path):
    """こだわりの番号：細い線にはさんだ明朝の数字だけ（札やアイコンは使わない）"""
    from PIL import Image, ImageDraw
    f = _jp(46, 600)
    t = text.strip()
    w = cg._spaced_width(f, t, 0.12)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    cg._draw_spaced(d, ((W - w) / 2, cy - 46 * 0.66), t, f, 255, 0.12)
    d.line(((W - w) / 2 - 70, cy, (W - w) / 2 - 22, cy), fill=255, width=2)
    d.line(((W + w) / 2 + 18, cy, (W + w) / 2 + 66, cy), fill=255, width=2)
    _halo_layer(mask, box=False).save(path)


def caption_layers(text, prefix, kind, badge="", y=None):
    """テロップを部品ごとの画像にする → [(パス, 名前), ...]。名前で出るタイミングと動きが決まる。
    y：テロップの中心の高さ（画面の上0〜下1）。写真の主役を避けて行ごとに決める"""
    st = dict(CAPTION_STYLES.get(kind, CAPTION_STYLES["ナレシーン"]))
    if y is not None:
        st["y"] = y
    lines = [ln for ln in text.replace("／", "\n").split("\n") if ln.strip()][:2]
    out = []
    cy = H * st["y"]
    if len(lines) == 1:
        ys = [cy]
        fonts = [_jp(st["sizes"][1], st["weight"][1])]
    else:
        ys = [cy - st["gap"] / 2, cy + st["gap"] / 2]
        fonts = [_jp(st["sizes"][0], st["weight"][0]), _jp(st["sizes"][1], st["weight"][1])]
    if badge:
        p = f"{prefix}_badge.png"
        badge_layer(badge, ys[0] - fonts[0].size / 2 - 92, p)
        out.append((p, "badge"))
    boxed = kind != "ナレ表紙"  # タイトル（つかみ・サムネ）は四角なしで影、そのほかは薄い四角（影なし）
    imgs = []
    for k, ln in enumerate(lines):
        f = fonts[k]
        # 長い行は画面の幅に収まるまで小さくする
        while _emph_width(ln, f) > W - 110:
            f = _jp(f.size - 4, st["weight"][k if len(lines) > 1 else 1])
        # 四角は行ごとではなく、全部の行をまとめた1枚にする（行ごとだと重なって濃い帯ができる）
        imgs.append(_line_image(ln, f, ys[k], box=boxed and len(lines) == 1, plain=boxed and len(lines) > 1))
    if boxed and len(lines) > 1:
        from PIL import Image, ImageDraw
        bbs = [im.getchannel("A").getbbox() for im in imgs]
        x0, y0 = min(b[0] for b in bbs), min(b[1] for b in bbs)
        x1, y1 = max(b[2] for b in bbs), max(b[3] for b in bbs)
        bx = REEL["box"]
        box = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(box).rectangle((x0 - bx["pad_x"], y0 - bx["pad_y"] - 4, x1 + bx["pad_x"], y1 + bx["pad_y"] + 4),
                                      fill=(0, 0, 0, int(255 * bx["alpha"])))
        p = f"{prefix}_box.png"
        box.save(p)
        out.append((p, "box"))
    for k, img in enumerate(imgs):
        p = f"{prefix}_{k}.png"
        img.save(p)
        out.append((p, f"line{k}"))
    return out


def label_layer(path):
    """画面の上に出し続ける小さい見出し（両側に細い線）"""
    from PIL import Image, ImageDraw
    f = _jp(34, 600)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    t = REEL["label"]
    w = cg._spaced_width(f, t, 0.1)
    y = int(H * 0.085)
    cg._draw_spaced(d, ((W - w) / 2, y - 21), t, f, 255, 0.1)
    d.line(((W - w) / 2 - 64, y, (W - w) / 2 - 20, y), fill=230, width=2)
    d.line(((W + w) / 2 + 16, y, (W + w) / 2 + 60, y), fill=230, width=2)
    _halo_layer(mask, box=False).save(path)


def add_cropped(draft, path, start, dur, layer, keys_fn):
    """画面サイズの透明画像を、文字のある範囲だけに切り抜いて置く"""
    from PIL import Image
    im = Image.open(path)
    x0, y0, x1, y1 = im.getbbox()
    x0, y0, x1, y1 = max(0, x0 - 4), max(0, y0 - 4), min(W, x1 + 4), min(H, y1 + 4)
    im.crop((x0, y0, x1, y1)).save(path)
    x, y = cg._layer_pos((x0 + x1) / 2, (y0 + y1) / 2)
    draft.add_overlay(path, start, dur, x1 - x0, y, x=x, layer=layer, keys=keys_fn(dur, y))


def out_names(layers, name):
    """重ねる層の番号（ラベル→1行目→2行目の順に上へ）"""
    names = [n for _, n in layers]
    return names[: names.index(name)]


def pop_in(dur, y):
    """少し小さい状態から、ぽんと出て落ち着く（こだわりのラベルや、大きい行）"""
    return [("KFTypeScaleX", [(0, 0.82), (260_000, 1.05), (420_000, 1.0)]),
            ("KFTypeAlpha", [(0, 0.0), (200_000, 1.0), (dur - TIMING["fade_out"], 1.0), (dur, 0.0)])]


def fade_only(dur, y):
    return [("KFTypeAlpha", [(0, 0.0), (TIMING["fade_in"], 1.0), (dur - TIMING["fade_out"], 1.0), (dur, 0.0)])]


def fade_up(dur, y):
    return [("KFTypePositionY", [(0, y - 0.016), (500_000, y)]),
            ("KFTypeAlpha", [(0, 0.0), (TIMING["fade_in"], 1.0), (dur - TIMING["fade_out"], 1.0), (dur, 0.0)])]


# ---- 組み立て ---------------------------------------------------------------------

def read_rows(csv_path):
    with open(csv_path, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if (r.get("動画") or "").strip()]


def plan(rows, voices, offset=0.0):
    """各カットの長さを、ナレーションの長さと「使ってよい範囲」から決める。
    offset：冒頭にサムネと同じ画を出す長さ（その間にタイトルの読み上げを始める）"""
    t, out = offset, []
    for i, (r, v) in enumerate(zip(rows, voices)):
        vd = duration(v) if v else 0.0
        lead = NARR["first_lead"] if i == 0 else NARR["lead"]
        kind = r["種類"].strip()
        src, speed = 0.0, 1.0
        if kind == "ナレCTA":
            dur = lead + vd + NARR["cta_tail"]
        else:
            src = float(r["開始"])
            prev = out[-1] if out else None
            # 同じ動画の続きの範囲なら、前のカットが終わった所からそのまま流す（同じ動きを2回見せない）
            if (prev and prev["row"]["動画"].strip() == r["動画"].strip()
                    and abs(float(prev["row"]["終了"]) - src) < 0.01):
                src = prev["src"] + prev["dur"] * prev["speed"]
                prev["cont"] = True
            usable = float(r["終了"]) - src
            if i + 1 < len(rows):
                # 次の行がこの動画の続きなら、境目にこだわらず、次の行に要る長さを残して使ってよい
                nx = rows[i + 1]
                if nx["動画"].strip() == r["動画"].strip() and abs(float(nx["開始"]) - float(r["終了"])) < 0.01:
                    nv = voices[i + 1]
                    need = NARR["lead"] + (duration(nv) if nv else 0.0) + NARR["tail_by_kind"].get(
                        nx["種類"].strip(), NARR["tail"])
                    usable = max(usable, float(nx["終了"]) - src - max(NARR["min_cut"], need))
            tail = NARR["tail_by_kind"].get(kind, NARR["tail"])
            need = max(NARR["min_cut"], lead + vd + tail)
            # 一方向に動く範囲だけでは声が収まらないときは、少しゆっくり再生して伸ばす（行って戻る所は使わない）
            speed = 1.0 if need <= usable else max(NARR["min_speed"], usable / need)
            dur = min(usable / speed, need)
        nar = THUMB["open_voice_at"] if (i == 0 and offset) else t + lead
        out.append({"row": r, "voice": v, "vd": vd, "start": t, "dur": dur, "nar": nar,
                    "src": src, "cont": False, "speed": speed})
        t += dur
    return out, t


def build(rows, material_dir, base, asset_dir, voices):
    draft = cg.Draft(base)
    sfx = make_sfx(asset_dir)
    op_bg = os.path.join(asset_dir, "opening_bg.jpg")
    op_title = os.path.join(asset_dir, "opening_title.png")
    opening = (THUMB.get("open", 0) > 0 and os.path.exists(op_bg) and os.path.exists(op_title)
               and rows and rows[0]["種類"].strip() == "ナレ表紙")
    cuts, total = plan(rows, voices, THUMB["open"] if opening else 0.0)
    if opening:
        # サムネと同じ画で始め、外観の動画へなめらかに切り替える。タイトルは同じ位置のまま残す
        draft.add_photo(op_bg, 0, int(THUMB["open"] * SEC), "none", True, TRANS)
        t_end = int((cuts[0]["start"] + cuts[0]["dur"]) * SEC) - 80_000
        draft.add_overlay(op_title, 0, t_end, W, 0.0, layer=38,
                          keys=[("KFTypeAlpha", [(0, 1.0), (t_end - 300_000, 1.0), (t_end, 0.0)])])
    for i, c in enumerate(cuts):
        r = c["row"]
        kind = r["種類"].strip()
        path = os.path.join(material_dir, r["動画"].strip())
        start, dur = int(c["start"] * SEC), int(c["dur"] * SEC)
        last = i == len(cuts) - 1
        if kind == "ナレCTA":
            # CTA：動画を最後まで流し、残りは最後のコマを止めて読ませる
            loop_a, loop_b = float(r.get("開始") or 0), float(r.get("終了") or 0)
            if cg.is_video(path) and loop_b > loop_a:
                # 元の動画のまま：指がタップする動きを、つなぎ目が分からない位置でくり返して長さを埋める
                a, b = int(loop_a * SEC), int(loop_b * SEC)
                t, src = start, 0
                while t < start + dur:
                    seg = min(b - src, start + dur - t)
                    draft.add_video(path, src, t, seg, False)
                    t += seg
                    src = a
            elif cg.is_video(path):
                vlen = cg.video_info(path)[2] - 40_000
                play = min(dur, vlen)
                draft.add_video(path, 0, start, play, False)
                if dur > play:
                    still = cg.video_frame(path, vlen / SEC, os.path.join(asset_dir, "cta_still.jpg"))
                    draft.add_photo(still, start + play, dur - play, "none", False)
            else:
                draft.add_photo(path, start, dur, "soft", False)
        else:
            src = int(c["src"] * SEC)
            # 続きのカットへは切り替えの効果を付けず、1本の動画のようにつなぐ
            draft.add_video(path, src, start, dur, not last and not c["cont"], TRANS, speed=round(c["speed"], 3))
        if c["voice"] and VOICE.get("mode") == "capcut":
            # CapCutの「テキスト読み上げ」で声を当てるため、ナレーションの文を見えない文字で置く
            text_n = (r.get("ナレーション") or "").strip()
            draft.add_text("voice", text_n, "caption", int(c["nar"] * SEC), start + dur - int(c["nar"] * SEC))
            draft.text_tracks["voice"]["segments"][-1]["clip"]["alpha"] = 0.0
        elif REC_DIR:
            rec = os.path.join(REC_DIR, f"{i + 1:02d}.wav")
            if os.path.exists(rec):
                rd = min(duration(rec), start / SEC + dur / SEC - c["nar"])  # 次のカットにはみ出さない
                add_audio(draft, rec, int(c["nar"] * SEC), int(rd * SEC), 1)
        elif c["voice"] and not NO_VOICE:
            add_audio(draft, c["voice"], int(c["nar"] * SEC), int(c["vd"] * SEC), 1)
        if SFX["on"]:
            if i == 0:  # つかみ：文字が出るところで軽いチャイム
                add_audio(draft, sfx["chime"], int(c["nar"] * SEC), 1_400_000, 2, SFX["chime"], "sfx")
            if kind == "ナレCTA" and cg.is_video(path):  # 動画のCTAで指がアイコンを押すたびに、小さなタップ音
                cyc = float(r.get("終了") or 0) - float(r.get("開始") or 0)
                tt = SFX["tap_at"]
                while tt < c["dur"] - 0.2:
                    add_audio(draft, sfx["tap"], start + int(tt * SEC), 200_000, 2, SFX["tap"], "sfx")
                    if cyc <= 0:
                        break
                    tt += cyc
        text = (r.get("テキスト") or "").strip()
        if opening and i == 0:
            text = ""
        if text:
            st = int(c["nar"] * SEC)
            end = start + dur - 80_000
            pos = (r.get("位置") or "").strip()
            layers = caption_layers(text, os.path.join(asset_dir, f"cap_{i:02d}"), kind,
                                    (r.get("見出し") or "").strip(), float(pos) if pos else None)
            badge = any(n == "badge" for _, n in layers)
            boxed = any(n == "box" for _, n in layers)
            for p, name in layers:
                if name == "badge":
                    s2, keys = st, fade_up
                elif name == "box":
                    s2, keys = st + int((0.3 if badge else 0) * SEC), fade_only
                else:
                    k = int(name[-1])
                    # ラベルがあるときは、ラベルのあとに文字を出す
                    s2 = st + int((k * TIMING["line2"] + (0.3 if badge else 0)) * SEC)
                    if kind == "ナレシーン" or boxed:
                        keys = fade_only
                    else:
                        keys = fade_up
                add_cropped(draft, p, s2, end - s2, 40 + len(out_names(layers, name)), keys)
    # 上の小さい見出し：つかみの次からCTAの前まで出し続ける
    if REEL["label"] and len(cuts) > 2:
        p = os.path.join(asset_dir, "label.png")
        label_layer(p)
        st = int((cuts[1]["start"] + 0.2) * SEC)
        last_body = next((c for c in cuts if c["row"]["種類"].strip() == "ナレ締め"), cuts[-1])
        end = int(last_body["start"] * SEC)
        add_cropped(draft, p, st, end - st, 39,
                    lambda d, y: [("KFTypeAlpha", [(0, 0.0), (500_000, 1.0), (d - 300_000, 1.0), (d, 0.0)])])
    if BGM["on"]:
        make = {"guitar": make_bgm_guitar, "felt": make_bgm_felt}.get(BGM.get("style"), make_bgm)
        bgm = make(os.path.join(asset_dir, f"bgm_{BGM.get('style', 'epiano')}.wav"), total)
        add_audio(draft, bgm, 0, int(total * SEC), 4, BGM["volume"], "bgm")
    draft.d["duration"] = int(total * SEC)
    return draft.d, int(total * SEC), len(cuts)


# ---- サムネ -----------------------------------------------------------------------

# サムネ：家に寄ったアングル（拡大して下にそろえる）、文字は空の部分に、影は動画より薄め
THUMB = {"zoom": 1.25, "anchor_y": 1.0, "y": 0.17, "drop_alpha": 0.55, "halo": 0.25,
         "en": "", "title": (66, 118), "foot": "愛知県豊橋市",
         "kicker": "",
         "open": 1.0, "open_voice_at": 0.3}  # 動画の冒頭にサムネと同じ画を出す秒数と、タイトルを読み始める秒  # タイトルの上の小見出し（空ならなし）  # 英字の小見出し・タイトルの大きさ・地域名


def make_thumbnail(bg, text, out_path, kicker="", layers_out=None):
    """サムネ：雑誌の表紙のような構成。空の部分に、英字の小見出し・細い罫線にはさんだ小見出し・
    大きな明朝のタイトル・地域名。文字は白で、四角は使わず影だけで読ませる"""
    from PIL import Image, ImageDraw, ImageOps
    src = Image.open(bg).convert("RGB")
    # 家に寄る：拡大して、下（地面側）にそろえて切り抜く
    cw, ch = src.width / THUMB["zoom"], src.height / THUMB["zoom"]
    x0 = (src.width - cw) / 2
    y0 = (src.height - ch) * THUMB["anchor_y"]
    src = src.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    base = ImageOps.fit(src, (W, H), Image.LANCZOS).convert("RGBA")
    # 空の上の方だけ、ごく薄く暗くして文字を落ち着かせる
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for y in range(int(H * 0.42)):
        sd.line((0, y, W, y), fill=int(70 * (1 - y / (H * 0.42)) ** 1.6))
    dark = Image.new("RGBA", (W, H), (20, 30, 45, 0))
    dark.putalpha(shade)
    base = Image.alpha_composite(base, dark)
    bg_only = base.copy()
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # ここから文字だけを重ねる

    saved = (dict(REEL["drop"]), REEL["halo"])
    REEL["drop"]["alpha"], REEL["halo"] = THUMB["drop_alpha"], THUMB["halo"]
    try:
        mask = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(mask)
        y = H * THUMB["y"] - 150
        # 英字の小見出し（空ならなし）
        en = THUMB.get("en", "")
        if en:
            f_en = cg._font(cg.FONT_SERIF, 34)
            w = cg._spaced_width(f_en, en, 0.32)
            cg._draw_spaced(d, ((W - w) / 2, y - 20), en, f_en, 255, 0.32)
        # 罫線にはさんだ日本語の小見出し
        if kicker:
            y += 70
            f_k = _jp(40, 600)
            w = cg._spaced_width(f_k, kicker, 0.14)
            cg._draw_spaced(d, ((W - w) / 2, y - 26), kicker, f_k, 255, 0.14)
            d.line(((W - w) / 2 - 90, y, (W - w) / 2 - 26, y), fill=255, width=2)
            d.line(((W + w) / 2 + 22, y, (W + w) / 2 + 86, y), fill=255, width=2)
        base = Image.alpha_composite(base, _halo_layer(mask, box=False))
        # タイトル2行（1行目は中くらい、2行目は大きく。【】はさらに大きく）
        lines = [ln for ln in text.replace("／", "\n").split("\n") if ln.strip()][:2]
        sizes = (THUMB["title"][0], THUMB["title"][1]) if len(lines) > 1 else (THUMB["title"][1],)
        y += 110
        for k, ln in enumerate(lines):
            tw = (700 if k == 0 else 800) - TITLE_LIGHTER
            f = _jp(sizes[k], tw)
            while _emph_width(ln, f) > W - 110:
                f = _jp(f.size - 4, tw)
            y += f.size * (0.55 if k == 0 else 0.75)
            base = Image.alpha_composite(base, _line_image(ln, f, y, tracking=0.06, box=False))
            y += f.size * 0.6
        # 地域名などの小さい一行（細い枠で囲む）
        if THUMB["foot"]:
            y += 40 + (GOTHIC if FONT_STYLE == "gothic" else MINCHO)["foot_gap"]  # タイトルと地域名の枠のあいだ
            # 文字の実際の形の範囲を測って、枠の真ん中にくるように置く（上下左右の余白をそろえる）
            f_s = _jp(32, 600)
            t = THUMB["foot"]
            tmp = Image.new("L", (W, H), 0)
            cg._draw_spaced(ImageDraw.Draw(tmp), (W / 2, H / 2), t, f_s, 255, 0.16)
            bx0, by0, bx1, by1 = tmp.getbbox()
            dx, dy = int(round(W / 2 - (bx0 + bx1) / 2)), int(round(y - (by0 + by1) / 2))
            m2 = Image.new("L", (W, H), 0)
            m2.paste(tmp.crop((bx0, by0, bx1, by1)), (bx0 + dx, by0 + dy))
            px, py = 34, 18
            ImageDraw.Draw(m2).rectangle((bx0 + dx - px, by0 + dy - py, bx1 + dx + px, by1 + dy + py), outline=255, width=2)
            base = Image.alpha_composite(base, _halo_layer(m2, box=False))
    finally:
        REEL["drop"].update(saved[0])
        REEL["halo"] = saved[1]
    if layers_out:
        # 動画の冒頭用：背景（文字なし）と、文字だけの透明画像
        bg_only.convert("RGB").save(layers_out + "_bg.jpg", quality=95)
        base.save(layers_out + "_title.png")
    Image.alpha_composite(bg_only, base).convert("RGB").save(out_path, quality=92)


# ---- 実行 -------------------------------------------------------------------------

TITLE_LIGHTER = 0  # タイトルだけ細くする量（明朝のとき MINCHO["title_lighter"]）


def _scale_title(k, lighter=0):
    """タイトル（サムネ・冒頭・表紙のテロップ）の文字の大きさを k 倍にし、lighter だけ細くする"""
    global TITLE_LIGHTER
    TITLE_LIGHTER = lighter
    THUMB["title"] = tuple(int(round(v * k)) for v in THUMB["title"])
    st = CAPTION_STYLES["ナレ表紙"]
    st["sizes"] = tuple(int(round(v * k)) for v in st["sizes"])
    st["gap"] = int(round(st["gap"] * k))
    st["weight"] = tuple(w - lighter for w in st["weight"])


def main():
    args = sys.argv[1:]
    folder = None
    if "--folder" in args:
        k = args.index("--folder")
        folder = args[k + 1]
        del args[k:k + 2]
    if "--config" in args:
        # 作品ごとの設定（REEL の見出し・THUMB の地域名・AIVIS_DICT の読み方など）を JSON で上書きする
        k = args.index("--config")
        with open(args[k + 1], encoding="utf-8") as f:
            conf = json.load(f)
        del args[k:k + 2]
        for cname, val in conf.items():
            if cname == "AIVIS_DICT":
                AIVIS_DICT.update({w: tuple(v) for w, v in val.items()})
            else:
                globals()[cname].update(val)
    global FONT_STYLE, NO_VOICE
    if "--gothic" in args:
        FONT_STYLE = "gothic"
        REEL["box"].update(GOTHIC["box"])
    else:
        _scale_title(MINCHO["title_scale"], MINCHO["title_lighter"])
    NO_VOICE = "--no-voice" in args
    global REC_DIR
    if "--rec" in args:
        k = args.index("--rec")
        REC_DIR = args[k + 1]
        del args[k:k + 2]
        NO_VOICE = True  # 長さはAIの声に合わせるが、AIの声そのものは入れない
    csv_path, material_dir, name = [a for a in args if not a.startswith("--")][:3]
    rows = read_rows(csv_path)
    out_dir = os.path.join(cg.OUTPUT_ROOT, folder or name)
    asset_dir = os.path.join(out_dir, "素材", "_generated")
    os.makedirs(asset_dir, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    print(f"作品フォルダ: {out_dir}")

    if NO_VOICE:
        # 声は入れないが、長さの目安として作ってある声を使う（音声エンジンは使わない）
        # 録った声（--rec）があれば、その長さにカットを合わせる（読む速さが違っても次のカットにはみ出さない）
        nd = REC_DIR or os.path.join(material_dir, "ナレーション")
        voices = [os.path.join(nd, f"{i + 1:02d}.wav") if (r.get("ナレーション") or "").strip()
                  and os.path.exists(os.path.join(nd, f"{i + 1:02d}.wav")) else None
                  for i, r in enumerate(rows)]
    else:
        voices = make_voice(rows, material_dir)
    thumb_bg = os.path.join(material_dir, "サムネ背景.webp")
    hook = next((r for r in rows if r["種類"].strip() == "ナレ表紙"), None)
    if hook and os.path.exists(thumb_bg):
        thumb = os.path.join(out_dir, f"{os.path.basename(out_dir)}_サムネ.jpg")
        make_thumbnail(thumb_bg, hook["テキスト"], thumb, THUMB.get("kicker", ""),
                       layers_out=os.path.join(asset_dir, "opening"))
        print(f"サムネ: {thumb}")
    if "--thumb-only" in args:
        return

    proj = os.path.join(cg.DRAFT_ROOT, name)
    if not os.path.isdir(proj):
        sys.exit(f"CapCutのプロジェクトが見つかりません: {name}")
    if cg.capcut_running():
        sys.exit("CapCutが起動しています。閉じてからもう一度実行してください。")
    with open(os.path.join(proj, "Timelines", "project.json"), encoding="utf-8") as f:
        timeline_id = json.load(f)["main_timeline_id"]
    tl_dir = os.path.join(proj, "Timelines", timeline_id)
    with open(os.path.join(tl_dir, "draft_content.json"), encoding="utf-8") as f:
        base = json.load(f)
    content, total, n = build(rows, material_dir, base, asset_dir, voices)

    os.makedirs(cg.BACKUP_ROOT, exist_ok=True)
    backup = os.path.join(cg.BACKUP_ROOT, f"{name}_{time.strftime('%Y%m%d_%H%M%S')}")
    shutil.copytree(proj, backup)
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    for d in (proj, tl_dir):
        for fname in ("draft_content.json", "template-2.tmp"):
            with open(os.path.join(d, fname), "w", encoding="utf-8") as f:
                f.write(text)
    meta_path = os.path.join(proj, "draft_meta_info.json")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["tm_duration"] = total
    meta["tm_draft_modified"] = int(time.time() * 1_000_000)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    print(f"完了: {n}カット / {total / SEC:.1f}秒 → プロジェクト「{name}」")
    print(f"元の状態のバックアップ: {backup}")


if __name__ == "__main__":
    main()
