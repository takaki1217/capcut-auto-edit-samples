"""参考動画のオープニング（アルバムの表紙）に、新しい写真と様邸名をはめ込んだ動画を作る。
使い方: python render_opening.py 元クリップ.mp4 新しい写真.jpg "小松様邸の軌跡" 出力.mp4"""
import cv2, numpy as np, sys, subprocess
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SRC, PHOTO, TITLE, OUT = sys.argv[1:5]
N = 180                     # 6秒ぶん（29.97fps）
FULL = 152                  # このコマから写真が画面いっぱい
Q0 = np.float32([[642, 488], [1317, 432], [1359, 821], [672, 879]])  # フレーム0の写真の四隅
OLD_TITLE = (770, 336, 1152, 422)   # フレーム0の旧タイトルの範囲
FONT = "C:/Windows/Fonts/yumindb.ttf"
TEXT_RGB = (160, 161, 151)

frames = []
cap = cv2.VideoCapture(SRC)
while len(frames) < N:
    ok, f = cap.read()
    if not ok: break
    frames.append(f)
Hh, Ww = frames[0].shape[:2]
sift = cv2.SIFT_create(4000)
small = lambda g: cv2.resize(g, (Ww // 2, Hh // 2))
S = np.diag([2, 2, 1]).astype(np.float64); Si = np.linalg.inv(S)


def match(a, ma, b, mb, ratio=0.7):
    ka, da = sift.detectAndCompute(small(a), None if ma is None else small(ma))
    kb, db = sift.detectAndCompute(small(b), None if mb is None else small(mb))
    m = cv2.BFMatcher().knnMatch(da, db, k=2)
    good = [x for x, y in m if x.distance < ratio * y.distance]
    if len(good) < 12: return None
    p = np.float32([ka[x.queryIdx].pt for x in good]); q = np.float32([kb[x.trainIdx].pt for x in good])
    H, inl = cv2.findHomography(p, q, cv2.RANSAC, 1.5)
    if H is None or inl.sum() < 12: return None
    return S @ H @ Si


gray = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]

# 1) アルバムの動き（フレーム0→t）。写真の外（革・机）だけで追う
album = [np.eye(3)]
for t in range(1, FULL):
    q = cv2.perspectiveTransform(Q0[None], album[-1])[0]
    m = np.full(gray[t].shape, 255, np.uint8)
    cv2.fillConvexPoly(m, (q.mean(0) + (q - q.mean(0)) * 1.1).astype(np.int32), 0)
    m0 = np.full(gray[t].shape, 255, np.uint8); cv2.fillConvexPoly(m0, (q.mean(0) + (q - q.mean(0)) * 1.1).astype(np.int32), 0)
    H = match(gray[t - 1], m0, gray[t], m)
    if H is None:  # 革がほとんど映らなくなったら、直前の動きを延長する
        H = album[-1] @ np.linalg.inv(album[-2])
        album.append(H @ album[-1])
    else:
        album.append(H @ album[-1])

# 2) 写真の中身の動き（全画面になったコマ R →t）
R = gray[FULL]
inner = []
for t in range(N):
    if t < FULL:
        q = cv2.perspectiveTransform(Q0[None], album[t])[0]
        m = np.zeros(gray[t].shape, np.uint8)
        cv2.fillConvexPoly(m, (q.mean(0) + (q - q.mean(0)) * 0.97).astype(np.int32), 255)
    else:
        m = None
    H = match(R, None, gray[t], m)
    inner.append(H if H is not None else (inner[-1] if inner else np.eye(3)))
    if t % 30 == 0: print("inner", t, flush=True)

# 3) 新しい写真を R と同じ構図（1920×1080いっぱい）にする。
#    アルバムが引いているコマでは R の外側まで写るので、その範囲まで写真で覆う
#    （足りないと端の画素が引き伸ばされて、筋のような乱れになる）
x_lo, y_lo, x_hi, y_hi = 0.0, 0.0, float(Ww), float(Hh)
for t in range(FULL):
    q = cv2.perspectiveTransform(Q0[None], album[t])[0]
    r = cv2.perspectiveTransform(q[None].astype(np.float64), np.linalg.inv(inner[t]))[0]
    x_lo, y_lo = min(x_lo, r[:, 0].min()), min(y_lo, r[:, 1].min())
    x_hi, y_hi = max(x_hi, r[:, 0].max()), max(y_hi, r[:, 1].max())
# 足りない側だけ余白を取る（全方向に同じだけ取ると、写真を必要以上に拡大してしまう）
ml, mt = int(np.ceil(max(0, -x_lo))) + 4, int(np.ceil(max(0, -y_lo))) + 4
mr, mb = int(np.ceil(max(0, x_hi - Ww))) + 4, int(np.ceil(max(0, y_hi - Hh))) + 4
ph = ImageOps.exif_transpose(Image.open(PHOTO)).convert("RGB")
cw, ch = Ww + ml + mr, Hh + mt + mb
sc = max(cw / ph.width, ch / ph.height)
ph = ph.resize((round(ph.width * sc), round(ph.height * sc)), Image.LANCZOS)
if sc > 1:  # 小さい写真を引き伸ばしたぶん、輪郭を少しだけ締める
    ph = ph.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
# 写真の余る分は、R（画面いっぱいのコマ）が写真の中央に来るように割り振る
cx = min(max((ph.width - Ww) / 2 - ml, 0), ph.width - cw)
cy = min(max((ph.height - Hh) / 2 - mt, 0), ph.height - ch)
l, tp = int(round(cx)), int(round(cy))
newR = cv2.cvtColor(np.array(ph.crop((l, tp, l + cw, tp + ch))), cv2.COLOR_RGB2BGR)
Toff = np.array([[1, 0, -ml], [0, 1, -mt], [0, 0, 1]], np.float64)  # 余白つきの画像 → R の座標
M = (ml, mt, mr, mb)
print("margin", M, flush=True)

# 4) 旧タイトルを消すための革の当て布（フレーム0で、少し上の革を写す）
x0, y0, x1, y1 = OLD_TITLE
f0 = frames[0]
clean0 = f0.copy()
clean0[y0:y1, x0:x1] = f0[y0 - 90:y1 - 90, x0:x1]
tmask0 = np.zeros((Hh, Ww), np.uint8)
cv2.rectangle(tmask0, (x0, y0), (x1, y1), 255, -1)
tmask0 = cv2.GaussianBlur(tmask0, (15, 15), 0)

# 5) 新タイトル（表紙の平面上に、写真の上辺と平行に置く）
rect = np.float32([[0, 0], [1000, 0], [1000, 580], [0, 580]])
P = cv2.getPerspectiveTransform(rect, Q0)            # 表紙の平面 → フレーム0
Pi = np.linalg.inv(P)
oc = cv2.perspectiveTransform(np.float32([[[(x0 + x1) / 2, (y0 + y1) / 2]]]), Pi)[0][0]
old_h = cv2.perspectiveTransform(np.float32([[[x0, y0 + 8]], [[x0, y1 - 8]]]).reshape(1, -1, 2), Pi)[0]
size = int(abs(old_h[1][1] - old_h[0][1]) * 0.80)
plane = Image.new("RGBA", (1000, 1000), (0, 0, 0, 0))
font = ImageFont.truetype(FONT, size)
# 平面の座標は写真の左上が(0,0)。タイトルは写真より上（yがマイナス）なので、400ずらして描く
OFF = 400
d = ImageDraw.Draw(plane)
d.text((oc[0] + 1.5, oc[1] + OFF + 1.5), TITLE, font=font, fill=(0, 0, 0, 150), anchor="mm")
d.text((oc[0], oc[1] + OFF), TITLE, font=font, fill=TEXT_RGB + (255,), anchor="mm")
plane = cv2.cvtColor(np.array(plane), cv2.COLOR_RGBA2BGRA)
T = np.array([[1, 0, 0], [0, 1, -OFF], [0, 0, 1]], np.float64)

# 6) 合成して書き出す
ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{Ww}x{Hh}",
                       "-r", "30000/1001", "-i", "-", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", OUT],
                      stdin=subprocess.PIPE)
def shrunk(t):
    """アルバムの中で写真がどれだけ縮んで写るか（1より小さいほど小さく写る）"""
    if t >= FULL:
        return 1.0
    q = cv2.perspectiveTransform(Q0[None], album[t])[0]
    r = cv2.perspectiveTransform(q[None].astype(np.float64), np.linalg.inv(inner[t]))[0]
    return float(np.sqrt(cv2.contourArea(q.astype(np.float32)) / cv2.contourArea(r.astype(np.float32))))


# 縮めて写すときは、先に縮むぶんだけぼかしておく（そのままだと外壁の細かい模様がギザギザにちらつく）
prefiltered = {}
for t in range(N):
    f = frames[t].copy().astype(np.float32)
    k = round(min(1.0, shrunk(t)), 2)
    if k not in prefiltered:
        prefiltered[k] = newR if k >= 0.95 else cv2.GaussianBlur(newR, (0, 0), 0.5 * np.sqrt(1 / k ** 2 - 1))
    warpedR = cv2.warpPerspective(prefiltered[k], inner[t] @ Toff, (Ww, Hh), flags=cv2.INTER_CUBIC,
                                  borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    if t < FULL:
        A = album[t]
        # 旧タイトルを消す
        cl = cv2.warpPerspective(clean0, A, (Ww, Hh)).astype(np.float32)
        mk = cv2.warpPerspective(tmask0, A, (Ww, Hh)).astype(np.float32)[..., None] / 255
        f = f * (1 - mk) + cl * mk
        # 写真の範囲（元の写真の位置）を新しい写真に
        q = cv2.perspectiveTransform(Q0[None], A)[0]
        pm = np.zeros((Hh, Ww), np.uint8)
        cv2.fillConvexPoly(pm, q.astype(np.int32), 255, lineType=cv2.LINE_AA)
        pm = pm.astype(np.float32)[..., None] / 255
        f = f * (1 - pm) + warpedR * pm
        # 新タイトル
        tw = cv2.warpPerspective(plane, A @ P @ T, (Ww, Hh), flags=cv2.INTER_LINEAR).astype(np.float32)
        a = tw[..., 3:4] / 255
        f = f * (1 - a) + tw[..., :3] * a
    else:
        f = warpedR
    ff.stdin.write(np.clip(f, 0, 255).astype(np.uint8).tobytes())
ff.stdin.close(); ff.wait()
print("done", OUT)
