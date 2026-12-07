"""参考動画のエンディング（SHU-HOUSEのカード）の宛名「〇〇さまへ」を差し替えた動画を作る。
使い方: python render_ending.py 元クリップ.mp4 "小松さまへ" 出力.mp4"""
import cv2, numpy as np, sys, subprocess
from PIL import Image, ImageDraw, ImageFont

SRC, NAME, OUT = sys.argv[1:4]
REF = 230                          # カードが止まって見えるコマ（基準）
CARD = (165, 310)                  # カードが映るコマの範囲（前後のフェードを含む）
BOX = (1150, 700, 1650, 830)       # 基準コマで宛名がある辺り
FONT = "C:/Windows/Fonts/yumindb.ttf"

frames = []
cap = cv2.VideoCapture(SRC)
while True:
    ok, f = cap.read()
    if not ok: break
    frames.append(f)
Hh, Ww = frames[0].shape[:2]
ref = frames[REF]

# 1) 宛名の文字（白）を見つけて消す
x0, y0, x1, y1 = BOX
hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
txt = np.zeros((Hh, Ww), np.uint8)
# 白い文字のうち、周りが暗い（帯の上にある）ものだけ。上の白いカードは除く
local = cv2.blur(hsv[..., 2], (41, 41))[y0:y1, x0:x1]
sub = (hsv[y0:y1, x0:x1, 2] > 170) & (hsv[y0:y1, x0:x1, 1] < 70) & (local < 150)
txt[y0:y1, x0:x1][sub] = 255
# 文字らしい大きさの塊だけ残す（カードの縁の小さな白い点を除く）
n, lab, st, _ = cv2.connectedComponentsWithStats(txt)
for k in range(1, n):
    if st[k, 4] < 100 or st[k, 3] < 15:
        txt[lab == k] = 0
ys, xs = np.where(txt > 0)
pts = np.column_stack([xs, ys]).astype(np.float32)
(cx, cy), (rw, rh), ang = cv2.minAreaRect(pts)
if rw < rh: rw, rh, ang = rh, rw, ang + 90
if ang > 45: ang -= 90
print("old name box", round(cx), round(cy), round(rw), round(rh), round(ang, 2))
m = cv2.dilate(txt, np.ones((7, 7), np.uint8))
clean = cv2.inpaint(ref, m, 6, cv2.INPAINT_TELEA)

# 2) 同じ大きさ・位置で新しい宛名を描く（元の文字の外枠に、旧宛名を同じ書体で描いたときの外枠を合わせる）
bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max(), ys.max()
def bbox_of(s, size):
    return ImageFont.truetype(FONT, size).getbbox(s)
size = 10
while bbox_of("石田さまへ", size + 1)[2] - bbox_of("石田さまへ", size + 1)[0] <= bx1 - bx0: size += 1
font = ImageFont.truetype(FONT, size)
ob = bbox_of("石田さまへ", size); nb = bbox_of(NAME, size)
# 旧宛名の中心に、新しい宛名の中心をそろえる
ox = (bx0 + bx1) / 2 - (ob[0] + ob[2]) / 2
oy = by0 - ob[1]
lay = Image.new("RGBA", (Ww, Hh), (0, 0, 0, 0))
ImageDraw.Draw(lay).text((ox + ((ob[0] + ob[2]) - (nb[0] + nb[2])) / 2, oy), NAME, font=font, fill=(255, 255, 255, 255))
lay = cv2.cvtColor(np.array(lay), cv2.COLOR_RGBA2BGRA).astype(np.float32)
a = lay[..., 3:4] / 255
new = clean.astype(np.float32) * (1 - a) + lay[..., :3] * a
# 宛名の周りをまるごと差し替える範囲（旧宛名より広めに取り、境目はぼかす）
area = cv2.dilate(np.maximum(m, (a[..., 0] * 255).astype(np.uint8)), np.ones((31, 31), np.uint8))
feather = cv2.GaussianBlur(area.astype(np.float32) / 255, (0, 0), 6)
ref_f, new_f = ref.astype(np.float32), new.astype(np.float32)
SIGMAS = (0, 1, 2, 3, 4.5, 6, 8, 11, 15)   # 動きの速いコマのぶれに合わせるぼかしの候補


def blur(img, s):
    return img if s == 0 else cv2.GaussianBlur(img, (0, 0), s)


# 3) 各コマで、カードの動きに合わせて宛名の周りを差し替える。
#    差分を足すだけだと、カードが速く動いてぶれたコマで旧宛名の輪郭が残るので、
#    基準コマを同じ程度にぼかしたもので置き換える（フェード中は白いロゴ画面と混ぜる）
sift = cv2.SIFT_create(4000)
kr, dr = sift.detectAndCompute(cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY), None)
ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{Ww}x{Hh}",
                       "-r", "30000/1001", "-i", "-", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", OUT],
                      stdin=subprocess.PIPE)
last_H = np.eye(3)
for t, f in enumerate(frames):
    out = f
    if CARD[0] <= t <= CARD[1]:
        W = frames[CARD[0] - 3] if t < REF else frames[min(CARD[1] + 3, len(frames) - 1)]
        kt, dt = sift.detectAndCompute(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), None)
        H = None
        if dt is not None and len(kt) >= 12:
            mm = cv2.BFMatcher().knnMatch(dr, dt, k=2)
            good = [p for p, q in mm if p.distance < 0.7 * q.distance]
            if len(good) >= 12:
                H, inl = cv2.findHomography(np.float32([kr[p.queryIdx].pt for p in good]),
                                            np.float32([kt[p.trainIdx].pt for p in good]), cv2.RANSAC, 2.0)
        if H is None:
            H = last_H
        last_H = H
        Mw = cv2.warpPerspective(feather, H, (Ww, Hh))[..., None]
        inside = Mw[..., 0] > 0.5
        if inside.any():
            r = cv2.warpPerspective(ref_f, H, (Ww, Hh), borderMode=cv2.BORDER_REPLICATE)
            nw = cv2.warpPerspective(new_f, H, (Ww, Hh), borderMode=cv2.BORDER_REPLICATE)
            fv, wv, ff32 = f.astype(np.float32)[inside], W.astype(np.float32)[inside], f.astype(np.float32)
            best = None
            for sg in SIGMAS:
                rv = blur(r, sg)[inside]
                den = ((rv - wv) ** 2).sum()
                al = float(np.clip(((fv - wv) * (rv - wv)).sum() / den, 0, 1)) if den > 0 else 1.0
                err = ((fv - (al * rv + (1 - al) * wv)) ** 2).mean()
                if best is None or err < best[0]:
                    best = (err, sg, al)
            _, sg, al = best
            P = al * blur(nw, sg) + (1 - al) * W.astype(np.float32)
            out = np.clip(ff32 * (1 - Mw) + P * Mw, 0, 255).astype(np.uint8)
    ff.stdin.write(out.tobytes())
ff.stdin.close(); ff.wait()
cv2.imwrite(OUT.replace(".mp4", "_ref.png"), new.astype(np.uint8))
print("done", OUT)
