"""お引渡し動画「〇〇様邸の軌跡」型（横 1920x1080）のCapCutプロジェクトを組み立てる。

iMovieで作られた参考動画（石田様邸の軌跡）の構成・タイミング・文字の見た目を測って再現している。
  オープニング（アルバムの表紙）→ 工程の写真（見出し・キャプション）→ 黒画面の一言 →
  完成写真 → 黒画面の一言 → スタッフコメント → 集合写真 → エンドロール → ロゴ（宛名カード）

使い方:
  python kiseki/kiseki_gen.py 台本.csv 写真フォルダ プロジェクト名

- CapCutで先に空のプロジェクト（16:9）を作っておき、その名前を指定する
- 実行前にCapCutを閉じておくこと
- 書き込み前に、元のプロジェクトを「ビデオ/CapCut素材/_backup」へ丸ごと退避する
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import capcut_gen as cg  # noqa: E402  ドラフトJSONの部品は共通のものを使う

W, H = 1920, 1080
cg.W, cg.H = W, H  # 共通部品の「画面に収まる大きさ」の計算を横画面にする
SEC = cg.SEC

# 参考動画から切り出した素材（オープニング・ロゴ・エンドロールの曲）とフォント
ASSET_DIR = os.path.join(os.environ["USERPROFILE"], "Videos", "CapCut素材", "軌跡テンプレ素材")
OPEN_SRC = os.path.join(ASSET_DIR, "open.mp4")
END_SRC = os.path.join(ASSET_DIR, "end.mp4")
ENDROLL_BGM = os.path.join(ASSET_DIR, "endroll_bgm.wav")
FONT_KLEE = os.path.join(ASSET_DIR, "KleeOne-SemiBold.ttf")  # iMovieの「クレー」と同じデザイン
FONT_MINCHO = "C:/WINDOWS/Fonts/yumindb.ttf"                  # ヒラギノ明朝の代わり

# ---- タイミング（秒）。参考動画を測った値 -------------------------------------
DISSOLVE = 1.5        # 写真どうしのクロスディゾルブ
FADE_BLACK = 2.0      # 黒画面へのフェード
PHOTO = 4.5           # 文字のない写真の長さ（「秒数」で個別に変えられる）
TEXT_IN = 1.6         # 切り替わりから文字が出るまで
TEXT_TAIL = 0.9       # 文字が消えてから次の切り替わりまで
HEAD_LEN = 4.2        # 見出しの表示時間（キャプションが続くとき）
HEAD_ONLY = 3.6       # 見出しだけのときの表示時間
CAP_GAP = 0.4         # 見出しが消えてからキャプションが出るまで
CAP_MIN = 5.5         # キャプションの最短表示
CAP_PER_CHAR = 0.12   # キャプション1文字あたりの表示時間
BLUR = 0.4            # 文字がぼかしから現れる／ぼけて消える時間
OPEN_CUT = 6.75       # オープニングから最初の写真へ切り替わる位置
# 黒画面の一言：黒になってから文字が出るまで・文字の表示・文字が消えてから次の写真まで
GAP_TEXT_IN, GAP_TEXT_LEN, GAP_TAIL = 2.4, 4.4, 2.0
MUSIC_FADE = 2.5      # 曲の終わりのフェードアウト
MUSIC_STOP = 0.6      # 黒画面へのフェードの中ほどから、曲が消え切るまで
MUSIC_AFTER_TEXT = 1.1  # 黒画面の一言が出てから次の曲が始まるまで
# スタッフコメント
STAFF_TEXT_IN = 1.5
STAFF_PAGE_MIN = 7.0
STAFF_PER_CHAR = 0.16
STAFF_PAGE_GAP = 0.3
STAFF_TAIL = 1.0
GROUP = 11.0          # 集合写真の長さ
# エンドロール
ROLL_START = 2.3      # 黒になってから文字が上がり始めるまで
# 参考動画では、エンドロールの曲の頭から55.9秒で最後の行が消え、58.4秒でロゴの動画に入り、
# 曲の終わりとロゴのフェードアウトがそろう。文の長さが変わっても、流す速さを変えてこの時間に合わせる
ROLL_LEN = 55.9       # 曲の頭から、最後の行が画面の上に消えるまで
ROLL_TO_ENDING = 58.4  # 曲の頭から、ロゴの動画（頭の黒を切ったもの）が始まるまで
ROLL_PITCH = 254      # 行の間隔（px）
ROLL_PARA = 509       # 段落の間隔（px）
END_SKIP = 4.4        # ロゴの動画の頭の黒い部分（切り落とす）

# ---- 文字の見た目（px）。参考動画のフレームから測った値 -------------------------
HEAD = {"right": 1819, "top": 720, "title_h": 92, "title_track": 5,
        "line_y": 866, "line_h": 3, "date_top": 873, "date_h": 54, "date_w": 581}
CAP = {"left": 155, "bottom": 1000, "size": 42, "track": 8, "pitch": 52}
STAFF = {"top": 300, "size": 39, "track": 6.5, "pitch": 46, "right": 1768, "left": 152,
         "photo_w": 880, "fade": 120, "color": (34, 34, 34)}
GAP_TEXT = {"size": 44, "track": 10, "cy": 527}
GROUP_TEXT = {"size": 44, "track": 12, "pitch": 54, "bottom": 1012}
ROLL_GLYPH_H = 54


# ---- 文字の画像 ------------------------------------------------------------------

def font(path, size):
    from PIL import ImageFont
    return ImageFont.truetype(path, int(round(size)))


def size_for_height(path, sample, target_h):
    """sample の字の高さが target_h px になる文字サイズ"""
    f = font(path, 100)
    l, t, r, b = f.getbbox(sample)
    return 100 * target_h / (b - t)


def spaced_width(f, text, track):
    return sum(f.getlength(c) + spaced_track(c, track) for c in text[:-1]) + (f.getlength(text[-1]) if text else 0)


def spaced_track(c, track):
    """英数字（SHU-HOUSEなど）は字間を広げない"""
    return track * 0.1 if c.isascii() else track


def draw_spaced(draw, x, y, text, f, fill, track, bold=0):
    for c in text:
        draw.text((x, y), c, font=f, fill=fill, stroke_width=bold, stroke_fill=fill)
        x += f.getlength(c) + spaced_track(c, track)


def glyph_top(f, text):
    """draw.text で y に描いたとき、字の上端が y からどれだけ下にずれるか"""
    return f.getbbox(text or "あ")[1]


def with_shadow(mask, color, shadow_alpha, blur, offset, shadow_color=(0, 0, 0)):
    """文字の形（L画像）から、影つきの透明画像を作る"""
    from PIL import Image, ImageFilter
    sh = mask.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * shadow_alpha))
    sh = sh.transform(mask.size, Image.AFFINE, (1, 0, -offset[0], 0, 1, -offset[1]))
    out = Image.new("RGBA", mask.size, (*shadow_color, 0))
    out.putalpha(sh)
    tx = Image.new("RGBA", mask.size, (*color, 0))
    tx.putalpha(mask)
    return Image.alpha_composite(out, tx)


def blurred(img, mode, amount):
    """文字の出入りに使う、ぼかした版。mode=h は横に流れるぼかし、g は全体のぼかし"""
    import cv2
    import numpy as np
    from PIL import Image
    a = np.asarray(img).astype(np.float32) / 255
    pre = a.copy()
    pre[..., :3] *= pre[..., 3:4]  # 透明部分の色がにじまないよう、乗算済みでぼかす
    if mode == "h":
        k = int(amount) | 1
        pre = cv2.blur(pre, (k, 1))
        pre = cv2.blur(pre, (k, 1))
    else:
        pre = cv2.GaussianBlur(pre, (0, 0), amount)
    alpha = np.clip(pre[..., 3:4], 1e-6, 1)
    rgb = np.clip(pre[..., :3] / alpha, 0, 1)
    out = np.concatenate([rgb, pre[..., 3:4]], axis=2)
    return Image.fromarray((out * 255).astype(np.uint8), "RGBA")


def caption_image(lines, out_path):
    """写真の左下に出す白いキャプション（クレー体）"""
    from PIL import Image, ImageDraw
    f = font(FONT_KLEE, CAP["size"])
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    top = CAP["bottom"] - CAP["pitch"] * (len(lines) - 1) - CAP["size"]
    for i, ln in enumerate(lines):
        draw_spaced(d, CAP["left"], top + i * CAP["pitch"] - glyph_top(f, "あ"), ln, f, 255, CAP["track"])
    with_shadow(mask, (255, 255, 255), 0.35, 3, (2, 2)).save(out_path)


def heading_images(title, date, prefix):
    """右下の見出し（明朝・下線・日付）。文字の画像と、左右に伸びる下線の段階画像を作る"""
    from PIL import Image, ImageDraw
    ft = font(FONT_MINCHO, size_for_height(FONT_MINCHO, "地鎮祭", HEAD["title_h"]))
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    tw = spaced_width(ft, title, HEAD["title_track"])
    left = HEAD["right"] - tw
    draw_spaced(d, left, HEAD["top"] - glyph_top(ft, title), title, ft, 255, HEAD["title_track"])
    if date:
        fd = font(FONT_MINCHO, size_for_height(FONT_MINCHO, "２０２５年８月４日", HEAD["date_h"]))
        track = (HEAD["date_w"] - spaced_width(fd, "２０２５年８月４日", 0)) / 8
        dw = spaced_width(fd, date, track)
        draw_spaced(d, HEAD["right"] - dw, HEAD["date_top"] - glyph_top(fd, date), date, fd, 255, track)
        left = min(left, HEAD["right"] - dw)
    text_path = f"{prefix}_text.png"
    with_shadow(mask, (255, 255, 255), 0.5, 3, (2, 3)).save(text_path)
    # 下線は中央から左右へ伸びる。段階ごとの画像を順に切り替えて動きを出す
    x0, x1 = int(left) - 2, HEAD["right"] + 1
    cx = (x0 + x1) / 2
    steps = []
    for k, frac in enumerate((0.2, 0.4, 0.6, 0.8, 0.92, 1.0)):
        m = Image.new("L", (W, H), 0)
        half = (x1 - x0) * frac / 2
        ImageDraw.Draw(m).rectangle((cx - half, HEAD["line_y"], cx + half, HEAD["line_y"] + HEAD["line_h"] - 1),
                                    fill=235)
        p = f"{prefix}_line{k}.png"
        with_shadow(m, (255, 255, 255), 0.4, 2, (1, 2)).save(p)
        steps.append(p)
    return text_path, steps


def center_text_image(lines, out_path, size, track, pitch, cy=None, bottom=None, color=(255, 255, 255)):
    """画面の中央にそろえた文字（黒画面の一言・集合写真の文）"""
    from PIL import Image, ImageDraw
    f = font(FONT_KLEE, size)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    block = pitch * (len(lines) - 1) + size
    top = cy - block / 2 if cy is not None else bottom - block
    for i, ln in enumerate(lines):
        draw_spaced(d, (W - spaced_width(f, ln, track)) / 2, top + i * pitch - glyph_top(f, "あ") + 4,
                    ln, f, 255, track)
    with_shadow(mask, color, 0.35, 3, (2, 2)).save(out_path)


def blurred_backdrop(photo, out_path):
    """縦の写真を、同じ写真を大きくぼかした背景の上に置く（左右が真っ黒にならないように）。
    写真そのものは切らずに全体を見せるので、顔が切れることはない"""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    if os.path.exists(out_path) and os.path.getmtime(out_path) >= os.path.getmtime(photo):
        return out_path
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    small = ImageOps.fit(img, (W // 8, H // 8), Image.LANCZOS)
    bg = small.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BICUBIC)
    bg = ImageEnhance.Brightness(bg).enhance(0.8)
    fg = img.resize((round(img.width * H / img.height), H), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, 0))
    bg.save(out_path, quality=94)
    return out_path


def staff_background(photo, side, out_path):
    """スタッフの写真を片側に置き、反対側へ白くぼかして消えていく背景"""
    import numpy as np
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    # 会社で用意しているスタッフ写真は、反対側がもう白くぼかしてある。その場合は高さを合わせて置くだけ
    a = np.asarray(img)
    strip = a[:, -a.shape[1] // 10:] if side == "左" else a[:, :a.shape[1] // 10]
    if strip.mean() >= 250:
        img = img.resize((round(img.width * H / img.height), H), Image.LANCZOS)
        bg = Image.new("RGB", (W, H), (255, 255, 255))
        bg.paste(img, (0 if side == "左" else W - img.width, 0))
        bg.save(out_path, quality=94)
        return
    pw = STAFF["photo_w"] if side == "左" else W - 1020
    img = ImageOps.fit(img, (pw, H), Image.LANCZOS, centering=(0.5, 0.35))
    alpha = np.ones(pw, np.float32)
    ramp = np.linspace(1, 0, STAFF["fade"]) ** 1.3
    if side == "左":
        alpha[-STAFF["fade"]:] = ramp
        x = 0
    else:
        alpha[:STAFF["fade"]] = ramp[::-1]
        x = W - pw
    a = Image.fromarray((np.tile(alpha, (H, 1)) * 255).astype(np.uint8), "L")
    bg = Image.new("RGB", (W, H), (255, 255, 255))
    bg.paste(img, (x, 0), a)
    bg.save(out_path, quality=94)


def staff_text_image(lines, side, out_path):
    """スタッフのメッセージ（黒いクレー体、うっすら影）。写真の反対側にそろえる"""
    from PIL import Image, ImageDraw
    f = font(FONT_KLEE, STAFF["size"])
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    for i, ln in enumerate(lines):
        y = STAFF["top"] + i * STAFF["pitch"] - glyph_top(f, "あ")
        if side == "左":  # 写真が左 → 文字は右寄せ
            x = STAFF["right"] - spaced_width(f, ln, STAFF["track"])
        else:
            x = STAFF["left"]
        draw_spaced(d, x, y, ln, f, 255, STAFF["track"])
    # クレー体（Mac）より細いので、輪郭を半ピクセルほど太らせる
    from PIL import ImageFilter
    mask = mask.filter(ImageFilter.GaussianBlur(0.7)).point(lambda v: min(255, int(v * 1.7)))
    with_shadow(mask, STAFF["color"], 0.6, 2.5, (3, 4), (80, 80, 80)).save(out_path)


def roll_images(paragraphs, prefix):
    """エンドロールの段落ごとの画像。返り値: [(画像, 画像の上端の位置px), ...]"""
    from PIL import Image, ImageDraw
    f = font(FONT_MINCHO, size_for_height(FONT_MINCHO, "今日この日を迎えられました", ROLL_GLYPH_H))
    pad = 20
    out, y = [], 0
    for k, lines in enumerate(paragraphs):
        h = ROLL_PITCH * (len(lines) - 1) + ROLL_GLYPH_H + pad * 2
        mask = Image.new("L", (W, h), 0)
        d = ImageDraw.Draw(mask)
        for i, ln in enumerate(lines):
            d.text(((W - f.getlength(ln)) / 2, pad + i * ROLL_PITCH - glyph_top(f, ln)), ln, font=f, fill=255)
        p = f"{prefix}_{k:02d}.png"
        with_shadow(mask, (255, 255, 255), 0.0, 1, (0, 0)).save(p)
        out.append((p, y - pad))
        y += ROLL_PITCH * (len(lines) - 1) + ROLL_PARA
    return out


def black_image(out_path):
    from PIL import Image
    if not os.path.exists(out_path):
        Image.new("RGB", (W, H), (0, 0, 0)).save(out_path)
    return out_path


# ---- 台本の読み取り ----------------------------------------------------------------

def split_lines(text):
    """セル内の改行か「／」で行を分ける"""
    return [ln.strip() for ln in re.split(r"\r?\n|／", text or "")]


def zen_date(s):
    """2026.07.11 / 2026/7/11 / 2026年7月11日 → ２０２６年７月１１日"""
    s = (s or "").strip()
    if not s:
        return ""
    m = re.match(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s.translate(str.maketrans("０１２３４５６７８９", "0123456789")))
    if not m:
        return s
    y, mo, d = (int(v) for v in m.groups())
    return f"{y}年{mo}月{d}日".translate(str.maketrans("0123456789", "０１２３４５６７８９"))


def read_rows(csv_path):
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("種類") or "").strip()]
    for r in rows:
        for k in list(r):
            r[k] = (r[k] or "").strip() if k != "テキスト" else (r[k] or "").strip("\r\n ")
    return rows


def num(v, default):
    try:
        return float(v) if str(v).strip() else default
    except ValueError:
        return default


# ---- CapCutドラフト ---------------------------------------------------------------

class KisekiDraft(cg.Draft):
    def __init__(self, base):
        super().__init__(base)
        self.d["canvas_config"] = {"ratio": "16:9", "width": W, "height": H, "background": None}
        self.audio_tracks = []

    def add_main(self, path, start, dur, trans=None, kind="photo", motion=None, src_start=0, fit=False,
                 focus=None):
        """メインの映像トラックに写真・動画を置く。trans は次の素材への切り替え（秒）。
        fit=True だと写真全体を見せる（左右に黒い帯。参考動画のお打ち合わせの写真）。
        focus は写真の上端0〜下端1で、画面の中央に寄せたい高さ（顔が切れないように）"""
        us = lambda s: int(round(s * SEC))
        if path not in self.photo_cache:
            if kind == "video" or path.lower().endswith(cg.VIDEO_EXT):
                w, h, total = cg.video_info(path)
                mat = cg.photo_material(path, w, h)
                mat.update({"type": "video", "duration": total, "has_audio": True})
            else:
                w, h = cg.image_size(path)
                mat = cg.photo_material(path, w, h)
            self.photo_cache[path] = (self._add("videos", mat), w, h)
        mat_id, w, h = self.photo_cache[path]
        refs = self._segment_extras()
        if trans:
            refs.append(self._add("transitions", cg.transition_material(us(trans))))
        seg = cg.base_segment(mat_id, us(start), us(dur), refs, 0, 0, 0)
        seg["source_timerange"] = cg.tr(us(src_start), us(dur))
        if kind == "video":
            seg["volume"] = 0.0
        portrait = h > w or fit
        fill = 1.0 if portrait else max(W / w, H / h) / min(W / w, H / h)
        seg["clip"]["scale"] = {"x": fill, "y": fill}
        if focus is not None and not portrait:
            # 横長の写真を16:9に広げると上下が切れる。顔のある高さが画面に入るよう上下にずらす
            shown_h = h * W / w if w / h < W / H else H
            room = (shown_h - H) / 2
            off = max(-room, min(room, (focus - 0.5) * shown_h))
            seg["clip"]["transform"]["y"] = off / (H / 2)
        D = us(dur)
        z = 0.007 * dur  # 1秒に0.7%ほど寄る（参考動画のケン・バーンズ）
        pan = 12 * dur   # 1秒に12pxほど流れる
        if motion == "zoom_in" or (portrait and motion and motion.startswith("pan")):
            seg["common_keyframes"].append(cg.keyframe("KFTypeScaleX", D, fill, fill * (1 + z)))
        elif motion == "zoom_out":
            seg["common_keyframes"].append(cg.keyframe("KFTypeScaleX", D, fill * (1 + z), fill))
        elif motion in ("pan_x", "pan_x_rev"):
            s = fill * (1 + pan / W + 0.01)
            seg["clip"]["scale"] = {"x": s, "y": s}
            a = pan / 2 / (W / 2) * (1 if motion == "pan_x" else -1)
            seg["common_keyframes"].append(cg.keyframe("KFTypePositionX", D, a, -a))
        elif motion in ("pan_y", "pan_y_rev"):
            s = fill * (1 + pan / H + 0.01)
            seg["clip"]["scale"] = {"x": s, "y": s}
            a = pan / 2 / (H / 2) * (1 if motion == "pan_y" else -1)
            seg["common_keyframes"].append(cg.keyframe("KFTypePositionY", D, -a, a))
        self.video_track["segments"].append(seg)

    def layer(self, path, start, dur, layer, alpha_pts, y=None, width_px=W):
        """透明な画像を重ねる。alpha_pts: [(秒, 不透明度), ...]（区間の頭からの時間）"""
        keys = [("KFTypeAlpha", [(int(round(t * SEC)), v) for t, v in alpha_pts])]
        if y is not None:
            keys.append(("KFTypePositionY", [(int(round(t * SEC)), v) for t, v in y]))
        y0 = y[0][1] if y else 0.0
        self.add_overlay(path, int(round(start * SEC)), int(round(dur * SEC)), width_px, y0, layer=layer, keys=keys)

    def add_audio(self, path, start, dur, fade_in=0.0, fade_out=0.0, src_start=0.0):
        us = lambda s: int(round(s * SEC))
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
        total = int(float(out) * SEC)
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
        self._add("audios", mat)
        dur = min(dur, total / SEC - src_start)
        refs = [
            self._add("speeds", {"id": cg.uid(), "type": "speed", "mode": 0, "speed": 1.0, "curve_speed": None}),
            self._add("placeholder_infos", {"id": cg.uid(), "type": "placeholder_info", "meta_type": "none",
                                            "res_path": "", "res_text": "", "error_path": "", "error_text": ""}),
            self._add("audio_fades", {"id": cg.uid(), "type": "audio_fade", "fade_type": 0,
                                      "fade_in_duration": us(fade_in), "fade_out_duration": us(fade_out)}),
            self._add("beats", {"id": cg.uid(), "type": "beats", "mode": 404, "gear": 404, "gear_count": 0,
                                "enable_ai_beats": False, "user_beats": [], "user_delete_ai_beats": None,
                                "ai_beats": {"beat_speed_infos": [], "beats_path": "", "beats_url": "",
                                             "melody_path": "", "melody_percents": [0.0], "melody_url": ""}}),
            self._add("sound_channel_mappings", {"id": cg.uid(), "type": "none", "audio_channel_mapping": 0,
                                                 "is_config_open": False}),
            self._add("vocal_separations", {"id": cg.uid(), "type": "vocal_separation", "choice": 0,
                                            "removed_sounds": [], "time_range": None, "production_path": "",
                                            "final_algorithm": "", "enter_from": ""}),
        ]
        n = len(self.audio_tracks)
        seg = cg.base_segment(mid, us(start), us(dur), refs, 0, 0, n + 1)
        seg.update({"clip": None, "uniform_scale": None, "hdr_settings": None,
                    "source_timerange": cg.tr(us(src_start), us(dur))})
        track = self._track("audio")
        track["segments"].append(seg)
        self.audio_tracks.append(track)


# ---- 文字の出し方 ------------------------------------------------------------------

def text_with_blur(draft, sharp, mode, strong, mid, start, end, layer):
    """ぼかしから文字が現れ、最後はぼけて消える。ぼかし2段階＋くっきりの3枚を重ねて切り替える"""
    from PIL import Image
    u = BLUR / 3
    img = Image.open(sharp)
    paths = []
    for amount, tag in ((strong, "b2"), (mid, "b1")):
        p = sharp.replace(".png", f"_{tag}.png")
        if not os.path.exists(p) or os.path.getmtime(p) < os.path.getmtime(sharp):
            blurred(img, mode, amount).save(p)
        paths.append(p)
    b2, b1 = paths
    pulse = [(0, 0.0), (u, 1.0), (2 * u, 0.0)]
    draft.layer(b2, start, 2 * u, f"{layer}_b2", pulse)
    draft.layer(b1, start + u, 2 * u, f"{layer}_b1", pulse)
    body = end - start - 4 * u
    draft.layer(sharp, start + 2 * u, body, layer, [(0, 0.0), (u, 1.0), (body - u, 1.0), (body, 0.0)])
    draft.layer(b1, end - 3 * u, 2 * u, f"{layer}_b1", pulse)
    draft.layer(b2, end - 2 * u, 2 * u, f"{layer}_b2", pulse)


def heading(draft, title, date, start, end, prefix):
    """見出し：下線が中央から伸び、文字がふわっと現れる。消えるときは素早くフェード"""
    text_path, steps = heading_images(title, date, prefix)
    step = 0.07
    for k, p in enumerate(steps[:-1]):
        draft.layer(p, start + k * step, step, "head_line_grow", [(0, 1.0), (step, 1.0)])
    t_full = start + (len(steps) - 1) * step
    draft.layer(steps[-1], t_full, end - t_full, "head_line",
                [(0, 1.0), (end - t_full - 0.25, 1.0), (end - t_full, 0.0)])
    t_text = start + 0.15
    draft.layer(text_path, t_text, end - t_text, "head_text",
                [(0, 0.0), (0.6, 1.0), (end - t_text - 0.25, 1.0), (end - t_text, 0.0)])


# ---- 組み立て ------------------------------------------------------------------------

MOTIONS = ["zoom_in", "pan_x", "zoom_out", "pan_y", "zoom_in", "pan_x_rev", "zoom_out", "pan_y_rev"]


def render_cached(cmd, out_path, stamp):
    """オープニング・エンディングの作り直しは時間がかかるので、材料が変わったときだけ作る"""
    stamp_path = out_path + ".json"
    if os.path.exists(out_path) and os.path.exists(stamp_path):
        with open(stamp_path, encoding="utf-8") as f:
            if json.load(f) == stamp:
                return out_path
    print(f"作成中: {os.path.basename(out_path)}（数分かかります）")
    subprocess.run([sys.executable] + cmd, check=True)
    with open(stamp_path, "w", encoding="utf-8") as f:
        json.dump(stamp, f, ensure_ascii=False)
    return out_path


def file_stamp(path):
    st = os.stat(path)
    return [os.path.abspath(path), st.st_size, int(st.st_mtime)]


def build(rows, photo_dir, music_dir, base, gen):
    dr = KisekiDraft(base)
    black = black_image(os.path.join(gen, "black.png"))

    # 1) メイントラックの並び（素材・長さ・次への切り替え）と、上に重ねる文字を決める
    items = []        # dict(path, kind, dur, motion, trans, src_start, texts=[...])
    music = []        # [(曲, 開始秒)]
    roll, ending_name = None, None
    t = 0.0
    photo_no = 0
    i = 0
    while i < len(rows):
        r = rows[i]
        kind = r["種類"]
        if kind == "オープニング":
            src = render_cached(
                [os.path.join(HERE, "render_opening.py"), OPEN_SRC, os.path.join(photo_dir, r["写真"]), r["テキスト"],
                 os.path.join(gen, "opening_raw.mp4")],
                os.path.join(gen, "opening_raw.mp4"),
                {"photo": file_stamp(os.path.join(photo_dir, r["写真"])), "title": r["テキスト"]})
            # 写真が画面いっぱいになった後も、次へのディゾルブが終わるまで続くように最後のコマを延ばす
            full = os.path.join(gen, "opening.mp4")
            if not os.path.exists(full) or os.path.getmtime(full) < os.path.getmtime(src):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", "tpad=stop_mode=clone:stop_duration=2",
                                "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", full], check=True)
            items.append(dict(path=full, kind="video", dur=OPEN_CUT, trans=DISSOLVE, texts=[]))
            t += OPEN_CUT
        elif kind == "BGM":
            music.append((os.path.join(music_dir, r["音楽"]), t))
        elif kind in ("写真", "動画"):
            title, date, cap = r.get("見出し", ""), zen_date(r.get("日付", "")), [
                ln for ln in split_lines(r.get("テキスト", "")) if ln]
            texts, at = [], TEXT_IN
            if title:
                hl = HEAD_LEN if cap else HEAD_ONLY
                texts.append(("head", title, date, at, at + hl))
                at += hl + CAP_GAP
            if cap:
                cl = max(CAP_MIN, CAP_PER_CHAR * sum(len(c) for c in cap))
                texts.append(("cap", cap, None, at, at + cl))
                at += cl
            dur = num(r.get("秒数"), max(PHOTO, at + TEXT_TAIL if texts else PHOTO))
            if kind == "動画":
                items.append(dict(path=os.path.join(photo_dir, r["写真"]), kind="video", dur=dur, trans=DISSOLVE,
                                  src_start=num(r.get("開始"), 0), texts=texts))
            else:
                path = os.path.join(photo_dir, r["写真"])
                w0, h0 = cg.image_size(path)
                if h0 > w0 or "全体" in r.get("配置", ""):
                    stem = os.path.splitext(r["写真"])[0]
                    path = blurred_backdrop(path, os.path.join(gen, f"bg_{stem}.jpg"))
                # 「上下」：人の写る横長の写真で、画面の中央に寄せる高さ（写真の上端0〜下端1）。顔が切れないように
                focus = num(r.get("上下"), None) if r.get("上下") else None
                motion = MOTIONS[photo_no % len(MOTIONS)]
                if focus is not None and motion.startswith("pan"):
                    motion = "zoom_out" if photo_no % 2 else "zoom_in"  # 人の写る写真は流さず、寄り引きだけ
                items.append(dict(path=path, kind="photo", dur=dur, trans=DISSOLVE, motion=motion, texts=texts,
                                  focus=focus))
                photo_no += 1
            t += dur
        elif kind == "間":
            if items:
                items[-1]["trans"] = FADE_BLACK
            text_end = GAP_TEXT_IN + GAP_TEXT_LEN
            dur = num(r.get("秒数"), text_end + GAP_TAIL)
            items.append(dict(path=black, kind="photo", dur=dur, trans=DISSOLVE,
                              texts=[("gap", split_lines(r["テキスト"]), None, GAP_TEXT_IN, text_end)]))
            t += dur
        elif kind == "スタッフ":
            # 同じ写真が続く行は、同じ人のメッセージの続き（ページ送り）
            pages = [r]
            while i + 1 < len(rows) and rows[i + 1]["種類"] == "スタッフ" and rows[i + 1]["写真"] == r["写真"]:
                i += 1
                pages.append(rows[i])
            side = "右" if (r.get("配置") or "左").startswith("右") else "左"
            bg = os.path.join(gen, f"staff_{len(items):03d}.jpg")
            staff_background(os.path.join(photo_dir, r["写真"]), side, bg)
            texts, at = [], STAFF_TEXT_IN
            for p in pages:
                lines = split_lines(p["テキスト"])
                if p.get("名前"):
                    lines += ["", p["名前"]]
                pl = num(p.get("秒数"), max(STAFF_PAGE_MIN, STAFF_PER_CHAR * sum(len(x) for x in lines)))
                texts.append(("staff", lines, side, at, at + pl))
                at += pl + STAFF_PAGE_GAP
            dur = at - STAFF_PAGE_GAP + STAFF_TAIL
            items.append(dict(path=bg, kind="photo", dur=dur, trans=DISSOLVE, texts=texts))
            t += dur
        elif kind == "集合写真":
            dur = num(r.get("秒数"), GROUP)
            texts = [("group", split_lines(r["テキスト"]), None, 2.5, dur - 1.0)] if r.get("テキスト") else []
            items.append(dict(path=os.path.join(photo_dir, r["写真"]), kind="photo", dur=dur, trans=DISSOLVE,
                              motion="zoom_in", texts=texts))
            t += dur
        elif kind == "エンドロール":
            paras, cur = [], []
            for ln in split_lines(r["テキスト"]):
                if ln:
                    cur.append(ln)
                elif cur:
                    paras.append(cur)
                    cur = []
            if cur:
                paras.append(cur)
            roll = paras
        elif kind == "エンディング":
            ending_name = r["テキスト"]
        i += 1

    # 2) エンドロール：黒画面に段落ごとの画像を下から上へ流す
    roll_start = None
    if roll:
        if items:
            items[-1]["trans"] = FADE_BLACK
        roll_start = t + ROLL_START
        imgs = roll_images(roll, os.path.join(gen, "roll"))
        last_y = imgs[-1][1] + (len(roll[-1]) - 1) * ROLL_PITCH + ROLL_GLYPH_H + 20
        speed = (H + last_y) / ROLL_LEN  # 参考動画は約120px/秒
        black_dur = roll_start + ROLL_TO_ENDING - t
        items.append(dict(path=black, kind="photo", dur=black_dur, trans=None, texts=[]))
        t += black_dur

    # 3) メイントラックを置き、文字を重ねる
    pos = 0.0
    for k, it in enumerate(items):
        nxt = k + 1 < len(items)
        trans = it["trans"] if nxt else None
        dr.add_main(it["path"], pos, it["dur"], trans, it["kind"], it.get("motion"), it.get("src_start", 0),
                    it.get("fit", False), it.get("focus"))
        for n, tx in enumerate(it["texts"]):
            kind, a, b, t0, t1 = tx
            s, e = pos + t0, pos + t1
            prefix = os.path.join(gen, f"t{k:03d}_{n}")
            if kind == "head":
                heading(dr, a, b, s, e, prefix)
            elif kind == "cap":
                caption_image(a, prefix + ".png")
                text_with_blur(dr, prefix + ".png", "h", 121, 41, s, e, "cap")
            elif kind == "gap":
                center_text_image(a, prefix + ".png", GAP_TEXT["size"], GAP_TEXT["track"], 56, cy=GAP_TEXT["cy"])
                d = e - s
                dr.layer(prefix + ".png", s, d, "gap", [(0, 0.0), (0.6, 1.0), (d - 0.5, 1.0), (d, 0.0)])
            elif kind == "staff":
                staff_text_image(a, b, prefix + ".png")
                text_with_blur(dr, prefix + ".png", "g", 9, 3.5, s, e, "staff")
            elif kind == "group":
                center_text_image(a, prefix + ".png", GROUP_TEXT["size"], GROUP_TEXT["track"], GROUP_TEXT["pitch"],
                                  bottom=GROUP_TEXT["bottom"])
                text_with_blur(dr, prefix + ".png", "h", 121, 41, s, e, "cap")
        pos += it["dur"]

    if roll:
        from PIL import Image
        tracks_free = {}
        for p, y_top in imgs:
            h = Image.open(p).height
            enter = roll_start + y_top / speed
            dur = (H + h) / speed
            ly = next(n for n in range(10) if tracks_free.get(n, 0) <= enter)
            tracks_free[ly] = enter + dur
            y0, y1 = -(H / 2 + h / 2) / (H / 2), (H / 2 + h / 2) / (H / 2)
            dr.layer(p, enter, dur, f"roll{ly}", [(0, 1.0), (dur, 1.0)], y=[(0, y0), (dur, y1)])

    # 4) ロゴと宛名カード（参考動画の最後を、宛名だけ差し替えたもの）
    if ending_name:
        src = render_cached([os.path.join(HERE, "render_ending.py"), END_SRC, ending_name,
                             os.path.join(gen, "ending.mp4")],
                            os.path.join(gen, "ending.mp4"), {"name": ending_name})
        _, _, total = cg.video_info(src)
        dur = total / SEC - END_SKIP
        dr.add_main(src, pos, dur, None, "video", None, END_SKIP)
        pos += dur

    # 5) BGM：曲は黒画面へのフェードに合わせて消し、黒画面の一言が出た少し後に次の曲を始める
    #    （BGMの行は「間」の行のすぐ後に書く）
    starts, p = [], 0.0
    for it in items:
        starts.append(p)
        p += it["dur"]
    fade_cuts = [starts[k] + it["dur"] for k, it in enumerate(items) if it["trans"] == FADE_BLACK]
    for song, at in music:
        start = at
        for k, it in enumerate(items):
            gap = [tx for tx in it["texts"] if tx[0] == "gap"]
            if gap and abs(starts[k] + it["dur"] - at) < 1e-3:
                start = starts[k] + gap[0][3] + MUSIC_AFTER_TEXT
        stop = next((c + MUSIC_STOP for c in fade_cuts if c > start + 1), pos)
        dr.add_audio(song, start, stop - start, 0.0, MUSIC_FADE)
    if roll:
        dr.add_audio(ENDROLL_BGM, roll_start, pos - roll_start, 0.0, 0.0)

    check_tracks(dr.d)
    return dr.d, int(round(pos * SEC)), len(items)


def check_tracks(d):
    """同じトラックの中で区間が重なっていないか（重なるとCapCutで崩れる）"""
    for tr_ in d["tracks"]:
        segs = sorted(tr_["segments"], key=lambda s: s["target_timerange"]["start"])
        for a, b in zip(segs, segs[1:]):
            ea = a["target_timerange"]["start"] + a["target_timerange"]["duration"]
            if ea > b["target_timerange"]["start"] + 1000:
                raise RuntimeError(f"トラックの区間が重なっています: {tr_['type']} {ea} > {b['target_timerange']['start']}")
        tr_["segments"] = segs


def find_file(path):
    """Macから来たファイル名は「が」が「か＋゛」に分かれていることがあるので、見た目が同じ名前も探す"""
    import unicodedata
    if os.path.exists(path):
        return path
    folder, name = os.path.split(path)
    key = unicodedata.normalize("NFC", name)
    for f in os.listdir(folder or "."):
        if unicodedata.normalize("NFC", f) == key:
            return os.path.join(folder, f)
    sys.exit(f"ファイルが見つかりません: {path}")


def copy_upright(src, dst):
    """スマホの写真は向きの情報だけで回っていることがあるので、画素ごと正しい向きに直してコピーする"""
    if src.lower().endswith((".jpg", ".jpeg")):
        from PIL import Image, ImageOps
        img = Image.open(src)
        if img.getexif().get(274, 1) != 1:
            ImageOps.exif_transpose(img).convert("RGB").save(dst, quality=95)
            return
    shutil.copy2(src, dst)


def main():
    args = sys.argv[1:]
    csv_path, photo_dir, name = args[0], args[1], args[2]
    rows = read_rows(csv_path)

    out_dir = os.path.join(cg.OUTPUT_ROOT, name)
    gen = os.path.join(out_dir, "素材", "_generated")
    photos_out = os.path.join(out_dir, "素材", "写真")
    music_out = os.path.join(out_dir, "素材", "音楽")
    for p in (gen, photos_out, music_out):
        os.makedirs(p, exist_ok=True)
    # CapCutはここに置いた写真・曲を読む（元のフォルダを動かしても崩れない）
    for r in rows:
        for col, dst_dir in (("写真", photos_out), ("音楽", music_out)):
            fn = r.get(col, "")
            if not fn:
                continue
            src = find_file(fn if os.path.isabs(fn) else os.path.join(photo_dir, fn))
            dst = os.path.join(dst_dir, os.path.basename(fn))
            if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
                copy_upright(src, dst)
            r[col] = os.path.basename(fn)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    print(f"作品フォルダ: {out_dir}")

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

    content, total, n = build(rows, photos_out, music_out, base, gen)
    content["duration"] = total

    os.makedirs(cg.BACKUP_ROOT, exist_ok=True)
    backup = os.path.join(cg.BACKUP_ROOT, f"{name}_{time.strftime('%Y%m%d_%H%M%S')}")
    shutil.copytree(proj, backup)

    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    for folder in (proj, tl_dir):
        for fname in ("draft_content.json", "template-2.tmp"):
            with open(os.path.join(folder, fname), "w", encoding="utf-8") as f:
                f.write(text)
    meta_path = os.path.join(proj, "draft_meta_info.json")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["tm_duration"] = total
    meta["tm_draft_modified"] = int(time.time() * 1_000_000)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))

    # CapCutのホーム画面の一覧は別のファイルに長さを覚えていて、0秒のままだと空のプロジェクトとして開かれる
    root_path = os.path.join(cg.DRAFT_ROOT, "root_meta_info.json")
    with open(root_path, encoding="utf-8") as f:
        root = json.load(f)
    for e in root.get("all_draft_store", []):
        if e.get("draft_name") == name or os.path.normpath(e.get("draft_fold_path", "")) == os.path.normpath(proj):
            e["tm_duration"] = total
            e["tm_draft_modified"] = meta["tm_draft_modified"]
    with open(root_path, "w", encoding="utf-8") as f:
        json.dump(root, f, ensure_ascii=False, separators=(",", ":"))

    print(f"完了: {n}カット / {total / SEC:.1f}秒 → プロジェクト「{name}」")
    print(f"元の状態のバックアップ: {backup}")
    print("書き出し（参考動画と同じ規格）: 解像度1080p・ビットレートはカスタムで13000kbps・H.264・MP4・フレームレート29.97fps")


if __name__ == "__main__":
    main()
