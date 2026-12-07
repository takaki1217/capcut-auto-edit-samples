"""葵建設様（@aoi_kensetsu_）の「静止画POP型」リール（縦 1080x1920）

施工写真（静止画）だけで作れる、使い回しやすいリール。葵建設様の資料と同じ Noto Sans JP の太字・深い緑・
オレンジのアクセント（CTA）。本編の文字はアカウントのトンマナ（白い太字ゴシック＋濃いグレーの影）に合わせる。分析で決めた「冒頭3秒のルール」に合わせている：
  0〜1秒  問い・驚きの一言を大きく（飾りの枠は付けない）。文字のかたまりは画面の真ん中（葵建設様の特徴）
  1〜3秒  最初の切り替えは1.5秒以内（表紙の後半で、この先の写真をチラ見せする）
  3秒以降 1カット2〜3秒でポイントを見せ、全体は15〜20秒。最後は保存とプロフィールへの誘導

使い方:
  python clients/aoi/aoi_reel.py 台本.csv 素材フォルダ "CapCutのプロジェクト名" --folder 葵建設\\作品名 [--frames]
  --frames を付けると、CapCutには書かずに各場面の見た目（場面の一覧.jpg）・サムネ・共有用CTAだけ作る

台本の列:
  種類   表紙 / アイデア / シーン（番号の札を自動で付けないアイデア） / ツアー（ルームツアー：札は「ROOM TOUR」、文字は上に小さめ） / CTA
  写真   素材フォルダの写真（写真/〇〇.jpg）。表紙は「;」区切りで、1枚目が主役、2枚目以降は後半にチラ見せ
  中心X  横長の写真を縦に切り出すときの中心（左0〜右1）。表紙のチラ見せは各アイデアの値を使う
  ラベル 大きな文字の上の小さな一言。アイデアは空なら「＼ アイデア1 ／」…と自動で番号
  テキスト 大きな文字。「／」で2行（1行目は小さめ）。【】の言葉は黄色
  サブ   白い札の一言
  動き   背景の写真の動き（寄る / 引く / パン下 / パン上 / パン右 / パン左）。空なら場面ごとに自動で変える
  秒     その場面の長さ（空なら アイデア2.6・CTA3.8）
  （動画を使うとき）
  元動画 ルームツアーなどの元の動画（素材フォルダからの場所か、フルパス）。写真の列に書いた場所へ切り出す
  範囲   使う所「3:45.5-3:50.0」。速度 1.5 なら1.5倍速（歩きのブレを抑える）。HDRの動画は普通の明るさに直す
  位置   文字のかたまりの中心の高さ（上0〜下1）。空なら場面の決まりの高さ
  丸     表紙の写真に赤丸を描く範囲「x0,y0,x1,y1」（元の写真のpx）。写真はその丸へゆっくり寄る
  CTAの写真の列に動画（動画/CTA_動き.mp4）を書くと、共有用の動くCTAをそのまま最後に付ける（音も）
ナレーションは入れない（文字とBGM・効果音だけ。先方が文字を差し替えて使い回しやすいように）
"""
import csv
import json
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import capcut_gen as cg  # noqa: E402
import narration_reel as nr  # noqa: E402
import variety_reel as vr  # noqa: E402

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

W, H = cg.W, cg.H
SEC = cg.SEC
SS = 2  # 2倍で描いてから縮める

# 色：ロゴの緑・資料の深い緑・薄い緑・生成り・オレンジ（資料の「0〜1秒」の色）・強調の黄色
BRAND = {"green": (45, 96, 53), "ink": (31, 74, 56), "light": (226, 238, 230), "cream": (247, 245, 239),
         "orange": (236, 150, 40), "yellow": (255, 218, 80), "logo": "写真/ロゴ.png"}
CTA = {"area": "つくば・守谷・牛久・土浦で建てる", "save1": "気になったら", "save2": "【保存】して見返してね",
       "lead": "施工事例50件以上・資料請求は", "button": "プロフィールのリンクから", "handle": "@aoi_kensetsu_",
       "photos": []}  # 空なら台本のアイデアの写真から3枚
TIMING = {"idea": 2.6, "cta": 3.8, "hook_main": 1.3, "flash": 0.22, "trans": 300_000}
BGM = {"file": "BGM/Morning_しゃろう.mp3", "at": 0.0, "volume": 0.8}  # ナレーションがないので、BGMが主役の音（-17LUFSにそろえた曲の0.8倍）
SE = {"pop": 0.55, "jan": 0.5, "kira": 0.4, "hook": 0.45}
# 音源ファイルの効果音（素材フォルダからの場所）。効果音ラボの音は再配布になるので、素材フォルダにだけ置く
SE_FILES = {"hook": "効果音/kira2.mp3", "jan": "効果音/jajean1.mp3"}  # 冒頭の一言「キラーン」・答えの「ジャジャーン」
RED = (226, 45, 45)  # 表紙の問いの赤丸
TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


# ---- 文字と部品 ---------------------------------------------------------------------

def F(size, weight=900):
    return cg._heavy(int(size * SS), weight)


def _new():
    return Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))


def _save(img, path):
    img.resize((W, H), Image.LANCZOS).save(path)
    return path


def _width(text, size, emph=1.12, weight=900):
    return sum(F(size * (emph if hi else 1), weight).getlength(t) for t, hi in nr._parts(text))


def _fit(text, size, max_w=980, emph=1.12, weight=900):
    w = _width(text, size, emph, weight) / SS
    return size * min(1.0, max_w / w) if w else size


def shadow_under(layer, dx=5, dy=9, blur=12, alpha=0.5, color=None):
    """文字や札の下に、やわらかい影を落とす"""
    color = color or (14, 36, 24)
    a = layer.split()[3]
    sh = a.filter(ImageFilter.GaussianBlur(blur * SS)).point(lambda v: int(v * alpha))
    sh = sh.transform(a.size, Image.AFFINE, (1, 0, -dx * SS, 0, 1, -dy * SS))
    out = Image.new("RGBA", layer.size, (*color, 0))
    out.putalpha(sh)
    return Image.alpha_composite(out, layer)


def white_text(img, text, base, size, emph=1.12, max_w=980):
    """アカウントのトンマナ：白い太字ゴシック＋右下に落ちる濃いグレーの影（ふち・色の強調なし）。
    【】の言葉は色を変えず、少し大きくするだけ。base＝文字の下のそろえる線（px）"""
    size = _fit(text, size, max_w, emph)
    layer = _new()
    d = ImageDraw.Draw(layer)
    x = W * SS / 2 - _width(text, size, emph) / 2
    for t, h in nr._parts(text):
        f = F(size * (emph if h else 1))
        d.text((x, base * SS), t, font=f, fill=(255, 255, 255, 255), anchor="ls")
        x += f.getlength(t)
    k = size / 100
    layer = shadow_under(layer, 7 * k, 7 * k, 1.5, 0.78, (52, 52, 52))   # くっきりした影
    img.alpha_composite(shadow_under(layer, 0, 2, 10, 0.25, (30, 30, 30)))  # まわりのうすい影


def big_line(img, text, base, size, color=(255, 255, 255), hi=None, stroke=9, emph=1.12, max_w=980):
    """（CTA以外では使わない）白い太字＋深い緑のふち。【】の言葉は黄色"""
    hi = hi or BRAND["yellow"]
    size = _fit(text, size, max_w, emph)
    layer = _new()
    d = ImageDraw.Draw(layer)
    x = W * SS / 2 - _width(text, size, emph) / 2
    for t, h in nr._parts(text):
        f = F(size * (emph if h else 1))
        d.text((x, base * SS), t, font=f, fill=(*(hi if h else color), 255), anchor="ls",
               stroke_width=int(stroke * SS), stroke_fill=(*BRAND["ink"], 255))
        x += f.getlength(t)
    img.alpha_composite(shadow_under(layer))


def pill(img, cx, cy, text, size, fill, color, pad_x=34, pad_y=16, weight=900, shadow=True, emph_color=None):
    """角の丸い札（ラベル・白い一言・ボタン）"""
    f = F(size, weight)
    tw = _width(text, size, 1.0, weight)
    h = (size * 1.0 + pad_y * 2) * SS
    w = tw + pad_x * 2 * SS
    layer = _new()
    d = ImageDraw.Draw(layer)
    x0, y0 = cx * SS - w / 2, cy * SS - h / 2
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=h / 2, fill=(*fill, 255))
    x = cx * SS - tw / 2
    for t, hi in nr._parts(text):
        d.text((x, cy * SS + size * SS * 0.02), t, font=f, fill=(*((emph_color or color) if hi else color), 255),
               anchor="lm")
        x += f.getlength(t)
    img.alpha_composite(shadow_under(layer, 3, 6, 8, 0.35) if shadow else layer)


def badge(img, cx, cy, text, r=92, angle=-10):
    """オレンジの丸いバッジ（「保存版」など）。少し傾けてポップに"""
    s = int(r * 2.3 * SS)
    b = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(b)
    c = s / 2
    d.ellipse((c - r * SS, c - r * SS, c + r * SS, c + r * SS), fill=(*BRAND["orange"], 255),
              outline=(255, 255, 255, 255), width=int(6 * SS))
    size = r * 0.52
    d.text((c, c + size * SS * 0.04), text, font=F(size), fill=(255, 255, 255, 255), anchor="mm")
    b = b.rotate(-angle, resample=Image.BICUBIC)
    layer = _new()
    layer.alpha_composite(b, (int(cx * SS - s / 2), int(cy * SS - s / 2)))
    img.alpha_composite(shadow_under(layer, 4, 8, 10, 0.35))


# ---- 写真 ---------------------------------------------------------------------------

def vertical_photo(material_dir, rel, cx, out_path, shade=True, center=None):
    """横長の写真を、中心Xの位置で縦（9:16）に切り出す。文字のある真ん中を少し暗くして白い文字を読みやすく"""
    im = Image.open(os.path.join(material_dir, rel)).convert("RGB")
    w, h = im.size
    cw = min(w, int(h * 9 / 16))
    ch = int(cw * 16 / 9)
    x0 = int(min(max(0, cx * w - cw / 2), w - cw))
    y0 = (h - ch) // 2
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((1440, 2560), Image.LANCZOS)
    if shade:
        g = Image.new("L", (1, 2560))
        for y in range(2560):
            t = y / 2560
            g.putpixel((0, y), int(255 * 0.36 * math.exp(-((t - (center or TEXT["center"])) / 0.2) ** 2)))
        dark = Image.new("RGB", im.size, (20, 20, 20))
        im = Image.composite(dark, im, g.resize(im.size))
    im.save(out_path, quality=93)
    return out_path


def _round_photo(material_dir, rel, cx, size, radius):
    im = Image.open(os.path.join(material_dir, rel)).convert("RGB")
    w, h = im.size
    s = min(w, h)
    x0 = int(min(max(0, cx * w - s / 2), w - s))
    im = im.crop((x0, (h - s) // 2, x0 + s, (h - s) // 2 + s)).resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    im = im.convert("RGBA")
    im.putalpha(m)
    return im


# ---- 動画 ---------------------------------------------------------------------------

def _sec(t):
    m, _, x = t.strip().rpartition(":")
    return (float(m) * 60 if m else 0.0) + float(x)


def prepare_video(material_dir, r):
    """元動画の「範囲」を、縦1080x1920・30fps・速度を変えて切り出す（作ってあれば作り直さない）"""
    out = os.path.join(material_dir, r["写真"].strip())
    src = (r.get("元動画") or "").strip()
    if not src or os.path.exists(out):
        return out
    import subprocess
    a, b = [_sec(x) for x in r["範囲"].split("-")]
    sp = float(r.get("速度") or 1.0)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=color_transfer", "-of", "csv=p=0", os.path.join(material_dir, src)],
                          capture_output=True, text=True).stdout
    vf = (TONEMAP + "," if ("b67" in info or "2084" in info) else "") + \
        f"setpts=PTS/{sp},scale=1080:1920:flags=lanczos,fps=30,format=yuv420p"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-t", str(b - a), "-i", os.path.join(material_dir, src),
                    "-vf", vf, "-an", "-c:v", "libx264", "-crf", "16", "-preset", "medium", out], check=True)
    return out


def shade_layer(center, path, strength=0.36):
    """動画の上に重ねる、文字のある高さだけ少し暗くする帯（写真の場面と同じ暗さ）"""
    a = Image.new("L", (1, H))
    for y in range(H):
        a.putpixel((0, y), int(255 * strength * math.exp(-((y / H - center) / 0.2) ** 2)))
    img = Image.new("RGBA", (W, H), (20, 20, 20, 0))
    img.putalpha(a.resize((W, H)))
    img.save(path)
    return path


def hook_video(material_dir, r, out_path, still_path, seconds, center, fps=30):
    """表紙：写真を縦に切り出し、赤丸の所へゆっくり寄る。赤丸は手で描くように0.45秒から描き足す"""
    import subprocess
    im = Image.open(os.path.join(material_dir, r["写真"].split(";")[0].strip())).convert("RGB")
    w, h = im.size
    cw = min(w, int(h * 9 / 16))
    x0 = int(min(max(0, _cx(r) * w - cw / 2), w - cw))
    y0 = (h - int(cw * 16 / 9)) // 2
    k = W / cw  # 元の写真 → 画面
    base = im.crop((x0, y0, x0 + cw, y0 + int(cw * 16 / 9))).resize((W, H), Image.LANCZOS)
    g = Image.new("L", (1, H))
    for y in range(H):
        g.putpixel((0, y), int(255 * 0.42 * math.exp(-((y / H - center) / 0.2) ** 2)))
    base = Image.composite(Image.new("RGB", (W, H), (20, 20, 20)), base, g.resize((W, H)))
    bx0, by0, bx1, by1 = [float(v) for v in r["丸"].split(",")]
    cx, cy = ((bx0 + bx1) / 2 - x0) * k, ((by0 + by1) / 2 - y0) * k
    rx, ry = (bx1 - bx0) / 2 * k * 1.45 + 30, (by1 - by0) / 2 * k * 1.3 + 30

    def ring(img, prog, zoom):
        """赤丸（白いふち付き）。prog 0〜1 で描き足す。画面は zoom 倍で cx,cy に寄っている"""
        if prog <= 0:
            return img
        layer = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        pts = []
        n = int(140 * prog) + 2
        for i in range(n):
            t = -1.9 + 2 * math.pi * 1.08 * prog * i / (n - 1)  # 少し行き過ぎて閉じる（手描きの感じ）
            wob = 1 + 0.035 * math.sin(3 * t + 0.7)
            px = cx + (W / 2 - cx) * 0 + rx * wob * math.cos(t)
            py = cy + ry * wob * math.sin(t) * (1 + 0.04 * (t > 4))
            # 寄り（zoom）に合わせて位置を変換
            px = W / 2 + (px - zc[0]) * zoom
            py = H / 2 + (py - zc[1]) * zoom
            pts.append((px * SS, py * SS))
        d.line(pts, fill=(255, 255, 255, 255), width=int(22 * SS * zoom), joint="curve")
        d.line(pts, fill=(*RED, 255), width=int(13 * SS * zoom), joint="curve")
        layer = layer.resize((W, H), Image.LANCZOS)
        img = img.convert("RGBA")
        img.alpha_composite(shadow_under(layer, 2, 5, 6, 0.35) if False else layer)
        return img.convert("RGB")

    # 寄る中心：画面の中心から丸の中心へ少しずつ
    frames_dir = out_path + "_frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    os.makedirs(frames_dir)
    n = int(seconds * fps)
    for f in range(n):
        t = f / fps
        e = t / seconds
        zoom = 1.0 + 0.14 * (1 - (1 - e) ** 2)
        zc = (W / 2 + (cx - W / 2) * 0.5 * e, H / 2 + (cy - H / 2) * 0.5 * e)
        box = (zc[0] - W / 2 / zoom, zc[1] - H / 2 / zoom, zc[0] + W / 2 / zoom, zc[1] + H / 2 / zoom)
        fr = base.transform((W, H), Image.EXTENT, box, Image.BICUBIC)
        prog = min(1.0, max(0.0, (t - 0.45) / 0.4))
        prog = 1 - (1 - prog) ** 2
        fr = ring(fr, prog, zoom)
        fr.save(os.path.join(frames_dir, f"f{f:04d}.jpg"), quality=93)
    zc = (W / 2, H / 2)
    ring(base, 1.0, 1.0).save(still_path, quality=93)  # サムネ・一覧用（寄る前の画に丸）
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", os.path.join(frames_dir, "f%04d.jpg"),
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out_path], check=True)
    shutil.rmtree(frames_dir, ignore_errors=True)
    return out_path


# ---- 場面 ---------------------------------------------------------------------------

def read_rows(path):
    with open(path, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if (r.get("種類") or "").strip()]


def _cx(r):
    try:
        return float(r.get("中心X") or 0.5)
    except ValueError:
        return 0.5


def _lines(text):
    return [t for t in (text or "").split("／") if t]


# 文字のかたまりは画面の真ん中に大きく（葵建設様のリールの特徴）。CENTER＝かたまりの中心の高さ（画面の上0〜下1）
# 冒頭の文字がいちばん大きく、中盤（アイデア）はそれより小さく（ユーザー指定）
# 中盤は少し上（画面の上から1/3あたり）に置き、写真の主役（下半分）を見せる
TEXT = {"center": 0.34, "label": 58, "small": 88, "big": 110, "one": 118, "sub": 56, "max_w": 980}
# ルームツアー：小さく「ROOM TOUR」・場所の名前（大）・暮らしの一言（小）。全カット同じ位置で、表紙より小さく
TEXT_TOUR = {"center": 0.2, "label": 44, "small": 88, "big": 104, "one": 108, "sub": 56, "max_w": 980}
TEXT_HOOK = {"center": 0.45, "label": 72, "small": 150, "big": 150, "one": 150, "sub": 66, "max_w": 1030, "hook": True}  # 表紙は1行で横幅いっぱい


def block_bases(n_lines, has_label, has_sub, t=TEXT):
    """ラベル・大きな文字・サブの、文字の下のそろえる線（px）。かたまり全体が CENTER に来るように並べる"""
    rows, y = [], 0
    if has_label:
        y += t["label"]
        rows.append(("label", y))
        y += 44
    if n_lines == 1:
        y += t["one"]
        rows.append(("head0", y))
    else:
        y += t["small"]
        rows.append(("head0", y))
        y += 40 + t["big"]
        rows.append(("head1", y))
    if has_sub:
        y += 62 + t["sub"]
        rows.append(("sub", y))
    top = t["center"] * H - y / 2
    return {k: top + v for k, v in rows}


def headline(img, text, pos, t=TEXT):
    """大きな文字（2行なら1行目が小さめの前置き。表紙は1行で横幅いっぱい）"""
    lines = _lines(text)
    emph = 1.0 if t.get("hook") else 1.12
    if len(lines) == 1:
        white_text(img, lines[0], pos["head0"], t["one"], emph=emph, max_w=t["max_w"])
    else:
        white_text(img, lines[0], pos["head0"], t["small"], emph=emph, max_w=t["max_w"])
        white_text(img, lines[1], pos["head1"], t["big"], emph=emph, max_w=t["max_w"])


def parts_for(r, n, material_dir, asset_dir, ideas):
    """場面ごとの重ねる画像。[(画像, 出す秒, 動き, 効果音)] と、写真（表紙はチラ見せの写真も）"""
    kind = r["種類"].strip()
    p = os.path.join(asset_dir, f"s{n:02d}")
    parts = []
    rel = (r.get("写真") or "").strip()
    if kind == "CTA" and cg.is_video(rel):
        # 共有用の動くCTAをそのまま最後に付ける（効果音も動画の音を使う）
        path = os.path.join(material_dir, rel)
        still = cg.video_frame(path, 3.5, f"{p}_still.jpg")
        return {"photos": [still], "bg": None, "parts": [], "video": path, "audio": True}
    if kind == "CTA":
        layers = cta_layers(material_dir, asset_dir, ideas, prefix=p)
        return {"photos": [], "bg": layers[0], "parts": layers[1]}
    t = dict(TEXT_HOOK if kind == "表紙" else TEXT_TOUR if kind == "ツアー" else TEXT)
    if (r.get("位置") or "").strip():
        t["center"] = float(r["位置"])
    video = None
    photos = [s.strip() for s in r["写真"].split(";") if s.strip()]
    if (r.get("丸") or "").strip():
        main = f"{p}_photo.jpg"
        video = hook_video(material_dir, r, f"{p}_hook.mp4", main, durations([r])[0], t["center"])
    elif cg.is_video(photos[0]):
        video = prepare_video(material_dir, r)
        main = cg.video_frame(video, 1.2, f"{p}_photo.jpg")
        parts.append((shade_layer(t["center"], f"{p}_shade.png"), 0.0, "still", ""))
    else:
        main = vertical_photo(material_dir, photos[0], _cx(r), f"{p}_photo.jpg", center=t["center"])
    flashes = []
    if kind == "表紙" and not video:
        for k, (rel, cx) in enumerate([(i["写真"].strip(), _cx(i)) for i in ideas]):
            flashes.append(vertical_photo(material_dir, rel, cx, f"{p}_flash{k}.jpg", center=TEXT_HOOK["center"]))
    # 上の札
    label = (r.get("ラベル") or "").strip()
    if kind == "アイデア" and not label:
        label = f"＼ アイデア{ideas.index(r) + 1} ／"
    if kind == "ツアー" and not label:
        label = "ROOM TOUR"
    sub = (r.get("サブ") or "").strip()
    pos = block_bases(len(_lines(r.get("テキスト", ""))), bool(label), bool(sub), t)
    fx_head = (r.get("効果音") or "").strip() or ("hook" if kind == "表紙" else "pop")
    if label:
        img = _new()
        white_text(img, label, pos["label"], t["label"])
        if kind == "ツアー" and label == "ROOM TOUR":  # 毎カット同じ札なので、ぽんと出さず静かに
            parts.append((_save(img, f"{p}_label.png"), 0.0, "fade", ""))
        else:
            parts.append((_save(img, f"{p}_label.png"), 0.05, "pop", "pop" if kind in ("アイデア", "シーン", "ツアー") else ""))
    img = _new()
    headline(img, r.get("テキスト", ""), pos, t)
    parts.append((_save(img, f"{p}_head.png"), 0.18, "pop", fx_head))
    if sub:
        img = _new()
        white_text(img, sub, pos["sub"], t["sub"], emph=1.0)
        parts.append((_save(img, f"{p}_sub.png"), 0.5, "up", ""))
    return {"photos": [main] + flashes, "bg": None, "parts": parts, "video": video}


def cta_layers(material_dir, asset_dir, ideas, prefix):
    """最後の画面：生成りの背景・ロゴ・エリアの札・保存の呼びかけ・写真3枚・プロフィールへのボタン"""
    bg = Image.new("RGB", (W * SS, H * SS), BRAND["cream"])
    d = ImageDraw.Draw(bg)
    # ポップな丸い飾り（薄い緑とオレンジ）
    for cx, cy, r, col in [(1010, 120, 230, BRAND["light"]), (40, 1740, 260, BRAND["light"]),
                           (150, 600, 26, BRAND["orange"]), (960, 640, 16, BRAND["green"]),
                           (930, 1560, 22, BRAND["orange"]), (120, 1260, 14, BRAND["green"])]:
        d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), fill=col)
    bg_path = os.path.join(asset_dir, "cta_bg.jpg")
    bg.resize((W, H), Image.LANCZOS).save(bg_path, quality=95)
    parts = []
    # ロゴ
    img = _new()
    logo = Image.open(os.path.join(material_dir, BRAND["logo"])).convert("RGBA")
    lw = 640 * SS
    logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
    img.alpha_composite(logo, (int(W * SS / 2 - lw / 2), int(300 * SS - logo.height / 2)))
    parts.append((_save(img, f"{prefix}_logo.png"), 0.0, "fade", ""))
    img = _new()
    pill(img, W / 2, 485, CTA["area"], 38, BRAND["green"], (255, 255, 255), shadow=False)
    parts.append((_save(img, f"{prefix}_area.png"), 0.15, "pop", "pop"))
    # 保存の呼びかけ
    img = _new()
    d = ImageDraw.Draw(img)
    for text, base, size in [(CTA["save1"], 650, 70), (CTA["save2"], 770, 88)]:
        size = _fit(text, size, 960)
        x = W * SS / 2 - _width(text, size) / 2
        for t, h in nr._parts(text):
            f = F(size * (1.12 if h else 1))
            d.text((x, base * SS), t, font=f, fill=(*(BRAND["orange"] if h else BRAND["ink"]), 255), anchor="ls")
            x += f.getlength(t)
    parts.append((_save(img, f"{prefix}_save.png"), 0.35, "pop", "pop"))
    # 写真3枚（白いふち）
    img = _new()
    picks = CTA["photos"] or [(i["写真"].strip(), _cx(i)) for i in ideas[:3]]
    size, gap = 290, 26
    x0 = W / 2 - (size * 3 + gap * 2) / 2
    for k, (rel, cx) in enumerate(picks[:3]):
        ph = _round_photo(material_dir, rel, cx, (size - 12) * SS, 26 * SS)
        frame = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
        ImageDraw.Draw(frame).rounded_rectangle((0, 0, size * SS - 1, size * SS - 1), radius=32 * SS,
                                                fill=(255, 255, 255, 255))
        frame.alpha_composite(ph, (6 * SS, 6 * SS))
        img.alpha_composite(frame, (int((x0 + k * (size + gap)) * SS), int(860 * SS)))
    parts.append((_save(shadow_under(img, 3, 8, 12, 0.25), f"{prefix}_photos.png"), 0.6, "up", ""))
    # 実例と資料請求 → ボタン → アカウント
    img = _new()
    d = ImageDraw.Draw(img)
    d.text((W * SS / 2, 1270 * SS), CTA["lead"], font=F(44, 800), fill=(*BRAND["ink"], 255), anchor="ms")
    bw, bh, by = 860, 128, 1380
    d.rounded_rectangle(((W / 2 - bw / 2) * SS, (by - bh / 2) * SS, (W / 2 + bw / 2) * SS, (by + bh / 2) * SS),
                        radius=bh / 2 * SS, fill=(*BRAND["green"], 255))
    f = F(50)
    tw = f.getlength(CTA["button"])
    tri = 30 * SS
    x = W * SS / 2 - (tw + tri + 20 * SS) / 2
    d.text((x, by * SS + 2 * SS), CTA["button"], font=f, fill=(255, 255, 255, 255), anchor="lm")
    tx = x + tw + 20 * SS
    d.polygon([(tx, by * SS - tri / 2), (tx + tri * 0.9, by * SS), (tx, by * SS + tri / 2)], fill=(*BRAND["yellow"], 255))
    d.text((W * SS / 2, 1505 * SS), CTA["handle"], font=F(42, 700), fill=(*BRAND["green"], 255), anchor="ms")
    parts.append((_save(shadow_under(img, 3, 7, 10, 0.2), f"{prefix}_button.png"), 0.9, "pop", "kira"))
    return bg_path, parts


def compose(scene):
    """場面の完成形（一覧・サムネ・共有用CTA）"""
    if scene["bg"]:
        img = Image.open(scene["bg"]).convert("RGBA")
    else:
        img = Image.open(scene["photos"][0]).convert("RGBA").resize((W, H), Image.LANCZOS)
    for p, *_ in scene["parts"]:
        img.alpha_composite(Image.open(p).convert("RGBA"))
    return img.convert("RGB")


def frame_sheet(scenes, out_path):
    frames = [compose(s) for s in scenes]
    tw, th = 360, 640
    sheet = Image.new("RGB", (tw * len(frames) + 20 * (len(frames) + 1), th + 40), (40, 40, 40))
    for k, f in enumerate(frames):
        sheet.paste(f.resize((tw, th), Image.LANCZOS), (20 + k * (tw + 20), 20))
    sheet.save(out_path, quality=90)
    return frames


# ---- 動き ---------------------------------------------------------------------------

def up_keys(dur, y):
    return [("KFTypePositionY", [(0, y - 0.02), (300_000, y)]),
            ("KFTypeAlpha", [(0, 0.0), (250_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


def fade_keys(dur, y):
    return [("KFTypeAlpha", [(0, 0.0), (300_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


KEYS = {"pop": vr.pop_keys, "up": up_keys, "fade": fade_keys, "still": lambda dur, y: []}


# 背景の写真の動き。文字が真ん中にあるので、主役（棚・ボウルなど）が文字の外に見えるように写真ごとに選ぶ。
# 寄る / 引く / パン下（上から下へ見ていく）/ パン上 / パン右 / パン左
MOVES_DEFAULT = ["寄る", "パン右", "寄る", "パン下", "引く"]


def move_photo(seg, dur, move):
    kf = seg["common_keyframes"]
    big = 1.14  # パンするときの大きさ（はみ出た分だけ動かせる）
    if move in ("寄る", "引く"):
        a, b = (1.0, 1.1) if move == "寄る" else (1.12, 1.02)
        seg["clip"]["scale"] = {"x": a, "y": a}
        kf.append(cg.keyframe("KFTypeScaleX", dur, a, b))
        return
    seg["clip"]["scale"] = {"x": big, "y": big}
    m = (big - 1) * 0.85  # 端が見えない範囲で動かす（画面の半分＝1.0）
    prop, a, b = {"パン下": ("KFTypePositionY", -m, m), "パン上": ("KFTypePositionY", m, -m),
                  "パン右": ("KFTypePositionX", m, -m), "パン左": ("KFTypePositionX", -m, m)}[move]
    kf.append(cg.keyframe(prop, dur, a, b))


def durations(rows):
    out = []
    for r in rows:
        kind = r["種類"].strip()
        default = {"表紙": TIMING["hook_main"] + TIMING["flash"] * 5, "CTA": TIMING["cta"]}.get(kind, TIMING["idea"])
        try:
            out.append(float(r.get("秒") or default))
        except ValueError:
            out.append(default)
    return out


def build(rows, scenes, material_dir, base, asset_dir):
    draft = cg.Draft(base)
    sfx = vr.make_sfx(asset_dir)
    import subprocess
    for name, rel in SE_FILES.items():
        src = os.path.join(material_dir, rel)
        if os.path.exists(src):
            # 頭の無音を切り、大きさをそろえる
            out = os.path.join(asset_dir, f"se_{name}.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
                            "silenceremove=start_periods=1:start_threshold=-50dB,loudnorm=I=-16:TP=-1.5",
                            "-ar", "48000", "-ac", "2", out], check=True)
            sfx[name] = out
    durs = durations(rows)
    t = 0.0
    for i, (r, sc, dur) in enumerate(zip(rows, scenes, durs)):
        start, length = int(t * SEC), int(dur * SEC)
        last = i == len(rows) - 1
        nxt_cta = not last and rows[i + 1]["種類"].strip() == "CTA"
        if sc.get("video"):
            draft.add_video(sc["video"], 0, start, length, not last, TIMING["trans"])
            if sc.get("audio"):
                wav = os.path.join(asset_dir, f"s{i:02d}_audio.wav")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", sc["video"], "-vn", "-ar", "48000", "-ac", "2", wav],
                               check=True)
                nr.add_audio(draft, wav, start, min(length, int(nr.duration(wav) * SEC)), 3, 1.0, "sfx")
        elif sc["bg"]:
            draft.add_photo(sc["bg"], start, length, "none", False)
        elif len(sc["photos"]) > 1:
            # 表紙：主役の写真 → この先の写真を短くチラ見せ（切り替えは1.5秒以内）
            m = int(TIMING["hook_main"] * SEC)
            draft.add_photo(sc["photos"][0], start, m, "zoom", False)
            rest = sc["photos"][1:]
            fl = (length - m) // len(rest)
            for k, ph in enumerate(rest):
                s = start + m + k * fl
                draft.add_photo(ph, s, (start + length - s) if k == len(rest) - 1 else fl, "none", False)
        else:
            draft.add_photo(sc["photos"][0], start, length, "none", nxt_cta or (not last), TIMING["trans"])
            move_photo(draft.video_track["segments"][-1], length,
                       (r.get("動き") or "").strip() or MOVES_DEFAULT[i % len(MOVES_DEFAULT)])
        for k, (p, at, motion, fx) in enumerate(sc["parts"]):
            s2 = start + int(at * SEC)
            nr.add_cropped(draft, p, s2, start + length - 60_000 - s2, 40 + k, KEYS[motion])
            if fx in sfx:
                ln = min(int(nr.duration(sfx[fx]) * SEC), 2_000_000) if fx in SE_FILES else 900_000
                nr.add_audio(draft, sfx[fx], s2, ln, 2 if k % 2 == 0 else 3, SE.get(fx, 0.5), "sfx")
        t += dur
    total = t
    if BGM.get("file"):
        vr.BGM["file_at"] = BGM.get("at", 0.0)
        bgm = vr.make_bgm_file(os.path.join(material_dir, BGM["file"]), os.path.join(asset_dir, "bgm.wav"), total)
        nr.add_audio(draft, bgm, 0, int(total * SEC), 4, BGM["volume"], "bgm")
    draft.d["duration"] = int(total * SEC)
    return draft.d, int(total * SEC), len(rows)


def share_cta(scene, out_dir):
    """葵建設様に渡す、CTAだけのファイル（画像と4秒の動画）"""
    folder = os.path.join(out_dir, "共有用CTA")
    os.makedirs(folder, exist_ok=True)
    png = os.path.join(folder, "葵建設_CTA.png")
    compose(scene).save(png)
    mp4 = os.path.join(folder, "葵建設_CTA_4秒.mp4")
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", png, "-t", "4", "-r", "30",
                    "-vf", "fade=t=in:st=0:d=0.3,format=yuv420p", "-c:v", "libx264", "-crf", "18", mp4], check=True)
    moving = animated_cta(scene, os.path.join(folder, "葵建設_CTA_動き.mp4"), os.path.dirname(scene["bg"]))
    return png, mp4, moving


def _pop_scale(t):
    """本編の pop_keys と同じ動き：0.6 → 1.08 → 0.98 → 1.0（秒）"""
    pts = [(0, 0.6), (0.15, 1.08), (0.26, 0.98), (0.34, 1.0)]
    if t >= pts[-1][0]:
        return 1.0
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return 1.0


def animated_cta(scene, out_path, asset_dir, seconds=4.0, fps=30):
    """動きのあるCTA動画：背景の上に、ロゴ（ふわっと）→札・文字・ボタン（ぽん）→写真（下から）の順に出す。
    効果音（ぽん・きらっ）付き。どのリールの最後にもそのまま付けられる"""
    import subprocess
    import numpy as np
    bg = Image.open(scene["bg"]).convert("RGBA").resize((W, H))
    layers = []
    for p, at, motion, fx in scene["parts"]:
        im = Image.open(p).convert("RGBA")
        box = im.getbbox()
        layers.append((im.crop(box), box, at, motion, fx))
    frames_dir = os.path.join(asset_dir, "cta_frames")
    shutil.rmtree(frames_dir, ignore_errors=True)
    os.makedirs(frames_dir)
    n = int(seconds * fps)
    for k in range(n):
        t = k / fps
        fr = bg.copy()
        for im, (x0, y0, x1, y1), at, motion, fx in layers:
            lt = t - at
            if lt < 0:
                continue
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if motion == "pop":
                s, a, dy = _pop_scale(lt), min(1.0, lt / 0.09), 0
                if fx == "kira":  # ボタンは出たあと、2回ふわっと押したくなるように脈打つ
                    for p0 in (1.1, 2.1):
                        if p0 <= lt <= p0 + 0.5:
                            s *= 1 + 0.04 * math.sin(math.pi * (lt - p0) / 0.5)
            elif motion == "up":
                s, a, dy = 1.0, min(1.0, lt / 0.25), 20 * max(0.0, 1 - lt / 0.3)
            else:  # fade
                s, a, dy = 1.0, min(1.0, lt / 0.3), 0
            piece = im if s == 1.0 else im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))),
                                                   Image.BILINEAR)
            if a < 1.0:
                piece = piece.copy()
                piece.putalpha(piece.split()[3].point(lambda v: int(v * a)))
            fr.alpha_composite(piece, (int(cx - piece.width / 2), int(cy - piece.height / 2 + dy)))
        fr.convert("RGB").save(os.path.join(frames_dir, f"f{k:04d}.jpg"), quality=92)
    # 効果音
    sfx = vr.make_sfx(asset_dir)
    sr = 48000
    mix = np.zeros(int(seconds * sr))
    import wave
    for _, _, at, _, fx in layers:
        if fx not in sfx:
            continue
        with wave.open(sfx[fx]) as w:
            ch, data = w.getnchannels(), w.readframes(w.getnframes())
        y = np.frombuffer(data, np.int16).astype(float) / 32768
        if ch == 2:
            y = y.reshape(-1, 2).mean(axis=1)
        s0 = int(at * sr)
        y = y[: len(mix) - s0] * SE.get(fx, 0.5)
        mix[s0:s0 + len(y)] += y
    wav = os.path.join(asset_dir, "cta_sfx.wav")
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", os.path.join(frames_dir, "f%04d.jpg"),
                    "-i", wav, "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", out_path], check=True)
    shutil.rmtree(frames_dir, ignore_errors=True)
    return out_path


def main():
    args = sys.argv[1:]
    folder = None
    if "--folder" in args:
        k = args.index("--folder")
        folder = args[k + 1]
        del args[k:k + 2]
    if "--config" in args:
        k = args.index("--config")
        with open(args[k + 1], encoding="utf-8") as f:
            for name, val in json.load(f).items():
                globals()[name].update(val)
        del args[k:k + 2]
    frames_only = "--frames" in args
    csv_path, material_dir, name = [a for a in args if not a.startswith("--")][:3]
    rows = read_rows(csv_path)
    ideas = [r for r in rows if r["種類"].strip() == "アイデア"]
    out_dir = os.path.join(cg.OUTPUT_ROOT, folder or name)
    asset_dir = os.path.join(out_dir, "素材", "_generated")
    os.makedirs(asset_dir, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    print(f"作品フォルダ: {out_dir}")
    scenes = [parts_for(r, i, material_dir, asset_dir, ideas) for i, r in enumerate(rows)]
    frames = frame_sheet(scenes, os.path.join(asset_dir, "場面の一覧.jpg"))
    thumb = os.path.join(out_dir, f"{os.path.basename(out_dir)}_サムネ.jpg")
    frames[0].save(thumb, quality=93)
    print(f"サムネ: {thumb}")
    cta = [s for s, r in zip(scenes, rows) if r["種類"].strip() == "CTA"]
    if cta and cta[0]["bg"]:  # 動くCTAの動画をそのまま付けるときは、共有用はもうある
        print("共有用CTA:", *share_cta(cta[0], out_dir))
    if frames_only:
        print(f"場面の一覧: {os.path.join(asset_dir, '場面の一覧.jpg')}")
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
    content, total, n = build(rows, scenes, material_dir, base, asset_dir)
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
    print(f"完了: {n}場面 / {total / SEC:.1f}秒 → プロジェクト「{name}」")
    print(f"元の状態のバックアップ: {backup}")


if __name__ == "__main__":
    main()
