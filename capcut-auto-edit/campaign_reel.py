"""販促キャンペーン型（縦 1080x1920）
住宅会社の「抽選で〇〇万円」などのキャンペーンを、価格を前に出して伝えるリール。
バナーと同じ見た目（空の背景・オレンジのリボン・白いカード・オレンジのグラデーションの大きな数字・濃い文字）で、
場面ごとの部品がぽんと出る動きと、明るいナレーション・効果音・BGMを付ける。
最初は百年住宅様の「1,000万円キャンペーン」用に作った。色・ロゴ・CTAは設定のJSONで変えられる。

使い方:
  python campaign_reel.py 台本.csv 素材フォルダ "CapCutのプロジェクト名" --folder 作品フォルダ名 [--config 設定.json] [--rec 録音フォルダ] [--frames]
  --rec を付けると、録音したナレーション（フォルダの 01.wav, 02.wav … を場面の順に）をAIの声の代わりに使う
  --frames を付けると、CapCutには書かずに各場面の見た目（静止画）だけ作る

台本の列:
  種類      表紙 / 賞 / プラン / 流れ / 日程 / CTA
  背景      背景に使う外観の写真（素材フォルダからの場所）
  見出し    オレンジのリボンの言葉（賞のときはメダルの言葉：特賞・1等 など）
  本文      表紙＝吹き出し／賞＝金額の下の一言／プラン＝間取りの札（例：3LDK｜延床24.6坪）／
            流れ＝手順を「／」で区切る／日程＝「名前｜日付」を「／」で区切る（例：応募期間｜12/14(月)〜2/14(日)）／
            CTA＝ボタンの言葉（「／」で改行）
  金額      「上の言葉｜数字｜単位｜単位の上の小さい言葉｜下の言葉」（例：新築1棟 本体価格｜1,000｜万円｜（税込）｜で建てられる！）
  間取り    プランの場面で、外観の下に出す間取りの画像
  注記      小さい注意書き。「／」で改行
  ナレーション / 読む速さ  読み上げる文と、その文だけの速さ（空なら1）
  効果音    pop / kira / jan / drum（金額や大事な部品が出るところで鳴らす）
  秒        その場面の最低の長さ（ナレーションが長ければそちらに合わせる）
  【】の言葉はオレンジで少し大きく
"""
import csv
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capcut_gen as cg  # noqa: E402
import narration_reel as nr  # noqa: E402
import variety_reel as vr  # noqa: E402

W, H = cg.W, cg.H
SEC = cg.SEC
SS = 2  # 2倍で描いてから縮める（ふちをなめらかに）

BRAND = {
    "orange": (234, 98, 20), "orange_top": (250, 150, 52), "orange_bot": (226, 76, 10),
    "ink": (36, 32, 30), "blue": (18, 66, 168), "red": (214, 24, 32),
    "sky_top": (96, 160, 226), "sky_mid": (176, 214, 246), "sky_low": (236, 244, 252),
    "logo": "写真/ロゴ.png", "logo_fallback": "写真/ロゴ_仮.png",
    "script": "Special Campaign!", "script_font": "C:/Windows/Fonts/segoesc.ttf", "script_color": (255, 255, 255),
    "theme": "sky",  # sky＝空の背景（バナーと同じ）/ newyear＝新春（生成りの和紙・金の霞・梅・松・金のふちの写真）
    "ribbon_top": (244, 128, 40), "ribbon_bot": (216, 80, 12), "gold": (200, 156, 60),
    "num_stroke": (255, 255, 255),
}
# 賞の数字の色（金属っぽい光り方：上が明るく、真ん中に濃い帯、下でまた明るく）
METAL = {"gold": [(0.0, (255, 240, 170)), (0.45, (226, 172, 50)), (0.52, (176, 120, 20)), (0.8, (232, 190, 80)), (1.0, (255, 230, 150))],
         "silver": [(0.0, (236, 238, 242)), (0.45, (160, 162, 170)), (0.52, (112, 114, 122)), (0.8, (176, 178, 186)), (1.0, (226, 228, 232))],
         "copper": [(0.0, (252, 214, 180)), (0.45, (212, 132, 80)), (0.52, (164, 84, 40)), (0.8, (220, 146, 96)), (1.0, (248, 200, 160))]}
METAL_EDGE = {"gold": (130, 86, 10), "silver": (92, 94, 102), "copper": (118, 58, 26)}
CTA = {"lead": "キャンペーンの詳細は", "handle": "@hyakunen100", "save": "気になったら保存！"}
TIMING = {"lead": 0.25, "tail": 0.45, "trans": 400_000}
# 効果音の音源ファイル（素材フォルダからの場所）。ここにある名前は合成の音より優先する。
# map は台本や部品で使う名前（pop / jan / kira）を、どの音源で鳴らすかの置きかえ
SE = {"files": {}, "map": {}, "vol": {}}
FONT_SCRIPT = BRAND["script_font"]


# ---- 文字と部品 ---------------------------------------------------------------------

def F(size, weight=900):
    return cg._heavy(int(size * SS), weight)


def _parts(text):
    return nr._parts(text)  # 【】で区切る → [(文字, 強調か)]


def rich_width(text, size, emph=1.22, weight=900):
    return sum(F(size * (emph if hi else 1), weight).getlength(t) for t, hi in _parts(text))


def rich(d, text, cx, base, size, color=None, hi=None, emph=1.22, weight=900, anchor="center"):
    """1行の文字。【】の言葉は色を変えて少し大きく。base は文字の下のそろえる線（2倍の座標）"""
    color = color or BRAND["ink"]
    hi = hi or BRAND["orange"]
    w = rich_width(text, size, emph, weight)
    x = cx - w / 2 if anchor == "center" else cx
    for t, h in _parts(text):
        f = F(size * (emph if h else 1), weight)
        d.text((x, base), t, font=f, fill=(*(hi if h else color), 255), anchor="ls")
        x += f.getlength(t)
    return w


def _grad(mask, top, bot):
    """文字の形（L画像）を、上から下へのグラデーションで塗った RGBA を返す"""
    import numpy as np
    from PIL import Image
    bb = mask.getbbox()
    if not bb:
        return Image.new("RGBA", mask.size, (0, 0, 0, 0))
    u = np.clip((np.arange(mask.size[1]) - bb[1]) / max(1, bb[3] - bb[1]), 0, 1)[:, None]
    rgb = np.array(top)[None, :] * (1 - u) + np.array(bot)[None, :] * u
    g = Image.fromarray(np.repeat(rgb[:, None, :], mask.size[0], 1).astype("uint8"), "RGB").convert("RGBA")
    g.putalpha(mask)
    return g


def _grad_stops(mask, stops):
    """文字の形を、上から下へ何色かのグラデーションで塗る。stops=[(0〜1, 色)]"""
    import numpy as np
    from PIL import Image
    bb = mask.getbbox()
    if not bb:
        return Image.new("RGBA", mask.size, (0, 0, 0, 0))
    u = np.clip((np.arange(mask.size[1]) - bb[1]) / max(1, bb[3] - bb[1]), 0, 1)
    rgb = np.zeros((mask.size[1], 3))
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        m = (u >= a) & (u <= b)
        k = ((u[m] - a) / max(1e-6, b - a))[:, None]
        rgb[m] = np.array(ca) * (1 - k) + np.array(cb) * k
    g = Image.fromarray(np.repeat(rgb[:, None, :], mask.size[0], 1).astype("uint8"), "RGB").convert("RGBA")
    g.putalpha(mask)
    return g


def _soft_shadow(img, mask, dx=6, dy=10, blur=14, alpha=0.35, color=(20, 30, 60)):
    from PIL import Image, ImageFilter
    sh = mask.filter(ImageFilter.GaussianBlur(blur * SS)).point(lambda v: int(v * alpha))
    sh = sh.transform(mask.size, Image.AFFINE, (1, 0, -dx * SS, 0, 1, -dy * SS))
    s = Image.new("RGBA", mask.size, (*color, 0))
    s.putalpha(sh)
    img.alpha_composite(s)


def grad_text(img, pieces, base, stroke=10, metal=None):
    """大きな数字など：グラデーション＋ふち＋やわらかい影。pieces=[(x, 文字, フォント)]。
    metal＝"gold"/"silver"/"copper" で金属っぽい色（賞の数字）"""
    from PIL import Image, ImageDraw
    m = Image.new("L", img.size, 0)
    ms = Image.new("L", img.size, 0)
    dm, ds = ImageDraw.Draw(m), ImageDraw.Draw(ms)
    for x, t, f in pieces:
        dm.text((x, base), t, font=f, fill=255, anchor="ls")
        ds.text((x, base), t, font=f, fill=255, anchor="ls", stroke_width=stroke * SS, stroke_fill=255)
    _soft_shadow(img, ms, alpha=0.3)
    edge = Image.new("RGBA", img.size, (*(METAL_EDGE[metal] if metal else BRAND["num_stroke"]), 0))
    edge.putalpha(ms)
    img.alpha_composite(edge)
    if metal:
        # 金属のふちの内側に、細い明るい線（光の当たり）
        from PIL import ImageFilter
        inner = m.filter(ImageFilter.MaxFilter(2 * SS + 1))
        hl = Image.new("RGBA", img.size, (255, 255, 255, 0))
        hl.putalpha(inner.point(lambda v: int(v * 0.85)))
        img.alpha_composite(hl)
        img.alpha_composite(_grad_stops(m, METAL[metal]))
    else:
        img.alpha_composite(_grad(m, BRAND["orange_top"], BRAND["orange_bot"]))


def ribbon(img, cx, cy, text, size=60, pad=70):
    """オレンジのリボン（両はしが切り込み）に白い文字"""
    from PIL import Image, ImageDraw
    cx, cy = cx * SS, cy * SS
    tw = rich_width(text, size, emph=1.0)
    h = size * 1.75 * SS
    x0, x1 = cx - tw / 2 - pad * SS, cx + tw / 2 + pad * SS
    y0, y1 = cy - h / 2, cy + h / 2
    notch = 34 * SS
    pts = [(x0 - notch, y0), (x1 + notch, y0), (x1, cy), (x1 + notch, y1), (x0 - notch, y1), (x0, cy)]
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    _soft_shadow(img, m, dy=8, blur=10, alpha=0.3)
    img.alpha_composite(_grad(m, BRAND["ribbon_top"], BRAND["ribbon_bot"]))
    d = ImageDraw.Draw(img)
    if BRAND["theme"] in ("newyear", "christmas"):  # 新春・クリスマス：上下に細い金の線
        g = (*BRAND["gold"], 255)
        for yy in (y0 + 9 * SS, y1 - 9 * SS):
            d.line([(x0 - notch * 0.7, yy), (x1 + notch * 0.7, yy)], fill=g, width=3 * SS)
    rich(d, text, cx, cy + size * 0.36 * SS, size, color=(255, 255, 255), hi=(255, 236, 150), emph=1.0)


def card(img, box, radius=34, fill=(255, 255, 255, 255), outline=None, width=0, shadow=0.28):
    from PIL import Image, ImageDraw
    box = [v * SS for v in box]
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=radius * SS, fill=255)
    if shadow:
        _soft_shadow(img, m, alpha=shadow)
    ImageDraw.Draw(img).rounded_rectangle(box, radius=radius * SS, fill=fill,
                                          outline=outline, width=width * SS if outline else 0)


def bubble(img, cx, cy, text, size=64):
    """白い吹き出し（オレンジのふち）と、左右の「＼ ／」の線"""
    from PIL import ImageDraw
    tw = rich_width(text, size, emph=1.3)
    w, h = tw / SS + 110, size * 1.85
    x0, y0 = cx - w / 2, cy - h / 2
    card(img, (x0, y0, x0 + w, y0 + h), radius=h / 2, outline=(*BRAND["orange"], 255), width=6, shadow=0.18)
    d = ImageDraw.Draw(img)
    # しっぽ（左下）
    tx = x0 + w * 0.16
    d.polygon([((tx - 24) * SS, (y0 + h - 4) * SS), ((tx + 22) * SS, (y0 + h - 4) * SS), ((tx - 30) * SS, (y0 + h + 40) * SS)],
              fill=(255, 255, 255, 255))
    d.line([((tx - 26) * SS, (y0 + h + 2) * SS), ((tx - 30) * SS, (y0 + h + 40) * SS), ((tx + 22) * SS, (y0 + h + 1) * SS)],
           fill=(*BRAND["orange"], 255), width=6 * SS, joint="curve")
    rich(d, text, cx * SS, (cy + size * 0.42) * SS, size, emph=1.3)
    # 左右の強調の線
    import math
    for sgn in (-1, 1):
        bx = cx + sgn * (w / 2 + 22)
        for ang in (-0.6, 0.0, 0.6):  # 吹き出しから外へ向かう3本の線
            x1, y1 = bx + sgn * math.cos(ang) * 14, cy + math.sin(ang) * 30
            x2, y2 = bx + sgn * math.cos(ang) * 50, cy + math.sin(ang) * 62
            d.line([(x1 * SS, y1 * SS), (x2 * SS, y2 * SS)], fill=(*BRAND["orange"], 255), width=8 * SS)


def price(img, cy, spec, num_size=290, metal=None):
    """大きな金額：上の言葉｜数字｜単位｜単位の上の小さい言葉｜下の言葉。cy は数字の真ん中の高さ。
    返り値：下の言葉の下のはし（次の部品を置く高さ）"""
    from PIL import ImageDraw
    p = (spec.split("｜") + [""] * 5)[:5]
    label, num, unit, small, after = [x.strip() for x in p]
    d = ImageDraw.Draw(img)
    while True:
        fn, fu = F(num_size), F(num_size * 0.46)
        wn, wu = fn.getlength(num), fu.getlength(unit)
        gap = 14 * SS
        total = wn + gap + wu
        if total <= 940 * SS or num_size < 120:
            break
        num_size -= 10
    x = W * SS / 2 - total / 2
    base = (cy + num_size * 0.36) * SS
    if label:
        rich(d, label, W * SS / 2, (cy - num_size * 0.5) * SS, 58)
    grad_text(img, [(x, num, fn), (x + wn + gap, unit, fu)], base, metal=metal)
    d = ImageDraw.Draw(img)
    if small:
        d.text((x + wn + gap + wu / 2, base - fu.size * 1.02 - 6 * SS), small, font=F(38), fill=(*BRAND["ink"], 255),
               anchor="ms")
    bottom = cy + num_size * 0.42
    if after:
        size = 96
        ab = bottom + size * 1.4
        w = rich(d, after, W * SS / 2, ab * SS, size)
        uy = (ab + 26) * SS
        d.line([(W * SS / 2 - w / 2 - 10 * SS, uy + 6 * SS), (W * SS / 2 + w / 2 + 10 * SS, uy - 4 * SS)],
               fill=(*BRAND["orange"], 255), width=9 * SS)
        bottom = ab + 40
    return bottom


def medal(img, cx, cy, text, kind="gold", r=118):
    """賞のメダル：金（特賞）・銀（1等）・銅（2等）"""
    from PIL import Image, ImageDraw
    cols = {"gold": ((255, 236, 160), (214, 160, 40), (150, 100, 10)),
            "silver": ((246, 248, 252), (176, 184, 196), (100, 108, 124)),
            "copper": ((248, 206, 170), (196, 120, 70), (120, 66, 30))}[kind]
    d = ImageDraw.Draw(img)
    # リボンのしっぽ
    for sgn in (-1, 1):
        x = cx + sgn * r * 0.45
        d.polygon([((x - 34) * SS, (cy + r * 0.5) * SS), ((x + 34) * SS, (cy + r * 0.5) * SS),
                   ((x + 34) * SS, (cy + r * 1.35) * SS), (x * SS, (cy + r * 1.15) * SS), ((x - 34) * SS, (cy + r * 1.35) * SS)],
                  fill=(*BRAND["orange"], 255))
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), fill=255)
    _soft_shadow(img, m, alpha=0.3)
    img.alpha_composite(_grad(m, cols[0], cols[2]))
    d = ImageDraw.Draw(img)
    ri = r * 0.82
    m2 = Image.new("L", img.size, 0)
    ImageDraw.Draw(m2).ellipse(((cx - ri) * SS, (cy - ri) * SS, (cx + ri) * SS, (cy + ri) * SS), fill=255)
    img.alpha_composite(_grad(m2, cols[1], cols[0]))
    d = ImageDraw.Draw(img)
    size = 96 if len(text) <= 2 else 74
    d.text((cx * SS, (cy + size * 0.36) * SS), text, font=F(size), fill=(*cols[2], 255), anchor="ms",
           stroke_width=3 * SS, stroke_fill=(255, 255, 255, 255))


def wreath(img, cx, cy, text, kind="gold", r=110):
    """賞の印：月桂樹の輪の中に「1等」（明朝）と星5つ。金（特賞）・銀（1等）・銅（2等）"""
    import math
    from PIL import ImageDraw, ImageFont
    col = METAL_EDGE[kind] if kind != "gold" else (178, 128, 24)
    d = ImageDraw.Draw(img)
    for sgn in (-1, 1):  # 左右の枝：下から上へ、葉を2枚ずつ（葉の長い向きは枝に沿わせて、外と内へ少し開く）
        for k in range(9):
            phi = math.radians(245 - k * 14)  # 左の枝の角度（数学の向き）。右は左右反転
            px, py = cx + sgn * -1 * -math.cos(phi) * r * -1, cy - math.sin(phi) * r
            px = cx - sgn * -math.cos(phi) * r * -1 if False else cx + (math.cos(phi) * r if sgn < 0 else -math.cos(phi) * r)
            tx, ty = math.sin(phi), -math.cos(phi)  # 上へ進む向き（画面の座標）
            if sgn > 0:
                tx = -tx
            rot0 = math.atan2(ty, tx)
            for side in (-1, 1):
                nx, ny = -ty * side, tx * side
                lx, ly = px + nx * 11, py + ny * 11
                rot = rot0 - side * 0.45
                a_, b_ = 18 - k * 0.5, 7.5
                pts = [((lx + a_ * math.cos(th) * math.cos(rot) - b_ * math.sin(th) * math.sin(rot)) * SS,
                        (ly + a_ * math.cos(th) * math.sin(rot) + b_ * math.sin(th) * math.cos(rot)) * SS)
                       for th in [2 * math.pi * q / 16 for q in range(16)]]
                d.polygon(pts, fill=(*col, 255))
    f = ImageFont.truetype("C:/Windows/Fonts/yumindb.ttf", int(r * (0.62 if len(text) <= 2 else 0.48) * SS))
    m = __import__("PIL.Image", fromlist=["Image"]).new("L", img.size, 0)
    ImageDraw.Draw(m).text((cx * SS, (cy - r * 0.08) * SS), text, font=f, fill=255, anchor="mm")
    img.alpha_composite(_grad_stops(m, METAL[kind]))
    d = ImageDraw.Draw(img)
    fs = F(r * 0.2, 900)
    d.text((cx * SS, (cy + r * 0.5) * SS), "★★★★★", font=fs, fill=(*col, 255), anchor="mm")


def note(d, cx, top, text, size=30, color=None):
    for k, ln in enumerate([x for x in text.split("／") if x.strip()]):
        d.text((cx * SS, (top + k * size * 1.45) * SS), ln, font=F(size, 600), fill=(*(color or BRAND["ink"]), 255),
               anchor="ma")


def date_text(d, x, base, text, size, color=None):
    """「12/14(月)」の曜日を丸で囲む（日・祝は赤、土は青、ほかは濃い色）。x から左寄せ。返り値は幅"""
    import re
    color = color or BRAND["ink"]
    f, fw = F(size), F(size * 0.46)
    x0 = x
    for tok in re.split(r"(\([月火水木金土日祝]\))", text):
        if not tok:
            continue
        m = re.fullmatch(r"\(([月火水木金土日祝])\)", tok)
        if m:
            wd = m.group(1)
            c = BRAND["red"] if wd in "日祝" else BRAND["blue"] if wd == "土" else BRAND["ink"]
            r = size * 0.3 * SS
            cx, cy = x + r + 6 * SS, base - size * 0.32 * SS
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*c, 255))
            d.text((cx, cy), wd, font=fw, fill=(255, 255, 255, 255), anchor="mm")
            x += r * 2 + 14 * SS
        else:
            d.text((x, base), tok, font=f, fill=(*color, 255), anchor="ls")
            x += f.getlength(tok)
    return x - x0


def date_width(text, size):
    import re
    w = 0
    for tok in re.split(r"(\([月火水木金土日祝]\))", text):
        if re.fullmatch(r"\([月火水木金土日祝]\)", tok or "-"):
            w += size * 0.6 * SS + 20 * SS
        elif tok:
            w += F(size).getlength(tok)
    return w


# ---- 背景 -------------------------------------------------------------------------

def _plum(d, cx, cy, r, red=True):
    """梅の花（5枚の花びら）"""
    import math
    petal = (214, 44, 58, 255) if red else (255, 255, 255, 255)
    for k in range(5):
        a = math.radians(-90 + k * 72)
        px, py = cx + math.cos(a) * r * 0.55, cy + math.sin(a) * r * 0.55
        d.ellipse((px - r * 0.5, py - r * 0.5, px + r * 0.5, py + r * 0.5), fill=petal,
                  outline=None if red else (214, 44, 58, 255), width=0 if red else max(1, int(r * 0.06)))
    d.ellipse((cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2), fill=(250, 220, 110, 255))


def _pine(d, cx, cy, r):
    """松の葉の房（扇形に広がる細い線）"""
    import math
    for k in range(17):
        a = math.radians(200 + k * 8.5)
        d.line([(cx, cy), (cx + math.cos(a) * r, cy + math.sin(a) * r)], fill=(36, 96, 52, 255), width=max(2, int(r * 0.07)))
    d.ellipse((cx - r * 0.12, cy - r * 0.12, cx + r * 0.12, cy + r * 0.12), fill=(60, 50, 30, 255))


def _kasumi(img, x, y, bars):
    """金の霞（角の丸い横長の雲を重ねたもの）。bars=[(dx, dy, 長さ)]"""
    from PIL import Image, ImageDraw
    m = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(m)
    for dx, dy, ln in bars:
        h = 34 * SS
        d.rounded_rectangle(((x + dx) * SS, (y + dy) * SS, (x + dx + ln) * SS, (y + dy) * SS + h), radius=h / 2, fill=255)
    img.alpha_composite(_grad_stops(m, [(0, (244, 222, 160)), (0.5, (222, 182, 96)), (1, (238, 210, 140))]))


def newyear_bg(path, photo=None, house_top=1200):
    """新春の背景：生成りの和紙に金の霞と梅。外観の写真は金のふちの額に入れて下に置く"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    rng = np.random.default_rng(7)
    base = np.ones((H, W, 3)) * np.array([250, 244, 230])
    fib = rng.normal(0, 1, (H // 4, W // 4))
    fib = np.asarray(Image.fromarray(((fib + 4) * 30).clip(0, 255).astype("uint8")).resize((W, H)).filter(
        ImageFilter.GaussianBlur(2))).astype(float) / 255 - 0.5
    base += fib[..., None] * 10
    img = Image.fromarray(base.clip(0, 255).astype("uint8"), "RGB").convert("RGBA")
    big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    _kasumi(big, -80, -14, [(0, 0, 330), (110, 40, 260)])
    _kasumi(big, W - 330, 30, [(40, 0, 340), (0, 46, 280), (110, 92, 260)])
    _kasumi(big, -90, 1110, [(0, 0, 240), (50, 40, 170)])
    _kasumi(big, W - 160, 1100, [(0, 0, 240), (-50, 40, 200)])
    d = ImageDraw.Draw(big)
    for cx, cy, r, red in [(W - 64, 150, 44, True), (W - 150, 170, 28, False), (W - 30, 84, 24, True)]:
        _plum(d, cx * SS, cy * SS, r * SS, red)
    img.alpha_composite(big.resize((W, H), Image.LANCZOS))
    if photo:
        im = Image.open(photo).convert("RGB")
        fx0, fx1, fy0, fy1 = 40, W - 40, int(house_top), H - 30
        fw, fh = fx1 - fx0, fy1 - fy0
        s = max(fw / im.width, fh / im.height)
        im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
        ox = (im.width - fw) // 2
        im = im.crop((ox, 0, ox + fw, fh))  # 上（屋根と空）を残して、下を切る
        fr = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        dd = ImageDraw.Draw(fr)
        dd.rounded_rectangle(((fx0 - 14) * SS, (fy0 - 14) * SS, (fx1 + 14) * SS, (fy1 + 14) * SS), radius=22 * SS,
                             fill=(*BRAND["gold"], 255))
        dd.rounded_rectangle(((fx0 - 7) * SS, (fy0 - 7) * SS, (fx1 + 7) * SS, (fy1 + 7) * SS), radius=16 * SS,
                             fill=(255, 255, 255, 255))
        img.alpha_composite(fr.resize((W, H), Image.LANCZOS))
        mk = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=12, fill=255)
        img.paste(im, (fx0, fy0), mk)
        deco = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        dd = ImageDraw.Draw(deco)
        for cx, cy, r in [(fx0 + 20, fy0 + 6, 60), (fx0 + 76, fy0 - 10, 44), (fx1 - 20, fy0 + 6, 60), (fx1 - 78, fy0 - 10, 44)]:
            _pine(dd, cx * SS, cy * SS, r * SS)
        for cx, cy, r, red in [(fx0 + 40, fy0 + 40, 30, True), (fx1 - 44, fy0 + 36, 28, False), (fx1 - 100, fy0 + 30, 20, True)]:
            _plum(dd, cx * SS, cy * SS, r * SS, red)
        img.alpha_composite(deco.resize((W, H), Image.LANCZOS))
    img.convert("RGB").save(path, quality=93)
    return path


def _holly(d, cx, cy, r):
    """ひいらぎ：ギザギザのふちの葉2枚（左上と右上へ）と赤い実3つ"""
    import math
    for rot in (math.radians(-160), math.radians(-20)):
        pts = []
        for k in range(24):
            t = 2 * math.pi * k / 24
            rr = 1.0 if k % 2 == 0 else 0.8  # ふちのギザギザ
            lx, ly = (math.cos(t) * rr + 1.0) * r, math.sin(t) * r * 0.42 * rr  # 葉の根元が中心に来るよう右へずらす
            pts.append((cx + lx * math.cos(rot) - ly * math.sin(rot), cy + lx * math.sin(rot) + ly * math.cos(rot)))
        d.polygon(pts, fill=(28, 112, 58, 255))
        d.line([(cx, cy), (cx + 1.8 * r * math.cos(rot), cy + 1.8 * r * math.sin(rot))], fill=(70, 150, 90, 255),
               width=max(2, int(r * 0.06)))
    for dx, dy in ((-0.22, 0.05), (0.22, 0.05), (0.0, -0.18)):
        rr = r * 0.24
        x, y = cx + dx * r, cy + dy * r
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(206, 26, 36, 255))
        d.ellipse((x - rr * 0.5, y - rr * 0.6, x - rr * 0.05, y - rr * 0.2), fill=(255, 190, 190, 255))


def _ornament(d, cx, top, length, r, col):
    """上から吊るしたオーナメント（糸・金の口金・光る玉）"""
    d.line([(cx, top), (cx, top + length)], fill=(170, 130, 50, 255), width=max(2, int(r * 0.06)))
    cy = top + length + r
    d.rounded_rectangle((cx - r * 0.28, cy - r * 1.12, cx + r * 0.28, cy - r * 0.86), radius=r * 0.06, fill=(214, 172, 70, 255))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*col, 255))
    d.ellipse((cx - r * 0.55, cy - r * 0.6, cx - r * 0.1, cy - r * 0.2), fill=(255, 255, 255, 150))


def _flake(d, cx, cy, r, col=(255, 255, 255, 255), w=None):
    """雪の結晶（6本の枝）"""
    import math
    w = w or max(2, int(r * 0.14))
    for k in range(6):
        a = math.pi / 3 * k
        x2, y2 = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.line([(cx, cy), (x2, y2)], fill=col, width=w)
        for f in (0.55,):
            bx, by = cx + math.cos(a) * r * f, cy + math.sin(a) * r * f
            for s in (-1, 1):
                b = a + s * 0.7
                d.line([(bx, by), (bx + math.cos(b) * r * 0.3, by + math.sin(b) * r * 0.3)], fill=col, width=w)


def christmas_bg(path, photo=None, house_top=1200):
    """クリスマスの背景：雪の日のような白い背景に、金のぼんやりした光、吊るしたオーナメント、雪の結晶。
    外観の写真は赤と金のふちの額に入れ、角にひいらぎ"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    y = np.linspace(0, 1, H)[:, None, None]
    base = np.array([226, 236, 245]) * (1 - y) + np.array([251, 250, 248]) * y
    img = Image.fromarray(np.repeat(base, W, 1).clip(0, 255).astype("uint8"), "RGB").convert("RGBA")
    # 金のぼんやりした光（ボケ）
    rng = np.random.default_rng(12)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    for _ in range(26):
        x, yy, r = rng.uniform(0, W), rng.choice([rng.uniform(0, 260), rng.uniform(980, 1180)]), rng.uniform(10, 34)
        dg.ellipse((x - r, yy - r, x + r, yy + r), fill=(255, 214, 120, int(rng.uniform(60, 120))))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(6)))
    big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    for cx, ln, r, col in [(W - 60, 40, 34, (200, 30, 40)), (W - 150, 90, 26, (214, 170, 60)), (W - 230, 20, 22, (30, 110, 60))]:
        _ornament(d, cx * SS, 0, ln * SS, r * SS, col)
    for cx, cy, r in [(40, 60, 22), (110, 36, 14), (W - 40, 1120, 24), (52, 1110, 18), (W - 100, 1160, 14)]:
        _flake(d, cx * SS, cy * SS, r * SS, (168, 196, 224, 255))
    img.alpha_composite(big.resize((W, H), Image.LANCZOS))
    if photo:
        im = Image.open(photo).convert("RGB")
        fx0, fx1, fy0, fy1 = 40, W - 40, int(house_top), H - 30
        fw, fh = fx1 - fx0, fy1 - fy0
        s = max(fw / im.width, fh / im.height)
        im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
        ox = (im.width - fw) // 2
        im = im.crop((ox, 0, ox + fw, fh))
        fr = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        dd = ImageDraw.Draw(fr)
        dd.rounded_rectangle(((fx0 - 16) * SS, (fy0 - 16) * SS, (fx1 + 16) * SS, (fy1 + 16) * SS), radius=24 * SS,
                             fill=(*BRAND["ribbon_bot"], 255))
        dd.rounded_rectangle(((fx0 - 8) * SS, (fy0 - 8) * SS, (fx1 + 8) * SS, (fy1 + 8) * SS), radius=17 * SS,
                             fill=(*BRAND["gold"], 255))
        img.alpha_composite(fr.resize((W, H), Image.LANCZOS))
        mk = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=12, fill=255)
        img.paste(im, (fx0, fy0), mk)
        deco = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        dd = ImageDraw.Draw(deco)
        for cx, cy in [(fx0 + 70, fy0 + 2), (fx1 - 70, fy0 + 2)]:
            _holly(dd, cx * SS, cy * SS, 66 * SS)
        img.alpha_composite(deco.resize((W, H), Image.LANCZOS))
    img.convert("RGB").save(path, quality=93)
    return path


def snow_layer(path):
    """降る雪：同じ模様を縦に3つ並べた画像（1画面ぶん動かすと元の模様に戻る）。明るい背景でも見えるよう、うすい影付き"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    rng = np.random.default_rng(3)
    tile = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for _ in range(70):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.choice([2.5, 3.5, 5, 7])
        for oy in (-H, 0, H):  # 上下のつなぎ目で切れないように
            ds.ellipse((x - r - 1, y + oy - r - 1, x + r + 1, y + oy + r + 1), fill=(110, 140, 180, 110))
            d.ellipse((x - r, y + oy - r, x + r, y + oy + r), fill=(255, 255, 255, 235))
    sh = sh.filter(ImageFilter.GaussianBlur(2))
    sh.alpha_composite(tile)
    out = Image.new("RGBA", (W, H * 3), (0, 0, 0, 0))
    for k in range(3):
        out.paste(sh, (0, H * k))
    out.save(path)
    return path


def sky_bg(path, photo=None, house_top=1150, house_w=W, blur=0, bright=1.0):
    """空のグラデーションの背景に、外観の写真を下に置く（写真の空は背景の空へなめらかにつなぐ）"""
    if BRAND["theme"] == "newyear":
        return newyear_bg(path, photo, max(house_top, 1200))
    if BRAND["theme"] == "christmas":
        return christmas_bg(path, photo, max(house_top, 1200))
    import numpy as np
    from PIL import Image, ImageEnhance, ImageFilter
    b = BRAND
    y = np.linspace(0, 1, H)[:, None]
    stops = [(0.0, b["sky_top"]), (0.42, b["sky_mid"]), (0.75, b["sky_low"]), (1.0, b["sky_low"])]
    rgb = np.zeros((H, 3))
    for (a, ca), (c, cc) in zip(stops, stops[1:]):
        m = ((y >= a) & (y <= c))[:, 0]
        k = (y[m] - a) / (c - a)
        rgb[m] = np.array(ca) * (1 - k) + np.array(cc) * k
    bg = Image.fromarray(np.repeat(rgb[:, None, :], W, 1).astype("uint8"), "RGB")
    # 文字が乗るあたりを、ふんわり白く明るく（バナーと同じ空気感）
    yy, xx = np.mgrid[0:H, 0:W]
    dist = np.sqrt(((xx - W * 0.5) / (W * 0.62)) ** 2 + ((yy - H * 0.33) / (H * 0.26)) ** 2)
    haze = (np.clip(1 - dist, 0, 1) ** 1.5 * 0.55)[..., None]
    arr = np.asarray(bg).astype(float) * (1 - haze) + 255 * haze
    bg = Image.fromarray(arr.astype("uint8"), "RGB")
    if photo:
        im = Image.open(photo).convert("RGB")
        top = int(house_top)
        s = max(house_w / im.width, (H - top) / im.height)
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
        if im.width > W:
            x0 = (im.width - W) // 2
            im = im.crop((x0, 0, x0 + W, im.height))
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur))
        if bright != 1.0:
            im = ImageEnhance.Brightness(im).enhance(bright)
        fade = int(im.height * 0.42)  # 写真の上の空を、背景の空へ溶かす
        a = np.ones((im.height, 1), dtype=np.float32)
        a[:fade, 0] = np.linspace(0, 1, fade) ** 1.6
        mask = Image.fromarray((np.repeat(a, im.width, 1) * 255).astype("uint8"), "L")
        bg.paste(im, ((W - im.width) // 2, top), mask)
    bg.save(path, quality=93)
    return path


# ---- 場面ごとの部品 ------------------------------------------------------------------

def _trim_plan(fp):
    """間取りの画像の外わくと余白を切る（図面と面積の文字が大きく見えるように）"""
    import numpy as np
    from PIL import Image
    a = np.asarray(fp.convert("L"))
    h, w = a.shape
    inner = a[int(h * 0.13):int(h * 0.95), int(w * 0.03):int(w * 0.97)]  # 上の札と外わくを除く
    ys, xs = np.where(inner < 200)
    if not len(xs):
        return fp
    y0, y1 = ys.min() + int(h * 0.13), ys.max() + int(h * 0.13)
    x0, x1 = xs.min() + int(w * 0.03), xs.max() + int(w * 0.03)
    m = 24
    return fp.crop((max(0, x0 - m), max(0, y0 - m), min(w, x1 + m), min(h, y1 + m)))


def _new():
    from PIL import Image
    return Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))


def _save(img, path):
    from PIL import Image
    img.resize((W, H), Image.LANCZOS).save(path)
    return path


def logo_layer(material_dir, path, cx=None, cy=150, width=300, on_card=False):
    from PIL import Image
    b = BRAND
    src = os.path.join(material_dir, b["logo"])
    if not os.path.exists(src):
        src = os.path.join(material_dir, b["logo_fallback"])
    img = _new()
    lg = Image.open(src).convert("RGBA")
    lw = int(width * SS)
    lg = lg.resize((lw, int(lg.height * lw / lg.width)), Image.LANCZOS)
    x = int(((cx if cx is not None else 60 + width / 2) - width / 2) * SS)
    y = int(cy * SS - lg.height / 2)
    if on_card:
        card(img, (x / SS - 30, y / SS - 22, x / SS + width + 30, y / SS + lg.height / SS + 22), radius=24, shadow=0.15)
    img.alpha_composite(lg, (x, y))
    return _save(img, path)


def script_layer(path, cy=300):
    from PIL import ImageDraw, ImageFont
    img = _new()
    d = ImageDraw.Draw(img)
    size = 66
    f = ImageFont.truetype(FONT_SCRIPT, size * SS)
    while f.getlength(BRAND["script"]) > 760 * SS and size > 36:
        size -= 2
        f = ImageFont.truetype(FONT_SCRIPT, size * SS)
    sc = (*BRAND["script_color"], 255)
    d.text((W * SS / 2, cy * SS), BRAND["script"], font=f, fill=sc, anchor="mm", stroke_width=1 * SS, stroke_fill=sc)
    w = f.getlength(BRAND["script"])
    # 右上のキラッとした線
    bx, by = W * SS / 2 + w / 2 + 16 * SS, cy * SS - 40 * SS
    for dx, dy in ((0, -30), (26, -14), (34, 10)):
        d.line([(bx + dx * 0.4 * SS, by + dy * 0.4 * SS), (bx + dx * SS, by + dy * SS)], fill=sc, width=4 * SS)
    return _save(img, path)


def parts_for(r, i, material_dir, asset_dir):
    """場面の部品 → (背景, [(画像, 出る秒, 動き, 効果音)]) 。動き：pop / up / fade"""
    from PIL import ImageDraw
    kind = r["種類"].strip()
    P = lambda n: os.path.join(asset_dir, f"s{i:02d}_{n}.png")  # noqa: E731
    bgp = lambda: os.path.join(material_dir, r["背景"].strip()) if (r.get("背景") or "").strip() else None  # noqa: E731
    head, body, money = (r.get("見出し") or "").strip(), (r.get("本文") or "").strip(), (r.get("金額") or "").strip()
    nt = (r.get("注記") or "").strip()
    fx = (r.get("効果音") or "").strip()
    parts = []
    bg = os.path.join(asset_dir, f"s{i:02d}_bg.jpg")
    if kind == "表紙":
        sky_bg(bg, bgp(), house_top=1200)
        parts.append((logo_layer(material_dir, P("logo"), cy=165, width=290), 0.0, "fade", ""))
        parts.append((script_layer(P("script"), cy=315), 0.1, "fade", "open"))
        img = _new()
        ribbon(img, W / 2, 430, head, 58)
        parts.append((_save(img, P("ribbon")), 0.2, "up", "pop"))
        img = _new()
        bubble(img, W / 2, 580, body, 60)
        parts.append((_save(img, P("bubble")), 0.6, "pop", "pop"))
        img = _new()
        price(img, 870, money, num_size=260)
        parts.append((_save(img, P("price")), 1.1, "pop", fx or "jan"))
    elif kind == "賞":
        sky_bg(bg, bgp(), house_top=1180)
        parts.append((logo_layer(material_dir, P("logo"), cy=150, width=250), 0.0, "fade", ""))
        img = _new()
        kind_m = "gold" if "特" in head else "silver" if "1" in head else "copper"
        wreath(img, W / 2, 330, head, kind_m)
        parts.append((_save(img, P("medal")), 0.1, "pop", "kira" if kind_m == "gold" else "pop"))
        img = _new()
        bottom = price(img, 720, money, num_size=250, metal=None if kind_m == "gold" else kind_m)
        parts.append((_save(img, P("price")), 0.5, "pop", fx or "jan"))
        y = bottom + 10
        if body:
            img = _new()
            rich(ImageDraw.Draw(img), body, W * SS / 2, (y + 110) * SS, 72)
            parts.append((_save(img, P("body")), 1.0, "up", "pop"))
            y += 150
        if nt:
            img = _new()
            lines = [x for x in nt.split("／") if x.strip()]
            card(img, (110, y + 10, W - 110, y + 30 + len(lines) * 46), radius=20, fill=(255, 255, 255, 225), shadow=0.12)
            note(ImageDraw.Draw(img), W / 2, y + 22, nt, 31)
            parts.append((_save(img, P("note")), 1.3, "fade", ""))
    elif kind == "賞2":
        # 1等・2等を並べる：「1等｜500｜万円割引／2等｜200｜万円割引」
        sky_bg(bg, bgp(), house_top=1330)
        parts.append((logo_layer(material_dir, P("logo"), cy=150, width=250), 0.0, "fade", ""))
        img = _new()
        ribbon(img, W / 2, 320, head, 60)
        parts.append((_save(img, P("ribbon")), 0.1, "up", "pop"))
        rows = [x.strip() for x in body.split("／") if x.strip()]
        y = 560
        for k, rw in enumerate(rows):
            name, num, unit = (rw.split("｜") + ["", ""])[:3]
            metal = "silver" if "1" in name else "copper"
            img = _new()
            card(img, (60, y - 150, W - 60, y + 150), radius=30, fill=(255, 255, 255, 235),
                 outline=(*BRAND["gold"], 255) if BRAND["theme"] in ("newyear", "christmas") else None, width=3, shadow=0.15)
            wreath(img, 185, y - 6, name, metal, r=86)
            fn, fu = F(180), F(68)
            nx = 330
            base = (y + 70) * SS
            grad_text(img, [(nx * SS, num, fn)], base, stroke=6, metal=metal)
            d = ImageDraw.Draw(img)
            ux = nx * SS + fn.getlength(num) + 18 * SS
            d.text((ux, base), unit, font=fu, fill=(*BRAND["ink"], 255), anchor="ls")
            d.text((ux, base - fu.size * 1.15), "（税込）", font=F(34), fill=(*BRAND["ink"], 255), anchor="ls")
            parts.append((_save(img, P(f"row{k}")), 0.5 + 0.7 * k, "pop", fx or "jan"))
            y += 340
        if nt:
            img = _new()
            note(ImageDraw.Draw(img), W / 2, y - 150, nt, 28)
            parts.append((_save(img, P("note")), 0.5 + 0.7 * len(rows), "fade", ""))
    elif kind == "プラン":
        sky_bg(bg, None)
        from PIL import Image
        img = _new()
        ribbon(img, W / 2, 250, head, 56)
        parts.append((_save(img, P("ribbon")), 0.0, "up", "pop"))
        img = _new()
        ph = Image.open(bgp()).convert("RGB")
        pw = 940
        phh = int(ph.height * pw / ph.width)
        y0 = 345
        card(img, (W / 2 - pw / 2 - 10, y0 - 10, W / 2 + pw / 2 + 10, y0 + phh + 10), radius=26)
        ph = ph.resize((pw * SS, phh * SS), Image.LANCZOS)
        img.alpha_composite(ph.convert("RGBA"), (int((W / 2 - pw / 2) * SS), int(y0 * SS)))
        ImageDraw.Draw(img).text(((W / 2 + pw / 2 - 14) * SS, (y0 + phh - 14) * SS), "※画像はイメージです",
                                 font=F(24, 600), fill=(255, 255, 255, 255), anchor="rd",
                                 stroke_width=2 * SS, stroke_fill=(40, 40, 40, 160))
        parts.append((_save(img, P("photo")), 0.15, "up", ""))
        if body:
            img = _new()
            d = ImageDraw.Draw(img)
            tw = rich_width(body.replace("｜", "　"), 48)
            bx0, by = W / 2 - pw / 2 + 24, y0 + phh - 44
            card(img, (bx0, by - 40, bx0 + tw / SS + 56, by + 40), radius=40, fill=(*BRAND["orange"], 255), shadow=0.25)
            rich(d, body.replace("｜", "　"), (bx0 + 28) * SS, (by + 17) * SS, 48, color=(255, 255, 255), anchor="left")
            parts.append((_save(img, P("spec")), 0.6, "pop", "pop"))
        if (r.get("間取り") or "").strip():
            img = _new()
            fp = Image.open(os.path.join(material_dir, r["間取り"].strip())).convert("RGB")
            fp = _trim_plan(fp)
            fw = 900
            fh = int(fp.height * fw / fp.width)
            fy = y0 + phh + 40
            if fy + fh > 1520:  # インスタのボタンに重ならない高さまで
                fh = 1520 - fy
                fw = int(fp.width * fh / fp.height)
            card(img, (W / 2 - fw / 2, fy, W / 2 + fw / 2, fy + fh), radius=22)
            fp = fp.resize((fw * SS, fh * SS), Image.LANCZOS)
            img.alpha_composite(fp.convert("RGBA"), (int((W / 2 - fw / 2) * SS), int(fy * SS)))
            parts.append((_save(img, P("plan")), 0.9, "up", ""))
    elif kind == "流れ":
        sky_bg(bg, bgp(), house_top=900, blur=3, bright=1.08)
        parts.append((logo_layer(material_dir, P("logo"), cy=150, width=250), 0.0, "fade", ""))
        img = _new()
        ribbon(img, W / 2, 330, head, 60)
        parts.append((_save(img, P("ribbon")), 0.1, "up", "pop"))
        steps = [x.strip() for x in body.split("／") if x.strip()]
        rh = 190
        top = 450
        img = _new()
        card(img, (80, top, W - 80, top + rh * len(steps) + 30), radius=34, fill=(255, 255, 255, 240))
        parts.append((_save(img, P("card")), 0.3, "up", ""))
        for k, s in enumerate(steps):
            img = _new()
            d = ImageDraw.Draw(img)
            cy = top + 15 + rh * k + rh / 2
            d.text((190 * SS, (cy + 46) * SS), str(k + 1), font=F(130, 800), fill=(*BRAND["blue"], 255), anchor="ms")
            d.line([(268 * SS, (cy - 46) * SS), (268 * SS, (cy + 46) * SS)], fill=(*BRAND["orange"], 255), width=7 * SS)
            lines = s.split("｜")
            for j, ln in enumerate(lines):
                yy = cy + (j - (len(lines) - 1) / 2) * 66 + 22
                sz = 54
                while rich_width(ln, sz) > (W - 130 - 310) * SS and sz > 36:
                    sz -= 2
                rich(d, ln, 310 * SS, yy * SS, sz, anchor="left")
            if k < len(steps) - 1:
                d.line([(130 * SS, (cy + rh / 2) * SS), ((W - 130) * SS, (cy + rh / 2) * SS)], fill=(222, 222, 222, 255),
                       width=2 * SS)
            parts.append((_save(img, P(f"step{k}")), 0.6 + 0.45 * k, "pop", "pop"))
    elif kind == "日程":
        sky_bg(bg, bgp(), house_top=1150)
        parts.append((logo_layer(material_dir, P("logo"), cy=150, width=250), 0.0, "fade", ""))
        img = _new()
        ribbon(img, W / 2, 330, head, 60)
        parts.append((_save(img, P("ribbon")), 0.1, "up", "pop"))
        rows = [x.strip() for x in body.split("／") if x.strip()]
        y = 450
        for k, rw in enumerate(rows):
            name, _, date = rw.partition("｜")
            img = _new()
            d = ImageDraw.Draw(img)
            size = 92
            while date_width(date, size) > 860 * SS and size > 50:
                size -= 4
            ch = 250
            card(img, (80, y, W - 80, y + ch), radius=30)
            fl = F(42, 800)
            lw = fl.getlength(name) / SS + 60
            d.rectangle(((W / 2 - lw / 2) * SS, (y + 28) * SS, (W / 2 + lw / 2) * SS, (y + 96) * SS), fill=(*BRAND["blue"], 255))
            d.text((W * SS / 2, (y + 62) * SS), name, font=fl, fill=(255, 255, 255, 255), anchor="mm")
            dw = date_width(date, size)
            date_text(d, W * SS / 2 - dw / 2, (y + 208) * SS, date, size)
            parts.append((_save(img, P(f"row{k}")), 0.4 + 0.5 * k, "pop", fx or "pop"))
            y += ch + 36
        if nt:
            img = _new()
            note(ImageDraw.Draw(img), W / 2, y + 6, nt, 32, color=BRAND["ink"])
            parts.append((_save(img, P("note")), 0.4 + 0.5 * len(rows), "fade", ""))
    elif kind == "CTA":
        sky_bg(bg, bgp(), house_top=1150)
        img = _new()
        lines = [x for x in body.split("／") if x.strip()]
        bh = 80 + 68 * len(lines)
        y0 = 720
        card(img, (90, 230, W - 90, y0 + bh + 110), radius=40, fill=(255, 255, 255, 245))
        parts.append((_save(img, P("card")), 0.0, "up", ""))
        parts.append((logo_layer(material_dir, P("logo"), cx=W / 2, cy=370, width=520), 0.15, "pop", ""))
        if CTA.get("badge"):
            # 実績：オレンジのふちの札と、小さい注釈
            img = _new()
            d = ImageDraw.Draw(img)
            fb = F(36, 800)
            bw = fb.getlength(CTA["badge"]) / SS + 60
            card(img, (W / 2 - bw / 2, 500, W / 2 + bw / 2, 566), radius=33, outline=(*BRAND["orange"], 255), width=4,
                 shadow=0)
            d.text((W * SS / 2, 533 * SS), CTA["badge"], font=fb, fill=(*BRAND["orange"], 255), anchor="mm")
            d.text((W * SS / 2, 590 * SS), CTA.get("badge_note", ""), font=F(22, 500), fill=(110, 110, 110, 255),
                   anchor="mm")
            parts.append((_save(img, P("badge")), 0.35, "fade", ""))
        img = _new()
        d = ImageDraw.Draw(img)
        rich(d, CTA["lead"], W * SS / 2, (y0 - 36) * SS, 42, color=BRAND["orange"])
        parts.append((_save(img, P("lead")), 0.5, "fade", ""))
        img = _new()
        d = ImageDraw.Draw(img)
        y0 = y0 - 0  # ボタンの上のはし
        card(img, (130, y0, W - 130, y0 + bh), radius=bh / 2, fill=(*BRAND["orange"], 255), shadow=0.3)
        for k, ln in enumerate(lines):
            sz = 50
            while rich_width(ln, sz) > (W - 330) * SS and sz > 34:
                sz -= 2
            rich(d, ln, W * SS / 2, (y0 + 40 + 50 + k * 68) * SS, sz, color=(255, 255, 255), hi=(255, 236, 150))
        parts.append((_save(img, P("button")), 0.7, "pop", "cta"))
        img = _new()
        d = ImageDraw.Draw(img)
        d.text((W * SS / 2, (y0 + bh + 58) * SS), "▲  " + CTA["handle"], font=F(40, 700), fill=(*BRAND["ink"], 255),
               anchor="mm")
        parts.append((_save(img, P("handle")), 0.95, "fade", ""))
        img = _new()
        d = ImageDraw.Draw(img)
        sw = rich_width(CTA["save"], 52)
        sx = W * SS / 2 - sw / 2 - 40 * SS
        sy = 1110
        rich(d, CTA["save"], sx, sy * SS, 52, anchor="left")
        d.line([(sx - 10 * SS, (sy + 24) * SS), (sx + sw + 10 * SS, (sy + 18) * SS)], fill=(*BRAND["orange"], 255), width=6 * SS)
        bx = sx + sw + 30 * SS
        d.polygon([(bx, (sy - 58) * SS), (bx + 60 * SS, (sy - 58) * SS), (bx + 60 * SS, (sy + 24) * SS),
                   (bx + 30 * SS, sy * SS), (bx, (sy + 24) * SS)], fill=(*BRAND["orange"], 255))
        parts.append((_save(img, P("save")), 1.2, "pop", "pop"))
    else:
        raise SystemExit(f"知らない種類です: {kind}")
    return bg, parts


# ---- 組み立て -------------------------------------------------------------------------

def up_keys(dur, y):
    return [("KFTypePositionY", [(0, y - 0.03), (300_000, y + 0.003), (420_000, y)]),
            ("KFTypeAlpha", [(0, 0.0), (220_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


def fade_keys(dur, y):
    return [("KFTypeAlpha", [(0, 0.0), (300_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


KEYS = {"pop": vr.pop_keys, "up": up_keys, "fade": fade_keys}


def read_rows(path):
    with open(path, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if (r.get("種類") or "").strip()]


def plan(rows, voices):
    t, out = 0.0, []
    for r, v in zip(rows, voices):
        vd = nr.duration(v) if v else 0.0
        dur = max(float((r.get("秒") or "0").strip() or 0), TIMING["lead"] + vd + TIMING["tail"])
        out.append({"row": r, "voice": v, "vd": vd, "start": t, "dur": dur})
        t += dur
    return out, t


def frame_sheet(scenes, out_path):
    """各場面の完成形（部品を全部重ねた静止画）を並べた確認用の画像"""
    from PIL import Image
    thumbs = []
    for bg, parts in scenes:
        im = Image.open(bg).convert("RGBA")
        for p, *_ in parts:
            im.alpha_composite(Image.open(p).convert("RGBA"))
        thumbs.append(im.convert("RGB"))
    tw, th = 360, 640
    cols = min(4, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols + 10 * (cols - 1), th * rows + 10 * (rows - 1)), (40, 40, 40))
    for k, im in enumerate(thumbs):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((k % cols) * (tw + 10), (k // cols) * (th + 10)))
    sheet.save(out_path, quality=90)
    return thumbs


def build(rows, material_dir, base, asset_dir, voices, scenes):
    draft = cg.Draft(base)
    sfx = vr.make_sfx(asset_dir)
    sfx_vol = dict(vr.SFX)
    for name, rel in SE["files"].items():
        # 音源の効果音：頭の無音を切り、大きさ（ピーク）をそろえた wav にする
        import subprocess
        src = os.path.join(material_dir, rel)
        out = os.path.join(asset_dir, f"se_{name}.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
                        "silenceremove=start_periods=1:start_threshold=-50dB,loudnorm=I=-16:TP=-1.5",
                        "-ar", "48000", "-ac", "2", out], check=True)
        offs = SE.get("extend", {}).get(name)
        if offs:
            # 短い音を少しずつずらして重ね、長く鳴らす（例：冒頭の鈴）。最後はフェードアウト
            longer = os.path.join(asset_dir, f"se_{name}_long.wav")
            n = len(offs)
            inputs, chain = [], []
            for k, o in enumerate(offs):
                inputs += ["-i", out]
                chain.append(f"[{k}:a]adelay={int(o * 1000)}|{int(o * 1000)}[a{k}]")
            mix = "".join(f"[a{k}]" for k in range(n)) + f"amix=inputs={n}:normalize=0,volume={1 / max(1, n ** 0.5):.3f}"
            tot = offs[-1] + nr.duration(out)
            mix += f",afade=t=out:st={tot - 1.2:.2f}:d=1.2[o]"
            subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chain) + ";" + mix,
                            "-map", "[o]", "-ar", "48000", "-ac", "2", longer], check=True)
            out = longer
        sfx[name] = out
        sfx_vol[name] = SE["vol"].get(name, 0.5)
    cuts, total = plan(rows, voices)
    for i, (c, (bg, parts)) in enumerate(zip(cuts, scenes)):
        start, dur = int(c["start"] * SEC), int(c["dur"] * SEC)
        last = i == len(cuts) - 1
        draft.add_photo(bg, start, dur, "soft", not last, TIMING["trans"])
        if c["voice"]:
            nr.add_audio(draft, c["voice"], start + int(TIMING["lead"] * SEC), int(c["vd"] * SEC), 1)
        if BRAND.get("snow"):
            # 雪：場面をまたいでも同じ速さで降り続けるよう、全体の時刻から位置を決める（1画面＝2.0）
            sp = snow_layer(os.path.join(asset_dir, "snow.png")) if i == 0 or not os.path.exists(
                os.path.join(asset_dir, "snow.png")) else os.path.join(asset_dir, "snow.png")
            v = 0.07  # 1秒あたりの動き
            y0 = 1.0 - (v * c["start"]) % 2.0
            draft.add_overlay(sp, start, dur, W, y0, layer=70,
                              keys=[("KFTypePositionY", [(0, y0), (dur, y0 - v * c["dur"])])])
        for k, (p, at, motion, fx) in enumerate(parts):
            s2 = start + int(at * SEC)
            nr.add_cropped(draft, p, s2, start + dur - 60_000 - s2, 40 + k, KEYS[motion])
            fx = SE["map"].get(fx, fx)
            if fx in sfx:
                cap = 7.0 if fx in SE.get("extend", {}) else 3.0
                ln = int(min(cap, nr.duration(sfx[fx])) * SEC) if fx in SE["files"] else 900_000
                ln = min(ln, int(total * SEC) - s2)
                nr.add_audio(draft, sfx[fx], s2, ln, 2 if k % 2 == 0 else 3, sfx_vol.get(fx, 0.5), "sfx")
    if vr.BGM["on"]:
        name = "file" if vr.BGM.get("file") else vr.BGM.get("style", "pop")
        # 話しているあいだは BGM を下げる（声を聞かせる）
        duck = [(c["start"] + TIMING["lead"], c["start"] + TIMING["lead"] + c["vd"]) for c in cuts if c["voice"]]
        bgm = vr.make_bgm(os.path.join(asset_dir, f"bgm_{name}.wav"), total, duck=duck, material_dir=material_dir)
        nr.add_audio(draft, bgm, 0, int(total * SEC), 4, vr.BGM["volume"], "bgm")
    draft.d["duration"] = int(total * SEC)
    return draft.d, int(total * SEC), len(cuts)


def level_voice(path, asset_dir):
    """ナレーションの大きさを場面ごとにそろえる（声の種類によって文ごとの差が大きいため）"""
    import subprocess
    out = os.path.join(asset_dir, "voice_" + os.path.basename(path))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-af", "loudnorm=I=-15:TP=-1.5:LRA=11,alimiter=limit=0.7:level=disabled",
                    "-ar", "48000", "-ac", "1", out], check=True)
    return out


def main():
    args = sys.argv[1:]
    folder = None
    if "--folder" in args:
        k = args.index("--folder")
        folder = args[k + 1]
        del args[k:k + 2]
    if "--config" in args:
        # 作品ごとの設定。BRAND・CTA・TIMING はこのファイル、VOICE・DICT・BGM・SFX は variety_reel の値を上書き
        k = args.index("--config")
        with open(args[k + 1], encoding="utf-8") as f:
            conf = json.load(f)
        del args[k:k + 2]
        for name, val in conf.items():
            (globals() if name in globals() else vars(vr))[name].update(val)
    rec_dir = None
    if "--rec" in args:
        # 録音したナレーション：フォルダの 01.wav, 02.wav … を場面の順に使う（ない場面はAIの声）
        k = args.index("--rec")
        rec_dir = args[k + 1]
        del args[k:k + 2]
    frames_only = "--frames" in args
    csv_path, material_dir, name = [a for a in args if not a.startswith("--")][:3]
    rows = read_rows(csv_path)
    out_dir = os.path.join(cg.OUTPUT_ROOT, folder or name)
    asset_dir = os.path.join(out_dir, "素材", "_generated")
    os.makedirs(asset_dir, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    print(f"作品フォルダ: {out_dir}")
    scenes = [parts_for(r, i, material_dir, asset_dir) for i, r in enumerate(rows)]
    thumbs = frame_sheet(scenes, os.path.join(asset_dir, "場面の一覧.jpg"))
    thumb = os.path.join(out_dir, f"{os.path.basename(out_dir)}_サムネ.jpg")
    thumbs[0].save(thumb, quality=93)  # サムネ＝表紙の完成形
    print(f"サムネ: {thumb}")
    if frames_only:
        print(f"場面の一覧: {os.path.join(asset_dir, '場面の一覧.jpg')}")
        return
    has_rec = [bool(rec_dir) and os.path.exists(os.path.join(rec_dir, f"{i + 1:02d}.wav")) for i in range(len(rows))]
    if all(has_rec):
        voices = [None] * len(rows)  # 全部録音なら、声のエンジンは使わない
    else:
        voices = vr.make_voices([{"ナレーション": "" if has_rec[i] else r.get("ナレーション", ""),
                                  "読む速さ": r.get("読む速さ", "")} for i, r in enumerate(rows)], material_dir)
    if rec_dir:
        for i in range(len(voices)):
            rec = os.path.join(rec_dir, f"{i + 1:02d}.wav")
            if os.path.exists(rec):
                voices[i] = rec
        print("録音の声:", sum(os.path.exists(os.path.join(rec_dir, f"{i + 1:02d}.wav")) for i in range(len(rows))), "場面")
    voices = [level_voice(v, asset_dir) if v else None for v in voices]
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
    content, total, n = build(rows, material_dir, base, asset_dir, voices, scenes)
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
