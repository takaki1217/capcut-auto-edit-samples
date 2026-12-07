"""採用SNSのPOP型（縦 1080x1920）
シンミドウの採用アカウント（@sinmido_recruit）向け。明るい女性のナレーションに合わせて動画素材をつなぎ、
白いゴシックのテロップ（文字のすぐ後ろだけに狭い影）・ぽんと出る動き・効果音・明るいBGMで、
少しバラエティ寄りに見せる。最後はプロフィールのリンクから採用情報へ誘導するCTA。

使い方:
  python variety_reel.py 台本.csv 素材フォルダ "CapCutのプロジェクト名" --folder 作品フォルダ名 [--thumb サムネ用の写真]

台本の列:
  動画      素材フォルダ内の動画か写真（写真/IMG_0191.HEIC など。横長の写真はぼかした背景の真ん中に置く）。
            「CTA」と書くと、最後の誘導画面を作って入れる
  開始/終了 使ってよい範囲（元の動画の秒）。ブレや不自然なところは含めない
  速度      1が等倍。0.75でゆっくり、3で早送り（早送りは控えめに）
  拡大      1が画面いっぱい。1.8なら1.8倍に寄る（人を切り取りたいとき）
  中心X/Y   寄るときに画面の真ん中に来る位置（元の映像の左上0〜右下1）
  元音量    元の動画の音（拍手など）を入れる大きさ。0で消す
  タグ      テロップの上の小さな一言（例：＼埼玉大学で初！／）
  テキスト  テロップ。「／」で改行（2行まで）。【】の言葉は黄色で少し大きく
  位置      テロップの中心の高さ（画面の上0〜下1）。下20%はインスタのボタンと重なるので避ける
  大きさ    テロップ全体の大きさの倍率（空なら1）。見せ場の言葉をさらに大きくしたいとき
  ナレーション 読み上げる文。空なら声なし
  読む速さ  その文だけの読む速さ（空なら1。0.9でゆっくり、1.1で速め）。
            ナレーションを「｜」で区切ると、区切りごとに速さを変えられる（例：シンミドウ、｜ホール！ ／ 1｜0.75）
  効果音    pop（ぽん）/ kira（きらっ）/ drum（発表前のドラムロール）/ jan（ジャン！）。テロップが出るところで鳴らす
            （whoosh＝シュッは雑音に聞こえるので使わない）
  色        【】の言葉の色。基本は白（大きさだけで強調）。気持ちが動くところだけ 黄 / ゴールド（豪華に・特別なところだけ）/
            赤（メリット）/ 暖かい赤（温かさ）/ 水色 / オレンジ
  演出      寄り（文字が出るところで画面がぐっと寄る）/ フラッシュ（真ん中からやわらかい光が広がって消える）/
            きらっ（文字のまわりに星）/ 帯（テロップの後ろをふんわり暗くして読ませる）/
            声（その場の話し声を聞かせる。音をきれいにして大きさをそろえ、BGMを下げる。ナレーションは空にする）/
            順位1〜順位5（上に順位の札を出して「ジャン！」。1位は金の数字と王冠）/
            ゆっくり寄る（カット全体でゆっくり寄っていく）/ 拍手4.5（カットの頭から4.5秒のところで拍手と
            ファンファーレを鳴らし、紙吹雪・「＼パチパチ／」・やわらかい光を出して、画面が少しぐっと寄る。
            弾む（テロップの主張の行が大きく飛び込んで、どん！と止まる。入りだけ動く）。
            ゆっくり寄る動きも付く）。「+」でつなげて複数
  文字の秒  テロップを出す時刻（カットの頭からの秒）。話し声のカットで、言葉に合わせて出すときに使う
  質問      上に出す質問の札（白い角丸に黄色の枠）。「Q1｜どんなお客さんが多い？」の形。カットの頭でぽんと出る
  注釈      テロップの下に小さく出す説明（例：※ソリューション営業とは／お客様の課題に合った解決策を提案する営業）。「／」で改行
  声から    演出「声」で、その場の声を流し始める秒（カットの頭から）。質問の声は消して答えだけ聞かせるときに使う
  動画を「溜め」にした行は、次のカットの最初のコマを暗くぼかした画になる（発表前のドラムロール用）
"""
import csv
import os
import shutil
import sys
import time
import json

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capcut_gen as cg  # noqa: E402
import narration_reel as nr  # noqa: E402

W, H = cg.W, cg.H
SEC = cg.SEC

# ナレーション：AivisSpeech「かりん」のふつう（ACML 1.0＝商用可・クレジット不要）。「うれしい」や強い抑揚はトーンが不自然に上下するので使わない
VOICE = {"aivis_speaker": 2110072451, "aivis_speed": 1.05, "aivis_intonation": 0.95, "aivis_pitch": 0.0}  # かりん（ふつう）：作りすぎない自然な声。抑揚は控えめで標準語のトーン
DICT = {"シンミドウホール": ("シンミドウホール", 6), "シンミドウ": ("シンミドウ", 0), "無事": ("ブジ", 1), "会場": ("カイジョウ", 0),
        "笹田": ("ササダ", 1), "染谷": ("ソメヤ", 0)}
# 助詞が付いても下げずに平らに読ませたい言葉（読み）。「会場では」が「カイジョウ↓デワ」と下がるのを防ぐ
FLAT_WORDS = {"カイジョウ"}
NARR = {"lead": 0.15, "tail": 0.3, "min_cut": 1.6, "cta_tail": 1.2}
TRANS = 500_000  # カットのつなぎ（ミックス）の長さ。なめらかに見えるよう0.5秒

# テロップ：基本は白い太めのゴシック。影は文字のすぐ後ろだけ（狭く）。
# 強弱：【】のある行は大きく、前置きの行は小さく。【】の言葉はさらに大きく、鮮やかな色＋濃い紺の細いふちでくっきり
CAP = {"size_small": 58, "size_main": 82, "size_one": 88, "size_plain": 72, "weight": 900, "emph": 1.3,
       "line_gap": 0.22,  # 行と行のすき間（大きい方の文字の高さに対する割合）
       "colors": {"黄": (255, 204, 0), "水色": (0, 205, 255), "オレンジ": (255, 140, 0),  # 基本は濃いめの黄色
                  "赤": (236, 28, 36), "暖かい赤": (250, 82, 52)},  # 赤＝メリットを分かりやすく、暖かい赤＝人の温かさなど
       "stroke": 6, "stroke_color": (18, 22, 52),
       "tag_size": 44, "tracking": 0.02, "max_w": 980,
       "halo": 0.25, "halo_grow": 3, "halo_blur": 8,              # 文字の裏の、少しぼやけた薄い影（イトコー様と同じ）
       "drop": {"dx": 3, "dy": 4, "blur": 6, "alpha": 0.6}}       # 右下に落ちる、やわらかい影
SFX = {"pop": 0.5, "kira": 0.35, "whoosh": 0.4, "drum": 0.55, "jan": 0.5, "applause": 0.55, "fanfare": 0.45}  # drum＝発表前のドラムロール、jan＝順位が出る「ジャン！」
BGM = {"on": True, "volume": 0.16, "bpm": 112, "duck": 0.3,  # duck＝話し声のところのBGMの大きさ（倍）
       "file": "", "file_at": 0.0,  # 曲のファイルを使うとき（素材フォルダからの場所）と、使い始める秒
       "style": "pop"}  # pop＝明るいポップ / variety＝バラエティ番組風 / uke＝ほのぼのウクレレ風 / electro＝さわやかエレクトロ / wa＝新春の和風（琴・太鼓）
CTA = {"slogan": "埼玉を動かす、ヒトを創る。", "handle": "@sinmido_recruit",
       "badge": "県内No.1の採用支援会社", "note": "※JMR ORGANIZATION調べ（2026年）",
       "button": "プロフィールのリンクから／採用情報をチェック！", "bg": "〇　シンミドウHALLの全体動画.MOV", "bg_at": 4.5,
       # No.1のエンブレム画像（あれば実績の札の代わりに2つ並べる）と、その下の言葉
       "emblem": "写真/emblem_no1.png", "emblem_labels": ["県内シェア No.1", "県内内定者数 No.1"]}
PHOTO_SIDE_CROP = 0.1  # 横長の写真を動画に入れるとき、左右それぞれ切る割合
# サムネに写真を使うとき（--thumb 写真 で指定）。crop＝写真の使う範囲（左上・右下の割合）、y＝テロップの中心の高さ
THUMB_PHOTO = {"path": "", "crop": (0.135, 0.0, 0.865, 1.0), "bg": (16, 18, 28), "fade": 220, "y": 0.29,
               "small": 80, "main": 116, "tag": 52,
               # 写真の人の名前（画面の横位置0〜1, 高さ0〜1, 名前）。空なら入れない
               "names": [(0.27, 0.835, "笹田社長"), (0.75, 0.835, "染谷部長")]}
# サムネ：部長がプレートを貼る場面（プレートの文字がはっきり読めるコマ）。テロップは紺の背中の上、真ん中に大きく
THUMB = {"src": "写真/IMG_0165.MOV", "at": 1.2, "y": 0.56, "small": 80, "main": 116, "tag": 52,
         # 背景を少し寄せる：zoom＝倍率、left/top＝切り出す範囲の左上（元の画面の割合）。プレートが上で見やすい位置に
         "zoom": 1.3, "left": 0.08, "top": 0.162}  # 看板の文字にかぶらない、下のすっきりした場所


# ---- 文字の画像 ---------------------------------------------------------------------

def _font(size, weight=900):
    return cg._heavy(int(size), weight)


def _shadow(mask):
    """白文字＋文字のすぐ後ろだけの狭い影（四角や縁取りは使わない）"""
    from PIL import Image, ImageFilter
    c = CAP
    halo = mask.filter(ImageFilter.MaxFilter(c["halo_grow"] * 2 + 1)).filter(ImageFilter.GaussianBlur(c["halo_blur"]))
    halo = halo.point(lambda v: int(v * c["halo"]))
    img = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", mask.size, (10, 10, 20, 0))
    sh.putalpha(halo)
    img = Image.alpha_composite(img, sh)
    d = c["drop"]
    drop = mask.filter(ImageFilter.GaussianBlur(d["blur"])).point(lambda v: int(v * d["alpha"]))
    drop = drop.transform(mask.size, Image.AFFINE, (1, 0, -d["dx"], 0, 1, -d["dy"]))
    sh2 = Image.new("RGBA", mask.size, (10, 10, 20, 0))
    sh2.putalpha(drop)
    return Image.alpha_composite(img, sh2)


def line_image(line, size, cy, accent=True, color="黄"):
    """1行分（画面サイズの透明画像）。白い文字＋狭い影。【】の言葉は大きく、鮮やかな色＋濃い紺の細いふち。
    幅が広すぎるときは縮める"""
    from PIL import Image, ImageDraw
    c = CAP
    col = c["colors"].get(color, c["colors"]["黄"])
    while True:
        f = _font(size, c["weight"])
        fb = _font(size * c["emph"], c["weight"])
        seq = [(t, fb if (hi and accent) else f, hi and accent) for t, hi in nr._parts(line)]
        w = sum(cg._spaced_width(ff, t, c["tracking"]) for t, ff, _ in seq)
        if w <= c["max_w"] or size < 40:
            break
        size -= 4
    x = (W - w) / 2
    base = cy + max(ff.size for _, ff, _ in seq) * 0.36
    mask = Image.new("L", (W, H), 0)      # 白い文字
    hi_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # 色の文字（ふち付き）
    d, dh = ImageDraw.Draw(mask), ImageDraw.Draw(hi_img)
    gold = color == "ゴールド"
    gmask = Image.new("L", (W, H), 0)  # ゴールドの文字の形（あとで金のグラデーションで塗る）
    dg = ImageDraw.Draw(gmask)
    for t, ff, hi in seq:
        for ch in t:
            if hi and color == "白":  # 色を付けない主張：白いまま大きさだけで強調
                d.text((x, base), ch, font=ff, fill=255, anchor="ls")
            elif hi:
                stroke = (90, 52, 8) if gold else c["stroke_color"]
                dh.text((x, base), ch, font=ff, fill=(*(stroke if gold else col), 255), anchor="ls",
                        stroke_width=c["stroke"], stroke_fill=(*stroke, 255))
                if gold:
                    dg.text((x, base), ch, font=ff, fill=255, anchor="ls")
            else:
                d.text((x, base), ch, font=ff, fill=255, anchor="ls")
            x += ff.getlength(ch) + ff.size * c["tracking"]
    if gold and gmask.getbbox():
        # 豪華に見せる金：上は明るく、真ん中で一度光り、下は濃い金
        import numpy as np
        y0, y1 = gmask.getbbox()[1], gmask.getbbox()[3]
        u = np.clip((np.arange(H) - y0) / max(1, y1 - y0), 0, 1)
        stops = [(0.0, (255, 246, 200)), (0.45, (250, 206, 70)), (0.55, (255, 236, 150)), (1.0, (196, 132, 18))]
        rgb = np.zeros((H, 3))
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            m = (u >= a) & (u <= b)
            k = ((u[m] - a) / (b - a))[:, None]
            rgb[m] = np.array(ca) * (1 - k) + np.array(cb) * k
        grad = Image.fromarray(np.repeat(rgb[:, None, :], W, 1).astype("uint8"), "RGB").convert("RGBA")
        grad.putalpha(gmask)
        hi_img = Image.alpha_composite(hi_img, grad)
    shadow_src = Image.new("L", (W, H), 0)
    shadow_src.paste(mask)
    shadow_src.paste(255, mask=hi_img.getchannel("A"))
    img = _shadow(shadow_src)
    white = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    white.putalpha(mask)
    img = Image.alpha_composite(img, white)
    return Image.alpha_composite(img, hi_img)


def caption_layers(text, tag, prefix, y, color="黄", scale=1.0):
    """テロップを行ごとの画像にする → [(パス, 名前)]。
    強弱：【】のある行（主張）は大きく、前置きの行は小さく。scale で全体の大きさを変える"""
    c = CAP
    lines = [ln for ln in text.replace("／", "\n").split("\n") if ln.strip()][:2]
    cy = H * y
    out = []
    if len(lines) == 1:
        sizes = [c["size_one"] if "【" in lines[0] else c["size_plain"]]
    else:
        sizes = [c["size_main"] if "【" in ln else c["size_small"] for ln in lines]
        if sizes == [c["size_small"]] * 2:
            sizes = [c["size_plain"]] * 2
    sizes = [sz * scale for sz in sizes]
    # 行の高さ：【】の行は強調の分だけ背が高い
    hts = [s * (c["emph"] if "【" in ln else 1.0) for s, ln in zip(sizes, lines)]
    if len(lines) == 1:
        ys = [cy]
    else:
        gap = max(hts) * c["line_gap"]
        total = hts[0] + gap + hts[1]
        ys = [cy - total / 2 + hts[0] / 2, cy + total / 2 - hts[1] / 2]
    if tag:
        p = f"{prefix}_tag.png"
        line_image(tag, c["tag_size"] * scale, ys[0] - hts[0] * 0.5 - 50 * scale, accent=False).save(p)
        out.append((p, "tag"))
    for k, (ln, yy, sz) in enumerate(zip(lines, ys, sizes)):
        p = f"{prefix}_{k}.png"
        line_image(ln, sz, yy, color=color).save(p)
        out.append((p, f"line{k}"))
    return out


def question_card(q, path, cy=0.1):
    """質問の札（画面サイズの透明画像）。白い角丸に黄色の太い枠、左に黄色の丸の「Q1」、質問は濃い紺の太字（2行まで）。
    「Q1｜どんなお客さんが多い？」の形で渡す。2倍で描いてから縮めて、ふちをなめらかに"""
    from PIL import Image, ImageDraw, ImageFilter
    S2 = 2
    num, text = (q.split("｜", 1) + [""])[:2] if "｜" in q else ("", q)
    navy, yellow = (18, 22, 52), (255, 204, 0)
    box_w, pad = 1010 * S2, 26 * S2  # 横に広く、頭にかからないよう上の方に置く
    r_badge = 46 * S2
    tx0 = pad + (r_badge * 2 + 24 * S2 if num else 0)
    max_tw = box_w - tx0 - pad
    # 1行に収まる大きさにする（改行は読みにくいので、なるべく1行。「／」で改行を指定したときだけ2行）
    words = text.split("／") if "／" in text else [text]
    size = 50
    while size > 38 and max(_font(size * S2, 900).getlength(wd) for wd in words) > max_tw:
        size -= 1
    f = _font(size * S2, 900)
    lines = []
    for wd in words:  # それでも入らないときだけ、折り返す
        cur = ""
        for ch in wd:
            if f.getlength(cur + ch) > max_tw and cur and ch not in "？！、。…）」":
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    lh = size * S2 * 1.32
    box_h = max(r_badge * 2 + pad, len(lines) * lh + pad * 1.4)
    img = Image.new("RGBA", (W * S2, H * S2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, y0 = (W * S2 - box_w) / 2, cy * H * S2 - box_h / 2
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 6 * S2, y0 + 12 * S2, x0 + box_w + 6 * S2, y0 + box_h + 12 * S2),
                                         radius=36 * S2, fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(10 * S2))
    shadow = Image.new("RGBA", img.size, (10, 10, 20, 0))
    shadow.putalpha(sh)
    img = Image.alpha_composite(img, shadow)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=30 * S2, fill=(255, 255, 255, 255),
                        outline=(*yellow, 255), width=9 * S2)
    # 「Q1」の丸と質問をひとまとまりにして、札の真ん中に寄せる
    gap = 22 * S2
    tw = max(f.getlength(ln) for ln in lines)
    gx = x0 + (box_w - ((r_badge * 2 + gap if num else 0) + tw)) / 2
    if num:
        cx, cyy = gx + r_badge, y0 + box_h / 2
        d.ellipse((cx - r_badge, cyy - r_badge, cx + r_badge, cyy + r_badge), fill=(*yellow, 255))
        nf = _font((40 if len(num) <= 2 else 32) * S2, 900)
        d.text((cx, cyy + 2 * S2), num, font=nf, fill=(*navy, 255), anchor="mm")
        gx += r_badge * 2 + gap
    ty = y0 + box_h / 2 - (len(lines) - 1) * lh / 2
    for k, ln in enumerate(lines):
        d.text((gx, ty + k * lh), ln, font=f, fill=(*navy, 255), anchor="lm")
    img.resize((W, H), Image.LANCZOS).save(path)
    return path


def rank_badge(n, path, cy=0.092):
    """順位の札（画面サイズの透明画像）。紺の角丸に白いふち、「第」「位」は白、数字は大きく黄色（1位は金＋王冠）。
    2倍で描いてから縮めて、ふちをなめらかに"""
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np
    k = 2
    big = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    fs, fn = _font(60 * k), _font(134 * k)
    num = str(n)
    wa, wn, wb = fs.getlength("第"), fn.getlength(num), fs.getlength("位")
    gap = 10 * k
    w = wa + wn + wb + gap * 2 + 80 * k
    h = 156 * k
    cx, cyy = W * k / 2, H * cy * k
    x0, y0 = cx - w / 2, cyy - h / 2
    # やわらかい影
    sh = Image.new("L", big.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 6 * k, y0 + 10 * k, x0 + w + 6 * k, y0 + h + 10 * k), radius=h / 2, fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(12 * k))
    shade = Image.new("RGBA", big.size, (8, 10, 24, 0))
    shade.putalpha(sh)
    big = Image.alpha_composite(big, shade)
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=h / 2, fill=(24, 32, 86, 255),
                        outline=(255, 255, 255, 255), width=7 * k)
    base = cyy + 48 * k
    x = cx - (wa + wn + wb + gap * 2) / 2
    d.text((x, base - 8 * k), "第", font=fs, fill=(255, 255, 255, 255), anchor="ls")
    x += wa + gap
    gold = n == 1
    if gold:
        m = Image.new("L", big.size, 0)
        ImageDraw.Draw(m).text((x, base), num, font=fn, fill=255, anchor="ls")
        bb = m.getbbox()
        u = np.clip((np.arange(big.size[1]) - bb[1]) / max(1, bb[3] - bb[1]), 0, 1)
        stops = [(0.0, (255, 246, 200)), (0.45, (250, 206, 70)), (0.55, (255, 236, 150)), (1.0, (196, 132, 18))]
        rgb = np.zeros((big.size[1], 3))
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            mm = (u >= a) & (u <= b)
            kk = ((u[mm] - a) / (b - a))[:, None]
            rgb[mm] = np.array(ca) * (1 - kk) + np.array(cb) * kk
        grad = Image.fromarray(np.repeat(rgb[:, None, :], big.size[0], 1).astype("uint8"), "RGB").convert("RGBA")
        grad.putalpha(m)
        big = Image.alpha_composite(big, grad)
        d = ImageDraw.Draw(big)
        # 王冠：札の上にのせる
        cw, ch = 116 * k, 68 * k
        bx, by = cx - cw / 2, y0 - ch + 14 * k
        pts = [(bx, by + ch), (bx, by + ch * 0.25), (bx + cw * 0.27, by + ch * 0.6), (bx + cw * 0.5, by),
               (bx + cw * 0.73, by + ch * 0.6), (bx + cw, by + ch * 0.25), (bx + cw, by + ch)]
        d.polygon(pts, fill=(250, 204, 60, 255), outline=(150, 96, 10, 255), width=4 * k)
        for px, py in pts[1:6:2] + [pts[3]]:
            d.ellipse((px - 11 * k, py - 11 * k, px + 11 * k, py + 11 * k), fill=(255, 244, 190, 255))
    else:
        d.text((x, base), num, font=fn, fill=(255, 204, 0, 255), anchor="ls")
    x += wn + gap
    d.text((x, base - 8 * k), "位", font=fs, fill=(255, 255, 255, 255), anchor="ls")
    big.resize((W, H), Image.LANCZOS).save(path)
    return path


def confetti_layer(path, seed):
    """紙吹雪（画面サイズの透明画像。上から下まで散らしておき、位置を動かして降らせる）"""
    from PIL import Image, ImageDraw
    import math
    import numpy as np
    rng = np.random.default_rng(seed)
    k = 2
    im = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cols = [(255, 204, 0), (250, 214, 90), (255, 140, 0), (236, 52, 60), (0, 190, 240), (255, 255, 255), (120, 210, 90)]
    for _ in range(85):
        cx, cy = rng.uniform(0, W * k), rng.uniform(0, H * k)
        w, h = rng.uniform(10, 18) * k, rng.uniform(20, 34) * k
        a = rng.uniform(0, math.pi)
        pts = [(cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a))
               for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
        c = cols[int(rng.integers(len(cols)))]
        d.polygon(pts, fill=(*c, 235))
    im.resize((W, H), Image.LANCZOS).save(path)
    return path


def tame_frame(src, at, path):
    """発表前の「溜め」の画：次のカットの最初のコマを暗くぼかす"""
    from PIL import Image, ImageEnhance, ImageFilter
    f = cg.video_frame(src, at, path)
    im = Image.open(f).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(18))).enhance(0.45)
    im.save(path, quality=92)
    return path


def sparkle_layer(caption_paths, path):
    """きらっ：テロップのまわりに小さな星を散らす"""
    import math
    from PIL import Image, ImageDraw
    boxes = [Image.open(p).getchannel("A").getbbox() for p in caption_paths]
    boxes = [b for b in boxes if b]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    spots = [(x0 - 40, y0 + 10, 30), (x1 + 34, y0 - 6, 38), (x1 + 10, y1 + 18, 22), (x0 + 30, y1 + 30, 18),
             (x0 - 10, y0 - 40, 16)]
    if x0 < 90 or x1 > W - 90:
        # 文字が画面の幅いっぱいのときは、横ではなく文字の上下の角あたりに置く
        spots = [(x0 + 50, y0 - 36, 30), (x1 - 60, y0 - 42, 38), (x1 - 30, y1 + 30, 22), (x0 + 80, y1 + 34, 18),
                 (W / 2 + 60, y0 - 58, 16)]
    m = 50  # 星は画面の端から少し内側に収める
    spots = [(min(max(sx, m), W - m), min(max(sy, m), H - m), r) for sx, sy, r in spots]
    for sx, sy, r in spots:
        pts = []
        for k in range(8):
            a = math.pi / 4 * k
            rr = r if k % 2 == 0 else r * 0.28
            pts.append((sx + rr * math.sin(a), sy - rr * math.cos(a)))
        d.polygon(pts, fill=(255, 245, 160, 255))
    img.save(path)
    return path


def flash_layer(path):
    """やわらかい光：画面の真ん中から外へふんわり広がって消える、少し暖かい白（画面全体が一様に白くならない）"""
    import numpy as np
    from PIL import Image
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H * 0.45) / (H * 0.55)) ** 2)
    a = np.clip(1 - d, 0, 1) ** 1.8
    img = Image.new("RGBA", (W, H), (255, 248, 232, 0))
    img.putalpha(Image.fromarray((a * 255).astype("uint8"), "L"))
    img.save(path)
    return path


def band_layer(path, cy, half=0.15, alpha=0.62):
    """テロップの後ろの、上下がぼけて消える暗い帯（四角い枠ではない）。背景がごちゃつく所でも文字を読ませる"""
    import numpy as np
    from PIL import Image
    y = (np.arange(H) / H - cy) / half
    a = np.clip(1 - np.abs(y), 0, 1) ** 1.6 * alpha
    m = Image.fromarray((np.repeat(a[:, None], W, 1) * 255).astype("uint8"), "L")
    img = Image.new("RGBA", (W, H), (8, 10, 18, 0))
    img.putalpha(m)
    img.save(path)
    return path


def flash_keys(dur, y):
    # ふわっと明るくなって、ゆっくり消える（強さは控えめ）
    return [("KFTypeAlpha", [(0, 0.0), (220_000, 0.38), (dur, 0.0)]),
            ("KFTypeScaleX", [(0, 0.9), (dur, 1.12)])]


def pop_keys(dur, y):
    """ぽんと少し大きく出て、すっと落ち着く。終わりは短くフェード"""
    return [("KFTypeScaleX", [(0, 0.6), (150_000, 1.08), (260_000, 0.98), (340_000, 1.0)]),
            ("KFTypeAlpha", [(0, 0.0), (90_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


def bounce_keys(dur, y):
    """「弾む」：大きく飛び込んできて止まる（どん！）。入りだけ動かし、そのあとは止めておく（ドクドク弾ませない）。
    終わりは短くフェード"""
    pts = [(0, 1.45), (160_000, 0.9), (280_000, 1.06), (380_000, 1.0)]
    return [("KFTypeScaleX", pts),
            ("KFTypeAlpha", [(0, 0.0), (80_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


def tag_keys(dur, y):
    return [("KFTypePositionY", [(0, y - 0.012), (250_000, y)]),
            ("KFTypeAlpha", [(0, 0.0), (150_000, 1.0), (dur - 150_000, 1.0), (dur, 0.0)])]


# ---- 効果音・BGM（その場で合成。著作権の心配なし） ----------------------------------------

def make_sfx(folder, sr=48000):
    import numpy as np
    rng = np.random.default_rng(3)
    out = {}
    # ぽん：短く上がる丸い音
    t = np.arange(int(0.18 * sr)) / sr
    f = 420 + 900 * (1 - np.exp(-t * 40))
    y = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 26) * (1 - np.exp(-t * 900))
    out["pop"] = y / np.abs(y).max() * 0.6
    # きらっ：高い鈴の音を4つ、すばやく上へ
    n = int(0.9 * sr)
    y = np.zeros(n)
    for k, fr in enumerate([1568, 2093, 2637, 3136]):
        s = int(k * 0.05 * sr)
        tt = np.arange(n - s) / sr
        y[s:] += (np.sin(2 * np.pi * fr * tt) + 0.3 * np.sin(2 * np.pi * fr * 2.01 * tt)) * np.exp(-tt * 7) * 0.5
    out["kira"] = y / np.abs(y).max() * 0.5
    # シュッ：短い風の音
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    noise = rng.standard_normal(n)
    yy, lp = np.zeros(n), 0.0
    for k in range(n):
        a = 0.05 + 0.5 * (t[k] / 0.35)
        lp += a * (noise[k] - lp)
        yy[k] = lp
    yy *= np.sin(np.pi * t / 0.35) ** 2
    out["whoosh"] = yy / np.abs(yy).max() * 0.5
    # ドラムロール：小太鼓をだんだん速く・大きく（1.5秒）
    n = int(1.5 * sr)
    y = np.zeros(n)
    t0 = 0.0
    while t0 < 1.45:
        k = int(t0 * sr)
        m = int(0.07 * sr)
        tt = np.arange(m) / sr
        hit = (rng.standard_normal(m) * 0.7 + np.sin(2 * np.pi * 190 * tt) * 0.5) * np.exp(-tt * 45)
        y[k:k + m] += hit[: n - k] * (0.35 + 0.65 * t0 / 1.45)
        t0 += 0.075 - 0.035 * t0 / 1.45
    y = np.convolve(y, [0.5, 0.5], "same")
    out["drum"] = y / np.abs(y).max() * 0.6
    # ジャン！：明るい和音を短く鳴らして、シンバルを重ねる
    n = int(1.1 * sr)
    t = np.arange(n) / sr
    y = np.zeros(n)
    for fr in (523.25, 659.25, 783.99, 1046.5):
        y += (np.sign(np.sin(2 * np.pi * fr * t)) * 0.25 + np.sin(2 * np.pi * fr * t)) * np.exp(-t * 4.5)
    cym = rng.standard_normal(n)
    cym = np.diff(np.concatenate([[0], cym])) * np.exp(-t * 3.2) * 0.9
    y = y / np.abs(y).max() + cym / np.abs(cym).max() * 0.45
    y *= 1 - np.exp(-t * 600)
    out["jan"] = y / np.abs(y).max() * 0.6
    # 拍手（大勢）：短い手拍子をたくさん重ねて、わっと盛り上がってから引いていく（3秒）
    n = int(3.0 * sr)
    y = np.zeros(n)
    for _ in range(420):
        t0 = rng.uniform(0, 2.8) ** 1.3 / 2.8 ** 0.3
        k = int(t0 * sr)
        m = int(0.03 * sr)
        tt = np.arange(m) / sr
        cl = rng.standard_normal(m) * np.exp(-tt * rng.uniform(140, 260))
        cl = np.diff(np.concatenate([[0], cl]))  # 低い音を減らして、手を打つ乾いた音に
        g = np.exp(-max(0.0, t0 - 0.8) * 1.1) * rng.uniform(0.4, 1.0)
        y[k:k + m] += cl[: n - k] * g
    t = np.arange(n) / sr
    y *= (1 - np.exp(-t * 18)) * np.minimum(1, (3.0 - t) / 0.5)
    out["applause"] = y / np.abs(y).max() * 0.6
    # ファンファーレ：「タタタ、ターン！」と明るく上がる金管ふうの音（1.7秒）
    n = int(1.7 * sr)
    y = np.zeros(n)
    notes = [(0.0, 0.12, [523.25]), (0.13, 0.12, [659.25]), (0.26, 0.12, [783.99]),
             (0.40, 1.25, [1046.5, 783.99, 659.25])]
    for st, ln, frs in notes:
        k, m = int(st * sr), int(ln * sr)
        tt = np.arange(m) / sr
        env = (1 - np.exp(-tt * 60)) * np.exp(-tt * (1.2 if ln > 1 else 6))
        for fr in frs:
            vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * tt) * (tt > 0.3)
            ph = 2 * np.pi * np.cumsum(fr * vib) / sr
            tone = sum(np.sin(ph * h) / h ** 1.1 for h in range(1, 9))  # 倍音の多い、ラッパのような音
            y[k:k + m] += tone * env / len(frs) ** 0.5
    y = np.convolve(y, np.ones(6) / 6, "same")  # 角を少し丸める
    out["fanfare"] = y / np.abs(y).max() * 0.6
    paths = {}
    for k, v in out.items():
        p = os.path.join(folder, f"sfx_{k}.wav")
        nr._write_wav(p, v, sr)
        paths[k] = p
    return paths


def _fxs(r):
    return set((r.get("演出") or "").replace("＋", "+").split("+")) - {""}


def make_live_voice(src, t0, dur, path):
    """動画の中の話し声を取り出して、こもり・雑音を減らし、ナレーションと同じくらいの大きさにそろえる"""
    import subprocess
    af = ("highpass=f=90,afftdn=nr=18:nf=-45:tn=1,"
          "equalizer=f=250:t=q:w=1:g=-3,equalizer=f=3500:t=q:w=1.2:g=3,"
          "acompressor=threshold=-24dB:ratio=3:attack=10:release=150,loudnorm=I=-16:TP=-1.5:LRA=9,volume=5dB,alimiter=limit=0.89,"
          f"afade=t=in:d=0.12,afade=t=out:st={max(0.0, dur - 0.25):.3f}:d=0.25")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", src,
                    "-vn", "-ac", "1", "-ar", "44100", "-af", af, path], check=True)
    return path


def _syn(sr):
    """BGMの音色（どれも、その場で合成する）"""
    import numpy as np

    def note(f, dur, kind, vel=1.0):
        tt = np.arange(int(dur * sr)) / sr
        if kind == "koto":  # 琴：弦をはじいた音（Karplus-Strong）。はじいた瞬間だけ少し高く、すぐ本来の高さへ
            per = max(2, int(round(sr / f)))
            rng0 = np.random.default_rng(int(f * 10))
            buf = rng0.uniform(-1, 1, per)
            buf = np.convolve(buf, [0.5, 0.5], "same")
            out = np.zeros(len(tt))
            k = 0
            while k < len(out):
                e = min(len(out), k + per)
                out[k:e] = buf[: e - k]
                buf = 0.996 * 0.5 * (buf + np.roll(buf, 1))
                k = e
            y = out
            env = np.minimum(1, tt / 0.002)
        elif kind == "pluck":  # ウクレレ・ギターのように、はじいてすぐ減る（高い倍音ほど早く消える）
            y = sum(np.sin(2 * np.pi * f * h * tt) * np.exp(-tt * (4 + h * 3.5)) / h for h in range(1, 7))
            env = 1 - np.exp(-tt * 900)
        elif kind == "glock":  # 鉄琴
            y = np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * f * 2.76 * tt) * np.exp(-tt * 12)
            env = np.exp(-tt * 4) * (1 - np.exp(-tt * 600))
        elif kind == "brass":  # 短いブラス（のこぎり波をやわらげる）
            y = sum(np.sin(2 * np.pi * f * h * tt) / h for h in range(1, 10))
            env = (1 - np.exp(-tt * 70)) * np.minimum(1, (dur - tt) / 0.03)
        elif kind == "slap":  # はねるベース
            y = np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2 * tt) * np.exp(-tt * 25)
            env = np.exp(-tt * 7) * (1 - np.exp(-tt * 400))
        elif kind == "synth":  # シンセの短い音（アルペジオ）
            y = sum(np.sin(2 * np.pi * f * h * tt) * 0.8 ** h for h in range(1, 6))
            env = np.exp(-tt * 14) * (1 - np.exp(-tt * 500))
        elif kind == "sub":
            y = np.sin(2 * np.pi * f * tt)
            env = np.minimum(1, tt / 0.01) * np.minimum(1, (dur - tt) / 0.04)
        else:  # pad
            y = sum(np.sin(2 * np.pi * f * d * tt) + 0.3 * np.sin(2 * np.pi * f * 2 * d * tt) for d in (1.0, 1.005, 0.995)) / 3
            env = np.minimum(1, tt / 0.25) * np.minimum(1, (dur - tt) / 0.3)
        return y * env * vel
    return note


def make_bgm_file(src, path, seconds, sr=44100, duck=()):
    """フリーBGMの曲を使う：必要な長さに切り、ほかのBGMと同じくらいの大きさ（-17 LUFS）にそろえ、
    頭は短くフェードイン、最後はフェードアウト。話し声のところだけ下げる（ステレオのまま）"""
    import subprocess
    import wave
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(BGM.get("file_at", 0.0)), "-t", f"{seconds + 0.5:.2f}",
                          "-i", src, "-af", "loudnorm=I=-17:TP=-1.5:LRA=11", "-ac", "2", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    y = np.frombuffer(raw, np.int16).astype(float).reshape(-1, 2) / 32768
    n = int(seconds * sr)
    y = np.vstack([y, np.zeros((max(0, n - len(y)), 2))])[:n]
    t = np.arange(n) / sr
    g = np.minimum(1, t / 0.3) * np.clip((seconds - t) / 1.8, 0, 1)
    for a, b in duck:
        d = np.clip(np.minimum(t - (a - 0.4), (b + 0.4) - t) / 0.4, 0, 1)
        g = np.minimum(g, np.minimum(1, t / 0.3) * np.clip((seconds - t) / 1.8, 0, 1) * (1 - d * (1 - BGM["duck"])))
    y = np.clip(y * g[:, None], -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    return path


def make_bgm(path, seconds, sr=44100, duck=(), material_dir=""):
    """BGM["file"] があればその曲を使う。なければ BGM["style"] の雰囲気で作る（pop 以外は、ここで作る）"""
    import numpy as np
    if BGM.get("file"):
        src = os.path.join(material_dir, BGM["file"])
        if os.path.exists(src):
            return make_bgm_file(src, path, seconds, sr, duck)
        print(f"BGMのファイルが見つからないので、作ったBGMを使います: {src}")
    style = BGM.get("style", "pop")
    if style == "pop":
        return make_bgm_pop(path, seconds, sr, duck)
    rng = np.random.default_rng(7)
    note = _syn(sr)
    n = int((seconds + 1) * sr)
    mix = np.zeros(n)
    mid = lambda m: 440 * 2 ** ((m - 69) / 12)

    def put(y, at):
        a = int(at * sr)
        e = min(n, a + len(y))
        if 0 <= a < n:
            mix[a:e] += y[: e - a]

    def kick(v=0.4):
        tt = np.arange(int(0.25 * sr)) / sr
        return np.sin(2 * np.pi * (48 + 110 * np.exp(-tt * 35)) * tt) * np.exp(-tt * 11) * v

    def noise(dur, decay, v, hp=True):
        y = rng.standard_normal(int(dur * sr)) * np.exp(-np.arange(int(dur * sr)) / sr * decay)
        return (np.diff(np.concatenate([[0], y])) if hp else y) * v

    if style == "wa":  # 新春の和風：琴のメロディとアルペジオ、締め太鼓・大太鼓、ときどき鈴（ヨナ抜き音階、112）
        bpm = 112
        chords = [[62, 69, 74], [59, 66, 71], [55, 62, 67], [57, 64, 69]]
        roots = [50, 47, 43, 45]
    elif style == "variety":  # バラエティ番組風：はねるベース、ブラスの合いの手、16分のハイハット（124）
        bpm = 124
        chords = [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 61, 64, 67]]  # Dm7 G7 Cmaj7 A7
        roots = [38, 43, 36, 45]
    elif style == "uke":  # ほのぼの：ウクレレ風のストローク、鉄琴、やわらかい手拍子（100）
        bpm = 100
        chords = [[60, 64, 67, 72], [57, 60, 64, 69], [53, 57, 60, 65], [55, 59, 62, 67]]  # C Am F G
        roots = [48, 45, 41, 43]
    else:  # electro：さわやかエレクトロ。4つ打ち、裏のハイハット、16分のアルペジオ（122）
        bpm = 122
        chords = [[53, 57, 60, 65], [55, 59, 62, 67], [52, 55, 59, 64], [57, 60, 64, 69]]  # F G Em Am
        roots = [41, 43, 40, 45]
    beat = 60 / bpm
    bar = beat * 4
    t, i = 0.0, 0
    while t < seconds:
        ch, rt = chords[i % 4], roots[i % 4]
        if style == "wa":
            for m in ch:  # 笙のような、うすい和音
                put(note(mid(m), bar, "pad", 0.022), t)
            arp = [ch[0], ch[1], ch[2], ch[1] + 12, ch[2], ch[1]]
            for q, st in enumerate([0, 0.5, 1, 1.5, 2.5, 3]):  # 低めの琴のアルペジオ
                put(note(mid(arp[q] - 12), beat * 1.6, "koto", 0.11), t + st * beat)
            mels = [[(0, 74), (1, 76), (1.5, 79), (2, 81), (3, 79)], [(0, 83), (1, 81), (2, 79), (2.5, 76), (3, 74)],
                    [(0, 79), (0.5, 81), (1, 83), (2, 86), (3, 83)], [(0, 81), (1, 79), (1.5, 76), (2, 74)]]
            if i >= 1:
                for st, m in mels[i % 4]:
                    put(note(mid(m), beat * 1.4, "koto", 0.16), t + st * beat)
            put(kick(0.36), t)  # 大太鼓「ドン」
            put(kick(0.22), t + 2.5 * beat)
            for q in range(8):  # 締め太鼓の刻み（高く短い音）
                tt0 = np.arange(int(0.06 * sr)) / sr
                put(np.sin(2 * np.pi * 620 * tt0) * np.exp(-tt0 * 70) * (0.07 if q % 2 else 0.1), t + q * beat / 2)
            if i % 2 == 1:  # 鈴
                for q in range(3):
                    put(noise(0.25, 14, 0.02), t + (3 + q * 0.17) * beat)
                    put(note(mid(98), 0.4, "glock", 0.03), t + (3 + q * 0.17) * beat)
        elif style == "variety":
            for m in ch:
                put(note(mid(m), bar, "pad", 0.035), t)
            for st, mm in [(0, 0), (0.75, 12), (1.5, 0), (2.0, 7), (2.75, 12), (3.5, 10)]:
                put(note(mid(rt + mm), beat * 0.4, "slap", 0.2), t + st * beat)
            for st in (1.5, 3.5) if i % 2 == 0 else (1.5, 2.5, 3.5):  # ブラスの合いの手
                for m in ch[1:]:
                    put(note(mid(m + 12), beat * 0.22, "brass", 0.05), t + st * beat)
            for b in range(4):
                put(kick(0.38), t + b * beat) if b in (0, 2) else put(noise(0.18, 22, 0.16), t + b * beat)  # スネア
                for q in range(4):
                    put(noise(0.04, 90, 0.035 if q % 2 else 0.05), t + (b + q / 4) * beat)
        elif style == "uke":
            for k, (st, down) in enumerate([(0, 1), (1, 1), (1.5, 0), (2.5, 0), (3, 1), (3.5, 0)]):  # ストローク
                for j, m in enumerate(ch if down else ch[::-1]):
                    put(note(mid(m + 12), beat * 1.2, "pluck", 0.07 if down else 0.05), t + st * beat + j * 0.012)
            put(note(mid(rt), bar * 0.9, "sub", 0.12), t)
            mel = [[76, 79, 81, 79], [76, 72, 74, 76], [77, 76, 74, 72], [74, 76, 79, 74]][i % 4]
            if i % 2 == 1 or i >= 4:
                for b, m in enumerate(mel):
                    put(note(mid(m + 12), beat * 1.5, "glock", 0.05), t + b * beat)
            for b in (1, 3):
                put(noise(0.12, 30, 0.06), t + b * beat)  # やわらかい手拍子
            put(kick(0.22), t)
            put(kick(0.16), t + 2.5 * beat)
        else:
            for m in ch:
                put(note(mid(m), bar, "pad", 0.04), t)
            arp = [ch[0], ch[1], ch[2], ch[3], ch[2] + 12, ch[3], ch[1] + 12, ch[2]]
            for q in range(16):
                put(note(mid(arp[q % 8] + 12), beat * 0.3, "synth", 0.045), t + q * beat / 4)
            for b in range(4):
                put(kick(0.42), t + b * beat)
                put(note(mid(rt), beat * 0.45, "sub", 0.16), t + (b + 0.5) * beat)
                put(noise(0.06, 60, 0.06), t + (b + 0.5) * beat)  # 裏のハイハット
                if b in (1, 3):
                    put(noise(0.15, 25, 0.1), t + b * beat)
        t += bar
        i += 1
    if style == "electro":  # キックに合わせて、ほかの音が少しへこむ（エレクトロらしいうねり）
        ph = (np.arange(n) / sr) % beat / beat
        mix *= 0.65 + 0.35 * np.minimum(1, ph / 0.35)
    mix = mix[: int(seconds * sr)]
    fi, fo = int(0.3 * sr), int(1.8 * sr)
    mix[:fi] *= np.linspace(0, 1, fi)
    mix[-fo:] *= np.linspace(1, 0, fo)
    mix = mix / (np.abs(mix).max() + 1e-9) * 0.8
    gain = np.ones(len(mix))
    for a, b in duck:
        tt = np.arange(len(mix)) / sr
        g = np.clip(np.minimum(tt - (a - 0.4), (b + 0.4) - tt) / 0.4, 0, 1)
        gain = np.minimum(gain, 1 - g * (1 - BGM["duck"]))
    nr._write_wav(path, mix * gain, sr)
    return path


def make_bgm_pop(path, seconds, sr=44100, duck=()):
    """明るいポップ：C→G→Am→F の進行に、木琴のような短いメロディ、やわらかいキック・手拍子・シェイカー、ベース"""
    import numpy as np
    bpm = BGM["bpm"]
    beat = 60 / bpm
    n = int((seconds + 1) * sr)
    mix = np.zeros(n)
    rng = np.random.default_rng(11)

    def tone(f, dur, kind="mallet", vel=1.0):
        tt = np.arange(int(dur * sr)) / sr
        if kind == "mallet":
            y = np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(2 * np.pi * f * 4 * tt) * np.exp(-tt * 30)
            env = np.exp(-tt * 6) * (1 - np.exp(-tt * 400))
        elif kind == "bass":
            y = np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2 * tt)
            env = np.exp(-tt * 3) * (1 - np.exp(-tt * 200))
        else:  # pad
            y = sum(np.sin(2 * np.pi * f * d * tt) for d in (1.0, 1.004, 0.996)) / 3
            env = np.minimum(1, tt / 0.3) * np.minimum(1, (dur - tt) / 0.4)
        return y * env * vel

    def put(y, at):
        s = int(at * sr)
        e = min(n, s + len(y))
        if s < n:
            mix[s:e] += y[: e - s]

    mid = lambda m: 440 * 2 ** ((m - 69) / 12)
    chords = [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]]
    roots = [36, 43, 45, 41]
    melody = [[72, 74, 76, 79, 76, 74, 72, 74], [74, 71, 74, 79, 78, 79, 74, 71],
              [72, 76, 79, 81, 79, 76, 72, 76], [77, 76, 74, 72, 69, 72, 74, 76]]
    bar = beat * 4
    t, i = 0.0, 0
    while t < seconds:
        ch, rt, mel = chords[i % 4], roots[i % 4], melody[i % 4]
        for m in ch:
            put(tone(mid(m), bar, "pad", 0.05), t)
        for b in range(8):  # 8分のベース
            put(tone(mid(rt + (12 if b % 2 else 0)), beat / 2 * 0.9, "bass", 0.16), t + b * beat / 2)
        for b, m in enumerate(mel):  # 木琴のメロディ（ときどき休む）
            if (i // 4) % 2 == 0 and b in (3, 7):
                continue
            put(tone(mid(m), beat * 0.9, "mallet", 0.13), t + b * beat / 2)
        for b in range(4):
            tt = np.arange(int(0.25 * sr)) / sr
            if b in (0, 2):  # キック
                kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)
                put(kick * 0.35, t + b * beat)
            else:  # 手拍子
                clap = rng.standard_normal(len(tt)) * np.exp(-tt * 28)
                clap = np.convolve(clap, [1, -0.9], "same")
                put(clap * 0.07, t + b * beat)
            for h in (0, 0.5):  # シェイカー
                sh = rng.standard_normal(int(0.06 * sr)) * np.exp(-np.arange(int(0.06 * sr)) / sr * 60)
                sh = np.diff(np.concatenate([[0], sh]))
                put(sh * 0.03, t + (b + h) * beat)
        t += bar
        i += 1
    mix = mix[: int(seconds * sr)]
    fi, fo = int(0.3 * sr), int(1.8 * sr)
    mix[:fi] *= np.linspace(0, 1, fi)
    mix[-fo:] *= np.linspace(1, 0, fo)
    mix = mix / (np.abs(mix).max() + 1e-9) * 0.8
    gain = np.ones(len(mix))
    for a, b in duck:  # 話し声のところだけBGMを下げる（前後0.4秒でなめらかに）
        t = np.arange(len(mix)) / sr
        g = np.clip(np.minimum(t - (a - 0.4), (b + 0.4) - t) / 0.4, 0, 1)
        gain = np.minimum(gain, 1 - g * (1 - BGM["duck"]))
    mix = mix * gain
    nr._write_wav(path, mix, sr)
    return path


# ---- CTA・サムネ -----------------------------------------------------------------

LOGO_FONT = "C:/Windows/Fonts/GOTHIC.TTF"  # Century Gothic：プロフィールのロゴの文字に近い、丸みのある書体


def make_cta(material_dir, asset_dir):
    """最後の誘導画面：教室をぼかした背景に、ロゴ・合言葉・No.1の実績・プロフィールへのボタン。
    ふちがギザギザしないよう、2倍の大きさで描いてから縮める。部品ごとの画像で返す"""
    from PIL import Image, ImageDraw, ImageFilter, ImageEnhance, ImageFont
    SS = 2
    bg_src = cg.video_frame(os.path.join(material_dir, CTA["bg"]), CTA["bg_at"], os.path.join(asset_dir, "cta_src.jpg"))
    im = Image.open(bg_src).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)))
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(22))).enhance(0.38)
    bg = os.path.join(asset_dir, "cta_bg.jpg")
    im.save(bg, quality=93)
    parts = []

    def layer(name, draw_fn):
        big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        draw_fn(big, ImageDraw.Draw(big))
        img = big.resize((W, H), Image.LANCZOS)
        p = os.path.join(asset_dir, f"cta_{name}.png")
        img.save(p)
        parts.append((p, name))

    def logo(img, d):
        cx, cy, r = W * SS / 2, H * 0.2 * SS, 150 * SS
        ring = 7 * SS
        d.ellipse((cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring), fill=(255, 255, 255, 255))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(10, 10, 10, 255))
        f = ImageFont.truetype(LOGO_FONT, int(r * 0.4))
        d.text((cx, cy), "Sinmido", font=f, fill=(255, 255, 255, 255), anchor="mm")
    layer("logo", logo)

    def team(img, d):
        f = _font(34 * SS, 700)
        d.text((W * SS / 2, H * 0.297 * SS), "シンミドウ採用チーム", font=f, fill=(235, 235, 235, 255), anchor="mm")
    layer("team", team)

    def slogan(img, d):
        small = line_image(CTA["slogan"], 66, H * 0.36, accent=False)
        img.alpha_composite(small.resize((W * SS, H * SS), Image.LANCZOS))
    layer("slogan", slogan)

    def badge(img, d):
        y = H * 0.525 * SS
        emb = CTA.get("emblem", "")
        if emb and not os.path.isabs(emb):
            emb = os.path.join(material_dir, emb)
        labels = CTA.get("emblem_labels", [])
        if emb and os.path.exists(emb):
            # ホームページと同じ見せ方：白い角丸のカードに、エンブレムと「〇〇 No.1」（No.1は青）
            e = Image.open(emb).convert("RGBA")
            eh = 200 * SS
            e = e.resize((int(e.width * eh / e.height), eh), Image.LANCZOS)
            cw, chh = 410 * SS, 330 * SS
            xs = [W * SS * 0.285, W * SS * 0.715] if len(labels) > 1 else [W * SS / 2]
            for k, x in enumerate(xs):
                x0, y0 = x - cw / 2, y - chh / 2
                d.rounded_rectangle((x0, y0 + 6 * SS, x0 + cw, y0 + chh + 6 * SS), radius=28 * SS, fill=(0, 0, 0, 80))
                d.rounded_rectangle((x0, y0, x0 + cw, y0 + chh), radius=28 * SS, fill=(255, 255, 255, 255))
                img.alpha_composite(e, (int(x - e.width / 2), int(y0 + 22 * SS)))
                if k < len(labels):
                    head, _, tail = labels[k].rpartition(" ")
                    f1, f2 = _font(32 * SS, 900), _font(36 * SS, 900)
                    w1, w2 = f1.getlength(head + " "), f2.getlength(tail)
                    ty = y0 + chh - 46 * SS
                    sx = x - (w1 + w2) / 2
                    d.text((sx, ty), head + " ", font=f1, fill=(40, 46, 60, 255), anchor="lm")
                    d.text((sx + w1, ty), tail, font=f2, fill=(74, 168, 216, 255), anchor="lm")
            ny = y + chh / 2 + 44 * SS
        else:
            f = _font(42 * SS, 800)
            t = CTA["badge"]
            w = f.getlength(t)
            d.rounded_rectangle((W * SS / 2 - w / 2 - 40 * SS, y - 42 * SS, W * SS / 2 + w / 2 + 40 * SS, y + 42 * SS),
                                radius=42 * SS, fill=(74, 168, 216, 255))
            d.text((W * SS / 2, y), t, font=f, fill=(255, 255, 255, 255), anchor="mm")
            ny = y + 74 * SS
        d.text((W * SS / 2, ny), CTA["note"], font=_font(24 * SS, 500), fill=(220, 220, 220, 255), anchor="mm")
    layer("badge", badge)

    def button(img, d):
        y0 = H * 0.71 * SS
        x0, x1 = 120 * SS, W * SS - 120 * SS
        d.rounded_rectangle((x0, y0 - 96 * SS + 8 * SS, x1, y0 + 96 * SS + 8 * SS), radius=96 * SS, fill=(0, 0, 0, 90))
        d.rounded_rectangle((x0, y0 - 96 * SS, x1, y0 + 96 * SS), radius=96 * SS, fill=(255, 210, 0, 255))
        f = _font(50 * SS, 900)
        for k, t in enumerate(CTA["button"].split("／")):
            d.text((W * SS / 2, y0 - 32 * SS + k * 66 * SS), t, font=f, fill=(24, 24, 28, 255), anchor="mm")
    layer("button", button)

    def handle(img, d):
        f = _font(40 * SS, 700)
        d.text((W * SS / 2, H * 0.795 * SS), "▲  " + CTA["handle"], font=f, fill=(255, 255, 255, 255), anchor="mm")
    layer("handle", handle)
    return bg, parts

def _name_tag(name, nx, ny):
    """写真の人の名前：白い文字＋狭い影（小さめ）"""
    from PIL import Image, ImageDraw
    f = _font(46, 800)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text((W * nx, H * ny), name, font=f, fill=255, anchor="mm")
    img = _shadow(mask)
    white = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    white.putalpha(mask)
    return Image.alpha_composite(img, white)


def _open_photo(photo, asset_dir):
    """写真を開く。iPhoneの写真（HEIC）は ffmpeg で普通の画像に直してから"""
    import subprocess
    from PIL import Image, ImageOps
    if photo.lower().endswith((".heic", ".heif")):
        png = os.path.join(asset_dir, os.path.splitext(os.path.basename(photo))[0] + ".png")
        if not os.path.exists(png):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", photo, "-frames:v", "1", png], check=True)
        photo = png
    return ImageOps.exif_transpose(Image.open(photo)).convert("RGB")


def photo_card(photo, asset_dir):
    """横長の写真を縦の画面に：同じ写真をぼかして暗くした背景の真ん中に、写真をまるごと置く"""
    from PIL import Image, ImageEnhance, ImageFilter
    im = _open_photo(photo, asset_dir)
    m = PHOTO_SIDE_CROP  # 左右を少し切って、写真を大きく見せる（人物は切らない範囲）
    im = im.crop((int(im.width * m), 0, int(im.width * (1 - m)), im.height))
    s = max(W / im.width, H / im.height)
    bg = im.resize((int(im.width * s), int(im.height * s)))
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(28))).enhance(0.5)
    ph = int(im.height * W / im.width)
    bg.paste(im.resize((W, ph), Image.LANCZOS), (0, (H - ph) // 2))
    out = os.path.join(asset_dir, "card_" + os.path.splitext(os.path.basename(photo))[0] + ".jpg")
    bg.save(out, quality=93)
    return out


def make_thumbnail_photo(photo, rows, out_path, asset_dir):
    """サムネ（写真版）：横長の写真を下半分に大きく、上は濃い色の背景。テロップは真ん中に大きく。
    写真の上側は背景になじむよう暗くぼかす。プロフィール一覧（3:4）で切れない範囲に文字を置く"""
    import subprocess
    import numpy as np
    from PIL import Image
    t = THUMB_PHOTO
    src = photo
    if photo.lower().endswith((".heic", ".heif")):  # iPhoneの写真は、ffmpegで普通の画像に直してから使う
        src = os.path.join(asset_dir, "thumb_photo.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", photo, "-frames:v", "1", src], check=True)
    im = Image.open(src).convert("RGB")
    x0, y0, x1, y1 = [int(v * s) for v, s in zip(t["crop"], (im.width, im.height, im.width, im.height))]
    im = im.crop((x0, y0, x1, y1))
    ph = int(im.height * W / im.width)
    im = im.resize((W, ph), Image.LANCZOS)
    canvas = Image.new("RGB", (W, H), t["bg"])
    top = H - ph
    canvas.paste(im, (0, top))
    # 写真の上のふちを、背景の色へなめらかにつなぐ
    fade = t["fade"]
    a = np.zeros((H, 1), dtype=np.float32)
    a[top:top + fade, 0] = np.linspace(1, 0, fade) ** 1.4
    a[:top, 0] = 1
    grad = Image.fromarray((np.repeat(a, W, 1) * 255).astype("uint8"), "L")
    canvas.paste(Image.new("RGB", (W, H), t["bg"]), (0, 0), grad)
    canvas = canvas.convert("RGBA")
    r = rows[0]
    keep = dict(CAP)
    CAP.update({"size_small": t["small"], "size_main": t["main"], "tag_size": t["tag"], "max_w": 1000})
    try:
        for p, _ in caption_layers(r["テキスト"], r.get("タグ", ""), os.path.join(asset_dir, "thumb_cap"), t["y"],
                                   (r.get("色") or "黄").strip() or "黄"):
            canvas.alpha_composite(Image.open(p))
        for nx, ny, nm in t.get("names", []):  # 人の名前を小さく
            canvas.alpha_composite(_name_tag(nm, nx, ny))
    finally:
        CAP.clear()
        CAP.update(keep)
    canvas.convert("RGB").save(out_path, quality=93)
    return out_path


def make_thumbnail(material_dir, rows, out_path, asset_dir):
    """サムネ：冒頭と同じ画とテロップ。プロフィール一覧（3:4）で切れないよう文字は中央寄り"""
    from PIL import Image
    if THUMB_PHOTO.get("path") and os.path.exists(THUMB_PHOTO["path"]):
        return make_thumbnail_photo(THUMB_PHOTO["path"], rows, out_path, asset_dir)
    src = cg.video_frame(os.path.join(material_dir, THUMB["src"]), THUMB["at"], os.path.join(asset_dir, "thumb_src.jpg"))
    im = Image.open(src).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)))
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    z = THUMB.get("zoom", 1.0)
    if z > 1.0:
        cw, ch = W / z, H / z
        x0 = min(max(0, THUMB.get("left", 0.5 - 0.5 / z) * W), W - cw)
        y0 = min(max(0, THUMB.get("top", 0.5 - 0.5 / z) * H), H - ch)
        im = im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)
    im = im.convert("RGBA")
    r = rows[0]
    keep = dict(CAP)  # サムネは主張を大きく
    CAP.update({"size_small": THUMB["small"], "size_main": THUMB["main"], "tag_size": THUMB["tag"], "max_w": 1000})
    try:
        for p, _ in caption_layers(r["テキスト"], r.get("タグ", ""), os.path.join(asset_dir, "thumb_cap"), THUMB["y"],
                                   (r.get("色") or "黄").strip() or "黄"):
            im.alpha_composite(Image.open(p))
    finally:
        CAP.clear()
        CAP.update(keep)
    im.convert("RGB").save(out_path, quality=93)
    return out_path


# ---- 組み立て ---------------------------------------------------------------------

def read_rows(path):
    with open(path, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if (r.get("動画") or "").strip()]


def _num(r, k, default):
    v = (r.get(k) or "").strip()
    return float(v) if v else default


def make_voices(rows, material_dir):
    """AivisSpeech で1文ずつ声を作る。台本の「読む速さ」で文ごとに速さを変えられる（例：0.9でゆっくり）"""
    import urllib.parse
    import urllib.request
    import wave
    import numpy as np
    nr.VOICE.update(VOICE)
    nr.AIVIS_DICT.update(DICT)
    # 読み方の辞書をエンジンに登録する（narration_reel と同じ仕組み。声はまだ作らない）
    nr.make_voice_aivis([{"ナレーション": ""} for _ in rows], material_dir)
    base = "http://127.0.0.1:10101"
    out_dir = os.path.join(material_dir, "ナレーション")
    os.makedirs(out_dir, exist_ok=True)

    def post(path, data=None):
        req = urllib.request.Request(base + path, data=data, method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()

    key = "v|" + "|".join(str(VOICE[k]) for k in ("aivis_speaker", "aivis_speed", "aivis_intonation", "aivis_pitch"))
    key += "|dict:" + ",".join(f"{a}={b[0]}{b[1]}" for a, b in sorted(nr.AIVIS_DICT.items()))
    paths = []
    for i, r in enumerate(rows):
        t = (r.get("ナレーション") or "").strip()
        if not t:
            paths.append(None)
            continue
        p = os.path.join(out_dir, f"{i + 1:02d}.wav")
        rates_s = (r.get("読む速さ") or "").strip()
        k = f"{key}|{rates_s}|{t}"
        stamp = p + ".txt"
        if not (os.path.exists(p) and os.path.exists(stamp) and open(stamp, encoding="utf-8").read() == k):
            sid = VOICE["aivis_speaker"]
            # 「｜」で区切った部分ごとに読む速さを変えられる（例：シンミドウ、｜ホール！ と 1｜0.75）
            pieces = [x for x in t.split("｜") if x.strip()]
            rates = [float(v) for v in rates_s.split("｜") if v.strip()] or [1.0]
            rates += [rates[-1]] * (len(pieces) - len(rates))
            chunks, sr = [], 48000
            for k2, (piece, rate) in enumerate(zip(pieces, rates)):
                q = json.loads(post(f"/audio_query?text={urllib.parse.quote(piece)}&speaker={sid}"))
                # 辞書で「平ら（アクセント0）」にした言葉で始まる句は、助詞の手前で下げずに最後まで平らに読む
                # （いちばん長く一致する言葉で決める。「シンミドウホール」は「シンミドウ」より優先）
                def _k(x):  # 伸ばす音の書き方（ー／オ／ウ）の違いをそろえて比べる
                    return "".join(c for c in x if c not in "ーオウ")
                words = sorted(nr.AIVIS_DICT.values(), key=lambda w: -len(_k(w[0])))
                for ap in q["accent_phrases"]:
                    kana = _k("".join(m["text"] for m in ap["moras"]))
                    hit = next((w for w in words if kana.startswith(_k(w[0]))), None)
                    if hit and hit[1] == 0 and hit[0] in FLAT_WORDS:
                        ap["accent"] = len(ap["moras"])
                q.update({"speedScale": VOICE["aivis_speed"] * rate, "intonationScale": VOICE["aivis_intonation"],
                          "pitchScale": VOICE["aivis_pitch"],
                          "prePhonemeLength": 0.05 if k2 == 0 else 0.02,
                          "postPhonemeLength": 0.25 if k2 == len(pieces) - 1 else 0.06,
                          "outputSamplingRate": 48000, "outputStereo": False})
                raw = p + f".raw{k2}.wav"
                open(raw, "wb").write(post(f"/synthesis?speaker={sid}", json.dumps(q).encode("utf-8")))
                with wave.open(raw) as w:
                    sr = w.getframerate()
                    chunks.append(np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32))
                os.remove(raw)
            x = np.concatenate(chunks)
            fi, fo = int(0.01 * sr), int(0.1 * sr)
            x[:fi] *= np.linspace(0, 1, fi)
            x[-fo:] *= np.linspace(1, 0, fo)
            pk = float(np.abs(x).max())
            if pk > 27500:  # 割れないよう、山を -1.5dB までに抑える
                x *= 27500 / pk
            with wave.open(p, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
            open(stamp, "w", encoding="utf-8").write(k)
        paths.append(p)
    return paths


def plan(rows, voices):
    t, out = 0.0, []
    for r, v in zip(rows, voices):
        vd = nr.duration(v) if v else 0.0
        if r["動画"].strip() == "CTA":
            dur = NARR["lead"] + vd + NARR["cta_tail"]
        else:
            usable = (float(r["終了"]) - float(r["開始"])) / _num(r, "速度", 1.0)
            dur = min(usable, max(NARR["min_cut"], NARR["lead"] + vd + NARR["tail"]))
            if "声" in _fxs(r):  # 話し声は途中で切らずに、区間を全部使う
                dur = usable
        out.append({"row": r, "voice": v, "vd": vd, "start": t, "dur": dur, "nar": t + NARR["lead"]})
        t += dur
    return out, t


def add_clip(draft, path, r, start, dur, transition):
    speed = _num(r, "速度", 1.0)
    draft.add_video(path, int(float(r["開始"]) * SEC), start, dur, transition, TRANS, speed)
    seg = draft.video_track["segments"][-1]
    z = _num(r, "拡大", 1.0)
    if z != 1.0:
        u, v = _num(r, "中心X", 0.5), _num(r, "中心Y", 0.5)
        fill = seg["clip"]["scale"]["x"]
        seg["clip"]["scale"] = {"x": fill * z, "y": fill * z}
        lim = z - 1
        x = max(-lim, min(lim, -(u - 0.5) * 2 * z))
        y = max(-lim, min(lim, (v - 0.5) * 2 * z))
        seg["clip"]["transform"] = {"x": x, "y": y}
    vol = _num(r, "元音量", 0.0)
    if vol > 0:
        seg["volume"] = vol
        seg["last_nonzero_volume"] = vol


def build(rows, material_dir, base, asset_dir, voices):
    draft = cg.Draft(base)
    sfx = make_sfx(asset_dir)
    cuts, total = plan(rows, voices)
    for i, c in enumerate(cuts):
        r = c["row"]
        start, dur = int(c["start"] * SEC), int(c["dur"] * SEC)
        last = i == len(cuts) - 1
        nxt_cta = i + 1 < len(cuts) and cuts[i + 1]["row"]["動画"].strip() == "CTA"
        if r["動画"].strip() == "CTA":
            bg, parts = make_cta(material_dir, asset_dir)
            draft.add_photo(bg, start, dur, "soft", False)  # 最後のカット（CTAへの切り替えは、ひとつ前のカットに付ける）
            delays = {"logo": 0.0, "team": 0.15, "slogan": 0.3, "badge": 0.55, "button": 0.85, "handle": 1.05}
            for k, (p, name) in enumerate(parts):
                s2 = start + int(delays.get(name, 0) * SEC)
                keys = pop_keys if name in ("logo", "button") else tag_keys
                nr.add_cropped(draft, p, s2, start + dur - s2, 50 + k, keys)
            nr.add_audio(draft, sfx["kira"], start + int(0.8 * SEC), 900_000, 2, SFX["kira"], "sfx")
        elif r["動画"].strip() == "溜め":
            # 発表前の溜め：次のカットの最初のコマを暗くぼかした画（ドラムロールと合わせる）
            nx = cuts[i + 1]["row"]
            img = tame_frame(os.path.join(material_dir, nx["動画"].strip()), float(nx["開始"]) + 0.05,
                             os.path.join(asset_dir, f"tame_{i:02d}.jpg"))
            draft.add_photo(img, start, dur, "zoom", not last, TRANS)
        elif r["動画"].strip().lower().endswith((".heic", ".heif", ".jpg", ".jpeg", ".png")):
            # 写真：縦の画面に収めたカードにして、ゆっくり寄る
            card = photo_card(os.path.join(material_dir, r["動画"].strip()), asset_dir)
            draft.add_photo(card, start, dur, "zoom", not last, TRANS)
        else:
            add_clip(draft, os.path.join(material_dir, r["動画"].strip()), r, start, dur, not last)
        if c["voice"]:
            nr.add_audio(draft, c["voice"], int(c["nar"] * SEC), int(c["vd"] * SEC), 1)
        text = (r.get("テキスト") or "").strip()
        st = int(c["nar"] * SEC)
        if (r.get("文字の秒") or "").strip():  # 話し声のカットで、テロップを出す時刻（カットの頭からの秒）
            st = start + int(float(r["文字の秒"]) * SEC)
        fxs = _fxs(r)
        rank = next((f[2:] for f in fxs if f.startswith("順位")), "")
        if rank:
            # 順位の札：カットの頭でぽんと出して、カットの終わりまで上に置いておく
            bp = rank_badge(int(rank), os.path.join(asset_dir, f"rank_{i:02d}.png"))
            s2 = start + 120_000
            nr.add_cropped(draft, bp, s2, start + dur - 60_000 - s2, 48, pop_keys)
            nr.add_audio(draft, sfx["jan"], s2, 1_000_000, 3, SFX["jan"], "sfx")
        q = (r.get("質問") or "").strip()
        if q:
            # 質問の札：カットの頭でぽんと出して、カットの終わりまで上に置いておく
            qp = question_card(q, os.path.join(asset_dir, f"q_{i:02d}.png"))
            s2 = start + 60_000
            nr.add_cropped(draft, qp, s2, start + dur - 60_000 - s2, 48, pop_keys)
            nr.add_audio(draft, sfx["pop"], s2, 900_000, 3, SFX["pop"], "sfx")
        if "声" in fxs:
            # 「声から」：その場の声を流し始める秒（カットの頭から）。質問の声を消して、答えだけを聞かせるときに使う
            off = _num(r, "声から", 0.0)
            lv = make_live_voice(os.path.join(material_dir, r["動画"].strip()), float(r["開始"]) + off, c["dur"] - off,
                                 os.path.join(asset_dir, f"live_{i:02d}.wav"))
            nr.add_audio(draft, lv, start + int(off * SEC), dur - int(off * SEC), 1)
        clap = next((float(f[2:]) for f in fxs if f.startswith("拍手") and f[2:]), None)
        if "ゆっくり寄る" in fxs or clap is not None:
            # 絵変わりの少ないカットに動きを：ゆっくり寄っていき、拍手のところで少しぐっと寄る
            seg = draft.video_track["segments"][-1]
            s = seg["clip"]["scale"]["x"]
            pts = [(0, s)]
            if clap is not None:
                at = int(clap * SEC)
                pts += [(at, s * 1.04), (at + 250_000, s * 1.09), (dur, s * 1.11)]
                nr.add_audio(draft, sfx["applause"], start + at, 3_000_000, 3, SFX["applause"], "sfx")
                nr.add_audio(draft, sfx["fanfare"], start + at, 1_700_000, 2, SFX["fanfare"], "sfx")
                # 見た目も盛り上げる：紙吹雪を2層（速さを変えて）降らせ、「パチパチ」をぽんと出し、ふわっと光らせる
                fall = min(2_600_000, dur - at)
                for li, (seed, y0, y1) in enumerate([(21, 1.7, -0.5), (34, 2.1, -0.2)]):
                    cp = confetti_layer(os.path.join(asset_dir, f"confetti_{i:02d}_{li}.png"), seed)
                    draft.add_overlay(cp, start + at + li * 120_000, fall - li * 120_000, W, y0, layer=61 + li,
                                      keys=[("KFTypePositionY", [(0, y0), (fall - li * 120_000, y1)]),
                                            ("KFTypeAlpha", [(0, 1.0), (fall - li * 120_000 - 400_000, 1.0),
                                                             (fall - li * 120_000, 0.0)])])
                pp = os.path.join(asset_dir, f"pachi_{i:02d}.png")
                line_image("【＼パチパチ／】", 62, H * 0.185, color="黄").save(pp)
                nr.add_cropped(draft, pp, start + at + 100_000, min(1_700_000, dur - at - 100_000), 47, pop_keys)
                fp = flash_layer(os.path.join(asset_dir, "flash.png"))
                draft.add_overlay(fp, start + at, 750_000, W, 0.0, layer=60, keys=flash_keys(750_000, 0.0))
            else:
                pts += [(dur, s * 1.12)]
            seg["common_keyframes"].append(cg.keyframes("KFTypeScaleX", pts))
        if "寄り" in fxs and r["動画"].strip() != "CTA":
            # 主張の文字が出るところで、画面がぐっと寄る
            seg = draft.video_track["segments"][-1]
            s = seg["clip"]["scale"]["x"]
            off = st - start + 100_000
            seg["common_keyframes"].append(cg.keyframes("KFTypeScaleX", [
                (0, s), (off, s), (off + 450_000, s * 1.07), (dur, s * 1.09)]))  # ゆっくり寄る
        if "フラッシュ" in fxs:
            p = flash_layer(os.path.join(asset_dir, "flash.png"))
            fs = max(0, start - 150_000)  # 切り替わりの少し手前から光らせて、つなぎ目を包む
            draft.add_overlay(p, fs, 750_000, W, 0.0, layer=60, keys=flash_keys(750_000, 0.0))
        if text and "帯" in fxs:
            bp = band_layer(os.path.join(asset_dir, f"cap_{i:02d}_band.png"), _num(r, "位置", 0.62))
            nr.add_cropped(draft, bp, start, dur - 60_000, 39,
                           lambda d, y: [("KFTypeAlpha", [(0, 0.0), (200_000, 1.0), (d - 200_000, 1.0), (d, 0.0)])])
        if text:
            end = start + dur - 60_000
            layers = caption_layers(text, (r.get("タグ") or "").strip(), os.path.join(asset_dir, f"cap_{i:02d}"),
                                    _num(r, "位置", 0.62), (r.get("色") or "黄").strip() or "黄",
                                    _num(r, "大きさ", 1.0))
            sp = None
            if "きらっ" in fxs:  # 星の位置は、テロップを切り抜く前の画像から決める
                sp = sparkle_layer([p for p, n in layers if n.startswith("line")],
                                   os.path.join(asset_dir, f"cap_{i:02d}_sparkle.png"))
            note = (r.get("注釈") or "").strip()
            if note:
                # 注釈：テロップの下に小さく（※〜の説明）。「／」で改行。インスタのボタンにかからない高さまで
                last_p = [p for p, n in layers if n.startswith("line")][-1]
                from PIL import Image as _Im
                bottom = _Im.open(last_p).getbbox()[3]
                ny = bottom + 34
                for k2, nl in enumerate([x for x in note.split("／") if x.strip()]):
                    np_ = os.path.join(asset_dir, f"cap_{i:02d}_note{k2}.png")
                    line_image(nl, 40, ny + 24 + k2 * 56, accent=False).save(np_)
                    layers.append((np_, f"note{k2}"))
            for k, (p, name) in enumerate(layers):
                if name.startswith("note"):
                    s2 = st + int((0.55 + 0.1 * int(name[-1])) * SEC)
                    nr.add_cropped(draft, p, s2, end - s2, 40 + k, tag_keys)
                    continue
                if name == "tag":
                    s2, keys = st, tag_keys
                else:
                    s2, keys = st + int((0.1 + 0.12 * int(name[-1])) * SEC), pop_keys
                    if "弾む" in fxs and name == layers[-1][1]:  # 主張の行（いちばん下の行）を弾ませる
                        keys = bounce_keys
                nr.add_cropped(draft, p, s2, end - s2, 40 + k, keys)
            if sp:
                s2 = st + 250_000
                nr.add_cropped(draft, sp, s2, min(end - s2, 1_200_000), 45,
                               lambda d, y: [("KFTypeScaleX", [(0, 0.3), (200_000, 1.15), (350_000, 1.0)]),
                                             ("KFTypeAlpha", [(0, 0.0), (120_000, 1.0), (d - 300_000, 1.0), (d, 0.0)])])
        fx = (r.get("効果音") or "").strip()
        if fx in sfx:
            at = st if fx != "whoosh" else max(0, start - 120_000)
            nr.add_audio(draft, sfx[fx], at, 900_000, 2, SFX[fx], "sfx")
    if BGM["on"]:
        duck = [(c["start"], c["start"] + c["dur"]) for c in cuts if "声" in _fxs(c["row"])]
        name = "file" if BGM.get("file") else BGM.get("style", "pop")
        bgm = make_bgm(os.path.join(asset_dir, f"bgm_{name}.wav"), total, duck=duck, material_dir=material_dir)
        nr.add_audio(draft, bgm, 0, int(total * SEC), 4, BGM["volume"], "bgm")
    draft.d["duration"] = int(total * SEC)
    return draft.d, int(total * SEC), len(cuts)


def main():
    args = sys.argv[1:]
    folder = None
    if "--folder" in args:
        k = args.index("--folder")
        folder = args[k + 1]
        del args[k:k + 2]
    if "--config" in args:
        # 作品ごとの設定（サムネ・CTA・BGMなど）を JSON で上書きする。例：{"THUMB": {"src": "IMG_1005.MOV", "at": 2.0}}
        k = args.index("--config")
        with open(args[k + 1], encoding="utf-8") as f:
            conf = json.load(f)
        del args[k:k + 2]
        for name, val in conf.items():
            globals()[name].update(val)
    if "--thumb" in args:
        k = args.index("--thumb")
        THUMB_PHOTO["path"] = args[k + 1]
        del args[k:k + 2]
    csv_path, material_dir, name = [a for a in args if not a.startswith("--")][:3]
    rows = read_rows(csv_path)
    out_dir = os.path.join(cg.OUTPUT_ROOT, folder or name)
    asset_dir = os.path.join(out_dir, "素材", "_generated")
    os.makedirs(asset_dir, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    print(f"作品フォルダ: {out_dir}")
    thumb = make_thumbnail(material_dir, rows, os.path.join(out_dir, f"{os.path.basename(out_dir)}_サムネ.jpg"), asset_dir)
    print(f"サムネ: {thumb}")
    voices = make_voices(rows, material_dir)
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
