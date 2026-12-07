"""台本の表（CSV）と写真フォルダから、CapCutのプロジェクト（ドラフト）を組み立てる。

使い方:
  python capcut_gen.py 台本.csv 写真フォルダ プロジェクト名

- CapCutで先に空のプロジェクトを作っておき、その名前を指定する
- 実行前にCapCutを閉じておくこと（開いたままだと上書きされる）
- 書き込み前に、元のプロジェクトを「ビデオ/CapCut素材/_backup」へ丸ごと退避する
"""
import copy
import csv
import json
import os
import shutil
import struct
import sys
import time
import uuid

DRAFT_ROOT = os.path.join(os.environ["LOCALAPPDATA"], "CapCut", "User Data", "Projects", "com.lveditor.draft")
BACKUP_ROOT = os.path.join(os.environ["USERPROFILE"], "Videos", "CapCut素材", "_backup")
# 作品ごとのフォルダ（台本・写真・カバー・書き出した動画）を置く場所
OUTPUT_ROOT = os.path.join(os.environ["USERPROFILE"], "OneDrive", "デスクトップ", "AI自動編集サンプル")

W, H = 1080, 1920
SEC = 1_000_000  # CapCutの時間単位はマイクロ秒

FONT_GOTHIC_B = "C:/WINDOWS/Fonts/YuGothB.ttc"

# 文字のすぐ周りだけに落ちる控えめな影（diffuseが大きいほど影が広がる）
SOFT_SHADOW = {"diffuse": 0.06, "alpha": 0.4, "distance": 1.5, "angle": -45.0, "color": [0, 0, 0]}

# 文字の大きさの一括倍率
TEXT_SCALE = 1.2

TRANSITION = {
    "name": "ミックス",
    "effect_id": "6724845717472416269",
    "path": os.path.join(os.environ["LOCALAPPDATA"], "CapCut", "User Data", "Cache", "effect",
                         "6724845717472416269", "7b53f4c008c4c684fccf8c7d4d46cc92").replace("\\", "/"),
    "duration": 466_666,  # CapCutが14コマ（30fps）にそろえるので、最初から合わせる
}

# テキストの見た目。位置yは画面中央が0、上端が+1
STYLES = {
    "hook":    dict(font=FONT_GOTHIC_B, size=9.0, color="#FFFFFF", spacing=2, shadow=True, y=0.18),
    "title":   dict(font=FONT_GOTHIC_B, size=9.0, color="#FFFFFF", spacing=2, shadow=True, y=0.42),
    "info":    dict(font=FONT_GOTHIC_B, size=5.0, color="#333333", spacing=1, bg=("#FFFFFF", 0.85), y=0.22),
    "label":   dict(font=FONT_GOTHIC_B, size=5.5, color="#FFFFFF", spacing=4, bg=("#7A7A7A", 0.75), y=0.52),
    "caption": dict(font=FONT_GOTHIC_B, size=7.0, color="#FFFFFF", spacing=2, shadow=True, y=0.38),
    "point":   dict(font=FONT_GOTHIC_B, size=7.0, color="#FFFFFF", spacing=1, shadow=True, y=0.52),
    "pointbox": dict(font=FONT_GOTHIC_B, size=5.0, color="#333333", spacing=1, bg=("#FFFFFF", 0.85), y=0.40),
    "ending":  dict(font=FONT_GOTHIC_B, size=7.0, color="#FFFFFF", spacing=2, shadow=True, y=0.10),
    # アイデア型のエンディング（グレーの無地背景の上に置く）
    "endcard": dict(font=FONT_GOTHIC_B, size=6.0, color="#3A3A3A", spacing=1, y=0.60),
    "endsub":  dict(font=FONT_GOTHIC_B, size=4.5, color="#5A5A5A", spacing=1, y=0.05),
}

# アイデア型の「〇選」バッジ（白い丸）。位置yはテキストと同じ基準
BADGE = {"size_px": 230, "y": -0.08}

# テキストは写真の切り替わりから少し遅れて出し、少し早めに消す
TEXT_IN = 300_000
TEXT_OUT = 300_000

# 作品集型は、CapCutで手直しした「1023スライドショー③」に合わせたタイミング
#   帯・CTAは切り替わりの7コマ後に出し、トランジションは14コマ（30fps）
PORTFOLIO_TIMING = {"text_in": 233_333, "transition": 466_666}


def uid():
    return str(uuid.uuid4()).upper()


def image_size(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + seg_len
    raise ValueError(f"画像サイズが読めません: {path}")


def hex_rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def tr(start, dur):
    return {"start": start, "duration": dur}


# ---- マテリアル -------------------------------------------------------------

VIDEO_EXT = (".mov", ".mp4", ".m4v")


def is_video(name):
    return name.lower().endswith(VIDEO_EXT)


def video_info(path):
    """画面に映る向きでの幅・高さと、長さ（マイクロ秒）。縦撮りのmovは回転情報で向きを直す"""
    import subprocess
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    st = info["streams"][0]
    w, h = st["width"], st["height"]
    rot = 0
    for sd in st.get("side_data_list", []):
        rot = int(sd.get("rotation", rot) or 0)
    if abs(rot) in (90, 270):
        w, h = h, w
    return w, h, int(float(info["format"]["duration"]) * SEC)


def photo_material(path, w, h):
    return {
        "id": uid(), "type": "photo", "duration": 10_800_000_000,
        "path": path.replace("\\", "/"), "media_path": "", "local_id": "", "has_audio": False,
        "reverse_path": "", "intensifies_path": "", "reverse_intensifies_path": "",
        "intensifies_audio_path": "", "cartoon_path": "",
        "width": w, "height": h, "category_id": "", "category_name": "", "material_id": "",
        "material_name": os.path.basename(path), "material_url": "",
        "crop": {"upper_left_x": 0.0, "upper_left_y": 0.0, "upper_right_x": 1.0, "upper_right_y": 0.0,
                 "lower_left_x": 0.0, "lower_left_y": 1.0, "lower_right_x": 1.0, "lower_right_y": 1.0},
        "crop_ratio": "free", "audio_fade": None, "crop_scale": 1.0, "extra_type_option": 0,
        "stable": {"stable_level": 0, "matrix_path": "", "time_range": tr(0, 0)},
        "matting": {"flag": 0, "path": "", "interactiveTime": [], "has_use_quick_brush": False, "strokes": [],
                    "has_use_quick_eraser": False, "expansion": 0, "feather": 0, "reverse": False,
                    "custom_matting_id": "", "enable_matting_stroke": False},
        "source": 0, "source_platform": 0, "formula_id": "", "check_flag": 62978047,
        "is_unified_beauty_mode": False, "object_locked": None, "smart_motion": None,
        "multi_camera_info": None, "freeze": None, "picture_from": "none",
        "picture_set_category_id": "", "picture_set_category_name": "", "team_id": "",
        "local_material_id": "", "origin_material_id": "", "request_id": "",
        "has_sound_separated": False, "is_text_edit_overdub": False, "is_ai_generate_content": False,
        "aigc_type": "none", "is_copyright": False,
    }


def text_material(text, st):
    r, g, b = hex_rgb(st["color"])
    style = {
        "fill": {"content": {"render_type": "solid", "solid": {"color": [r, g, b]}}},
        "font": {"path": st["font"], "id": ""},
        "size": st["size"] * TEXT_SCALE,
        "bold": True,
        "useLetterColor": True,
        "range": [0, len(text)],
    }
    # CapCutは影をテキスト本体（styles）側で持つ。マテリアルのhas_shadowは見ていない
    if st.get("shadow"):
        style["shadows"] = [{
            "diffuse": SOFT_SHADOW["diffuse"], "alpha": SOFT_SHADOW["alpha"],
            "distance": SOFT_SHADOW["distance"], "angle": SOFT_SHADOW["angle"],
            "content": {"render_type": "solid", "solid": {"color": SOFT_SHADOW["color"]}},
        }]
    content = {"text": text, "styles": [style]}
    bg = st.get("bg")
    return {
        "id": uid(), "type": "text", "name": "", "recognize_task_id": "", "recognize_text": "",
        "content": json.dumps(content, ensure_ascii=False), "base_content": "",
        "words": {"start_time": [], "end_time": [], "text": []},
        "current_words": {"start_time": [], "end_time": [], "text": []},
        "global_alpha": 1.0,
        "background_color": bg[0] if bg else "",
        "background_alpha": bg[1] if bg else 1.0,
        "background_style": 1 if bg else 0,
        "background_round_radius": 0.0, "background_width": 0.14, "background_height": 0.14,
        "background_vertical_offset": 0.0, "background_horizontal_offset": 0.0,
        "combo_info": {"text_templates": []},
        "layer_weight": 1, "letter_spacing": st["spacing"] * 0.05, "line_spacing": 0.12,
        "has_shadow": False, "shadow_color": "#000000",
        "shadow_alpha": SOFT_SHADOW["alpha"], "shadow_smoothing": SOFT_SHADOW["diffuse"],
        "shadow_distance": SOFT_SHADOW["distance"],
        "shadow_point": {"x": 0.636396103067893, "y": -0.636396103067893}, "shadow_angle": -45.0,
        "border_alpha": 1.0, "border_color": "", "border_width": 0.08, "border_mode": 0,
        "style_name": "", "text_color": st["color"], "text_alpha": 1.0,
        "font_name": "", "font_title": "none", "font_size": st["size"] * TEXT_SCALE, "font_path": st["font"],
        "font_id": "", "font_resource_id": "", "initial_scale": 1.0, "font_url": "",
        "typesetting": 0, "alignment": 1, "line_feed": 1, "use_effect_default_color": False,
        "is_rich_text": False, "shape_clip_x": False, "shape_clip_y": False, "ktv_color": "",
        "text_to_audio_ids": [], "bold_width": 0.0, "italic_degree": 0, "underline": False,
        "underline_width": 0.05, "underline_offset": 0.22, "sub_type": 0, "check_flag": 23,
        "text_size": 30, "font_category_name": "", "font_source_platform": 0,
        "font_third_resource_id": "", "font_category_id": "", "add_type": 0, "operation_type": 0,
        "recognize_type": 0, "fonts": [], "background_fill": "", "font_team_id": "",
        "group_id": "", "preset_id": "", "preset_name": "", "preset_category": "",
        "preset_category_id": "", "preset_index": 0, "preset_has_set_alignment": False,
        "force_apply_line_max_width": False, "language": "", "relevance_segment": [],
        "original_size": [], "fixed_width": -1.0, "fixed_height": -1.0, "line_max_width": 0.82,
        "oneline_cutoff": False, "cutoff_postfix": "", "subtitle_template_original_fontsize": 0.0,
        "subtitle_keywords": None, "inner_padding": -1.0, "multi_language_current": "none",
        "source_from": "", "is_lyric_effect": False, "lyric_group_id": "",
        "is_batch_replace": False, "is_words_linear": False, "ssml_content": "",
        "subtitle_keywords_config": None, "sub_template_id": -1, "translate_original_text": "",
    }


def transition_material(duration=None):
    return {
        "id": uid(), "type": "transition", "name": TRANSITION["name"],
        "effect_id": TRANSITION["effect_id"], "resource_id": TRANSITION["effect_id"],
        "third_resource_id": TRANSITION["effect_id"], "source_platform": 1,
        "path": TRANSITION["path"], "duration": duration or TRANSITION["duration"], "is_overlap": True,
        "platform": "all", "category_id": "", "category_name": "", "request_id": "",
        "is_ai_transition": False, "video_path": "", "task_id": "",
    }


# ---- セグメント -------------------------------------------------------------

def keyframes(prop, points):
    """points: [(時間, 値), ...]。3点以上の動き（ポップして戻るなど）に使う"""
    return {
        "id": uid(), "material_id": "", "property_type": prop,
        "keyframe_list": [
            {"id": uid(), "curveType": "Line", "time_offset": int(t),
             "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0},
             "values": [v], "string_value": "", "graphID": ""}
            for t, v in points
        ],
    }


# 「〇選」バッジの登場：透明から現れつつ、少し大きくなりすぎてから元の大きさに戻る
BADGE_POP = {"from": 0.55, "over": 1.06, "t_over": 650_000, "t_end": 950_000, "t_fade": 550_000,
             "size_px": 310}  # きれいめ版のバッジの大きさ（画像の幅）


def keyframe(prop, dur, v0, v1):
    return {
        "id": uid(), "material_id": "", "property_type": prop,
        "keyframe_list": [
            {"id": uid(), "curveType": "Line", "time_offset": 0,
             "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0},
             "values": [v0], "string_value": "", "graphID": ""},
            {"id": uid(), "curveType": "Line", "time_offset": dur,
             "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0},
             "values": [v1], "string_value": "", "graphID": ""},
        ],
    }


def base_segment(material_id, start, dur, refs, track_attr, render_index, track_render_index):
    return {
        "id": uid(), "source_timerange": None, "target_timerange": tr(start, dur),
        "render_timerange": tr(0, 0), "desc": "", "state": 0, "speed": 1.0, "is_loop": False,
        "is_tone_modify": False, "reverse": False, "intensifies_audio": False, "cartoon": False,
        "volume": 1.0, "last_nonzero_volume": 1.0,
        "clip": {"scale": {"x": 1.0, "y": 1.0}, "rotation": 0.0, "transform": {"x": 0.0, "y": 0.0},
                 "flip": {"vertical": False, "horizontal": False}, "alpha": 1.0},
        "uniform_scale": {"on": True, "value": 1.0},
        "material_id": material_id, "extra_material_refs": refs, "render_index": render_index,
        "keyframe_refs": [], "enable_lut": False, "enable_adjust": False, "enable_hsl": False,
        "visible": True, "group_id": "", "enable_color_curves": True, "enable_hsl_curves": True,
        "track_render_index": track_render_index, "hdr_settings": None, "enable_color_wheels": True,
        "track_attribute": track_attr, "is_placeholder": False, "template_id": "",
        "enable_smart_color_adjust": False, "template_scene": "default", "common_keyframes": [],
        "caption_info": None,
        "responsive_layout": {"enable": False, "target_follow": "", "size_layout": 0,
                              "horizontal_pos_layout": 0, "vertical_pos_layout": 0},
        "enable_color_match_adjust": False, "enable_color_correct_adjust": False,
        "enable_adjust_mask": False, "raw_segment_id": "", "lyric_keyframes": None,
        "enable_video_mask": True, "digital_human_template_group_id": "",
        "color_correct_alg_result": "", "source": "segmentsourcenormal",
        "enable_mask_stroke": False, "enable_mask_shadow": False,
    }


class Draft:
    def __init__(self, base):
        self.d = base
        m = self.d["materials"]
        for k in list(m.keys()):
            if isinstance(m[k], list):
                m[k] = []
        self.d["tracks"] = []
        self.d["canvas_config"] = {"ratio": "9:16", "width": W, "height": H, "background": None}
        self.video_track = self._track("video")
        self.text_tracks = {}
        self.photo_cache = {}

    def _track(self, kind):
        t = {"id": uid(), "type": kind, "segments": [], "flag": 0, "attribute": 0,
             "name": "", "is_default_name": True}
        self.d["tracks"].append(t)
        return t

    def _add(self, key, item):
        self.d["materials"].setdefault(key, []).append(item)
        return item["id"]

    def _segment_extras(self):
        m = self.d["materials"]
        refs = [
            self._add("speeds", {"id": uid(), "type": "speed", "mode": 0, "speed": 1.0, "curve_speed": None}),
            self._add("canvases", {"id": uid(), "type": "canvas_color", "color": "", "blur": 0.0, "image": "",
                                   "album_image": "", "image_id": "", "image_name": "",
                                   "source_platform": 0, "team_id": ""}),
            self._add("material_animations", {"id": uid(), "type": "sticker_animation", "animations": [],
                                              "multi_language_current": "none"}),
            self._add("sound_channel_mappings", {"id": uid(), "type": "none", "audio_channel_mapping": 0,
                                                 "is_config_open": False}),
            self._add("vocal_separations", {"id": uid(), "type": "vocal_separation", "choice": 0,
                                            "removed_sounds": [], "time_range": None, "production_path": "",
                                            "final_algorithm": "", "enter_from": ""}),
        ]
        return refs

    def add_video(self, path, src_start, start, dur, with_transition, transition_duration=None, speed=1.0):
        """動画クリップの src_start から（dur×speed）ぶんを、タイムラインの start に dur の長さで置く。
        speed が1より大きいと早送り。元の音は消す"""
        if path not in self.photo_cache:
            w, h, total = video_info(path)
            mat = photo_material(path, w, h)
            mat.update({"type": "video", "duration": total, "has_audio": True})
            self.photo_cache[path] = (self._add("videos", mat), w, h)
        mat_id, w, h = self.photo_cache[path]
        refs = self._segment_extras()
        if with_transition:
            refs.append(self._add("transitions", transition_material(transition_duration)))
        seg = base_segment(mat_id, start, dur, refs, 0, 0, 0)
        seg["source_timerange"] = tr(src_start, int(dur * speed))
        seg["speed"] = speed
        for r in refs:  # 速度の設定（speedsマテリアル）も同じ値にする
            for sp in self.d["materials"]["speeds"]:
                if sp["id"] == r:
                    sp["speed"] = speed
        seg["volume"] = 0.0
        seg["enable_lut"] = seg["enable_adjust"] = True
        seg["hdr_settings"] = {"mode": 1, "intensity": 1.0, "nits": 1000}
        fill = max(W / w, H / h) / min(W / w, H / h)
        seg["clip"]["scale"] = {"x": fill, "y": fill}
        self.video_track["segments"].append(seg)

    def add_photo(self, path, start, dur, motion, with_transition, transition_duration=None):
        if path not in self.photo_cache:
            w, h = image_size(path)
            self.photo_cache[path] = (self._add("videos", photo_material(path, w, h)), w, h)
        mat_id, w, h = self.photo_cache[path]
        refs = self._segment_extras()
        if with_transition:
            refs.append(self._add("transitions", transition_material(transition_duration)))
        seg = base_segment(mat_id, start, dur, refs, 0, 0, 0)
        seg["source_timerange"] = tr(0, dur)
        seg["enable_lut"] = seg["enable_adjust"] = True
        seg["hdr_settings"] = {"mode": 1, "intensity": 1.0, "nits": 1000}
        # 写真を縦画面いっぱいに広げる倍率（CapCutは「全体が収まる大きさ」を1.0とする）
        fill = max(W / w, H / h) / min(W / w, H / h)
        seg["clip"]["scale"] = {"x": fill, "y": fill}
        if motion == "zoom":
            seg["common_keyframes"].append(keyframe("KFTypeScaleX", dur, fill, fill * 1.08))
        elif motion == "pan":
            seg["clip"]["scale"] = {"x": fill * 1.04, "y": fill * 1.04}
            seg["common_keyframes"].append(keyframe("KFTypePositionX", dur, 0.15, -0.15))
        elif motion == "soft":  # 文字の入った画面向けの、ごくゆっくりしたズーム
            seg["common_keyframes"].append(keyframe("KFTypeScaleX", dur, fill, fill * 1.03))
        self.video_track["segments"].append(seg)

    def add_overlay(self, path, start, dur, width_px, y, pop=False, anim=None, x=0.0, layer=0, keys=None):
        """写真の上に重ねる画像（バッジなど）。メインの映像トラックの上に置く。
        同時に重ねたい画像は layer を変えると、別のトラック（上の層）に置かれる。
        keys: [(種類, [(時間, 値), ...]), ...] で自由に動きを付ける（拡大の値は倍率）"""
        if not hasattr(self, "overlay_tracks"):
            self.overlay_tracks = {}
        if layer not in self.overlay_tracks:
            t = {"id": uid(), "type": "video", "segments": [], "flag": 0, "attribute": 0,
                 "name": "", "is_default_name": True}
            self.d["tracks"].insert(1 + len(self.overlay_tracks), t)  # 後から作った層ほど上に重なる
            self.overlay_tracks[layer] = t
        track = self.overlay_tracks[layer]
        n = list(self.overlay_tracks).index(layer) + 1
        w, h = image_size(path)
        mat_id = self._add("videos", photo_material(path, w, h))
        seg = base_segment(mat_id, start, dur, self._segment_extras(), 0, n, n)
        seg["source_timerange"] = tr(0, dur)
        # CapCutは画像を「画面に収まる大きさ」で置くので、それを基準に縮める
        fit_w = w * min(W / w, H / h)
        s = width_px / fit_w
        seg["clip"]["scale"] = {"x": s, "y": s}
        seg["clip"]["transform"] = {"x": x, "y": y}
        if keys:
            seg["common_keyframes"] = [
                keyframes(prop, [(tt, v * s if prop == "KFTypeScaleX" else v) for tt, v in pts]) for prop, pts in keys]
            track["segments"].append(seg)
            return
        if pop:
            p = BADGE_POP
            seg["common_keyframes"] = [
                keyframes("KFTypeScaleX", [(0, s * p["from"]), (p["t_over"], s * p["over"]), (p["t_end"], s)]),
                keyframes("KFTypeAlpha", [(0, 0.0), (p["t_fade"], 1.0)]),
            ]
        elif anim == "fade_up":
            # 少し下からふわっと上がってくる（カードなど）
            seg["common_keyframes"] = [
                keyframes("KFTypePositionY", [(0, y - 0.05), (450_000, y + 0.004), (600_000, y)]),
                keyframes("KFTypeAlpha", [(0, 0.0), (350_000, 1.0)]),
            ]
        elif anim == "fade_scale":
            # 少し小さい状態から、ふわっと広がって現れる（表紙の文字など）
            seg["common_keyframes"] = [
                keyframes("KFTypeScaleX", [(0, s * 0.94), (700_000, s)]),
                keyframes("KFTypeAlpha", [(0, 0.0), (500_000, 1.0)]),
            ]
        track["segments"].append(seg)

    def add_text(self, layer, text, style, start, dur):
        if layer not in self.text_tracks:
            self.text_tracks[layer] = self._track("text")
        track_index = list(self.text_tracks).index(layer) + 1
        st = STYLES[style]
        mat_id = self._add("texts", text_material(text, st))
        anim = self._add("material_animations", {"id": uid(), "type": "sticker_animation", "animations": [],
                                                 "multi_language_current": "none"})
        seg = base_segment(mat_id, start, dur, [anim], 0, 14000 + track_index, track_index)
        seg["clip"]["transform"] = {"x": 0.0, "y": st["y"]}
        self.text_tracks[layer]["segments"].append(seg)


def read_rows(csv_path):
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        # 写真が空欄でも、種類があれば有効な行（写真なしのエンディングなど）
        return [r for r in csv.DictReader(f) if (r.get("写真") or "").strip() or (r.get("種類") or "").strip()]


# ---- サムネ -----------------------------------------------------------------

THUMB_FONT = "C:/WINDOWS/Fonts/YuGothB.ttc"
THUMB_FONT_LIGHT = "C:/WINDOWS/Fonts/YuGothM.ttc"
# カバー・冒頭テロップのフォントの組（日本語, 英字）。作品集型は本編のテロップに合わせて明朝
THUMB_FONT_SETS = {
    "gothic": (THUMB_FONT, THUMB_FONT_LIGHT),
    "mincho": ("C:/WINDOWS/Fonts/yumindb.ttf", "C:/WINDOWS/Fonts/georgia.ttf"),
}
THUMB_LEFT = 72          # 左余白(px)
THUMB_TOP = 0.27         # 文字ブロックの上端（画面の高さに対する割合）
THUMB_KICKER = 30        # 一番上の英字（ROOM TOURなど）の文字サイズ(px)
THUMB_SMALL = 48         # 小さい行の文字サイズ(px)
THUMB_BIG = 104          # 大きい行の文字サイズ(px)
THUMB_TRACKING = 0.08    # 文字間隔（文字サイズに対する割合）
THUMB_SHADOW_BLUR = 4    # 文字の影のぼかし(px)。大きいほど影が広がる
THUMB_SHADOW_ALPHA = 0.6
THUMB_TOP_SHADE = 0.24   # 写真の上側にかける陰影の濃さ（下に向かって消える）
THUMB_BOTTOM_SHADE = 0.10  # 写真の下側にかける陰影の濃さ
THUMB_CONTRAST = 1.06

# 一番上の英字の見せ方と、そのときの文字サイズ
#   line: 文字間隔を広げた英字＋短い細線（ルームツアー型）
#   box : 濃いグレーの箱に白抜きの英字（アイデア型）
THUMB_KICKER_STYLES = {
    "line": dict(small=THUMB_SMALL, big=THUMB_BIG),
    "box": dict(small=44, big=84, font="C:/WINDOWS/Fonts/georgia.ttf", size=36,
                pad_x=22, pad_y=12, color=(60, 60, 60), alpha=0.85),
}


def make_thumbnail(photo, big, small, kicker, out_path, kicker_style="line", fonts="gothic"):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    img = ImageOps.fit(img, (W, H), Image.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(THUMB_CONTRAST)

    # 陰影：上から中ほどへ、下端から少し、ゆるやかに暗くする
    shade = Image.new("L", (1, H))
    for yy in range(H):
        top_part = max(0.0, 1 - yy / (H * 0.62)) ** 1.6 * THUMB_TOP_SHADE
        bottom_part = max(0.0, (yy - H * 0.75) / (H * 0.25)) ** 1.6 * THUMB_BOTTOM_SHADE
        shade.putpixel((0, yy), int(255 * max(top_part, bottom_part)))
    img.paste(Image.new("RGB", (W, H), (20, 16, 12)), (0, 0), shade.resize((W, H)))

    max_w = W - THUMB_LEFT * 2

    jp_font, en_font = THUMB_FONT_SETS[fonts]

    def font_fitting(text, size, path=jp_font, tracking=THUMB_TRACKING):
        # 1行に収まるまで文字を小さくする
        while True:
            font = ImageFont.truetype(path, size)
            width = sum(font.getlength(c) for c in text) + size * tracking * (len(text) - 1)
            if width <= max_w or size <= 24:
                return font, size
            size -= 4

    text_layer = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(text_layer)

    def put(text, font, size, y, tracking):
        x = THUMB_LEFT
        for c in text:
            draw.text((x, y), c, font=font, fill=255)
            x += font.getlength(c) + size * tracking

    ks = THUMB_KICKER_STYLES[kicker_style]
    y = int(H * THUMB_TOP)
    box = None
    if kicker and kicker_style == "box":
        # 箱は文字の影の対象外にしたいので、位置だけ決めて最後に描く
        k_font = ImageFont.truetype(ks["font"], ks["size"])
        l, t, r, b = k_font.getbbox(kicker)
        box = (THUMB_LEFT, y, THUMB_LEFT + (r - l) + ks["pad_x"] * 2, y + (b - t) + ks["pad_y"] * 2)
        y = box[3] + 30
    elif kicker:
        font, size = font_fitting(kicker.upper(), THUMB_KICKER, en_font, 0.4)
        put(kicker.upper(), font, size, y, 0.4)
        y += int(size * 1.6)
        # 英字の下に短い細線
        draw.rectangle((THUMB_LEFT + 2, y, THUMB_LEFT + 2 + 64, y + 2), fill=230)
        y += 34
    if small:
        font, size = font_fitting(small, ks["small"])
        put(small, font, size, y, THUMB_TRACKING)
        y += int(size * 1.55)
    font, size = font_fitting(big, ks["big"])
    put(big, font, size, y, THUMB_TRACKING)

    # アイデア型・きれいめ版（明朝＋箱の英字）は、本編と同じく文字の後ろに薄い影を敷く
    if fonts == "mincho" and kicker_style == "box":
        bbox = text_layer.getbbox()
        if bbox and IDEA2["block_shade"]:
            pad = IDEA2["shade_pad"]
            sh = _soft_shade((0, bbox[1] - pad, bbox[2] + pad * 3, bbox[3] + pad), IDEA2["thumb_shade"])
            img = Image.alpha_composite(img.convert("RGBA"), sh).convert("RGB")
        elif bbox:
            img = Image.alpha_composite(img.convert("RGBA"), _text_halo(text_layer, IDEA2["halo_big"])).convert("RGB")

    # 文字の影：輪郭のすぐ外にだけ落ちるよう、ぼかしは小さめ
    shadow = text_layer.filter(ImageFilter.GaussianBlur(THUMB_SHADOW_BLUR)).point(
        lambda v: int(v * THUMB_SHADOW_ALPHA))
    shadow = shadow.transform((W, H), Image.AFFINE, (1, 0, -2, 0, 1, -3))
    img.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), shadow)
    img.paste(Image.new("RGB", (W, H), (255, 255, 255)), (0, 0), text_layer)
    if box:
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rectangle(box, fill=int(255 * ks["alpha"]))
        img.paste(Image.new("RGB", (W, H), ks["color"]), (0, 0), mask)
        l, t, _, _ = k_font.getbbox(kicker)
        ImageDraw.Draw(img).text((box[0] + ks["pad_x"] - l, box[1] + ks["pad_y"] - t), kicker,
                                 font=k_font, fill=(255, 255, 255))
    img.save(out_path, quality=92)


def thumb_fonts(rows):
    """作品集型（シーン・表紙の行がある台本）は明朝、それ以外はゴシック"""
    kinds = {r["種類"].strip() for r in rows}
    return "mincho" if kinds & {"シーン", "表紙", "問いかけ", "見出し", "説明", "動画オープニング", "動画シーン"} else "gothic"


def video_frame(path, sec, out_path):
    """動画の sec 秒のコマを、画面に映る向きでJPGに書き出す（ffmpegは回転情報を自動で反映する）"""
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(sec), "-i", path, "-frames:v", "1", "-q:v", "2", out_path],
                   check=True)
    return out_path


def build_thumbnail(rows, photo_dir, out_path, video_dir=None):
    # アイデア型の台本なら、英字は箱のデザインにする
    style = "box" if any(r["種類"].strip() in ("アイデア", "見出し") for r in rows) else "line"
    fonts = thumb_fonts(rows)
    mincho = any(r["種類"].strip() == "明朝表紙" for r in rows)
    for r in rows:
        if r["種類"].strip() == "サムネ" and mincho:
            lead, big = _mincho_lead_big(r.get("テキスト"))
            n = sum(1 for x in rows if x["種類"].strip() == "明朝アイデア")
            make_mincho_thumbnail(os.path.join(photo_dir, r["写真"]), (r.get("見出し") or "").strip(), lead, big,
                                  (r.get("サブテキスト") or "").strip() or str(n), (r.get("補足") or "").strip(),
                                  out_path, MINCHO_REEL["pos"].get((r.get("位置") or "").strip(), 0.33))
            return True
        if r["種類"].strip() == "サムネ" and CLIENT:
            n = sum(1 for x in rows if x["種類"].strip() == "HUGアイデア")
            make_hug_thumbnail(os.path.join(photo_dir, r["写真"]), (r.get("見出し") or "").strip(),
                               (r.get("テキスト") or "").replace("／", "\n"),
                               (r.get("サブテキスト") or "").strip() or str(n), (r.get("補足") or "").strip(), out_path,
                               (r.get("位置") or "").strip())
            return True
        if r["種類"].strip() == "サムネ":
            photo = os.path.join(photo_dir, r["写真"])
            if is_video(r["写真"]):
                photo = video_frame(os.path.join(video_dir or photo_dir, r["写真"]), float(r.get("開始") or 0),
                                    os.path.join(os.path.dirname(out_path), "素材", "_generated", "thumb_frame.jpg"))
            make_thumbnail(photo,
                           (r.get("テキスト") or "").strip(), (r.get("サブテキスト") or "").strip(),
                           (r.get("見出し") or "").strip(), out_path, style, fonts)
            return True
    return False


# ---- 動画用に生成する画像（バッジ・エンディング背景） -------------------------

def make_badge(text, out_path, font=None, glow=False):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    font = font or FONT_GOTHIC_B

    size = 480
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    if glow:
        # きれいめ版：まわりにふんわり白い光、丸の内側に細い輪で奥行きを出す
        halo = Image.new("L", (size, size), 0)
        ImageDraw.Draw(halo).ellipse((22, 22, size - 22, size - 22), fill=150)
        img.paste((255, 255, 255, 255), (0, 0), halo.filter(ImageFilter.GaussianBlur(16)))
    # うっすら影を付けた白い丸
    shadow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(shadow).ellipse((40, 46, size - 40, size - 34), fill=70)
    img.paste((0, 0, 0, 255), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
    ImageDraw.Draw(img).ellipse((40, 40, size - 40, size - 40), fill=(255, 255, 255, 255))
    if glow:
        ImageDraw.Draw(img).ellipse((62, 62, size - 62, size - 62), outline=(176, 168, 156, 255), width=2)

    # 「4選」のように、数字を大きく、後ろの文字を小さく
    num = "".join(c for c in text if c.isdigit())
    rest = text[len(num):] if text.startswith(num) else text
    draw = ImageDraw.Draw(img)
    f_num = ImageFont.truetype(font, 170)
    f_rest = ImageFont.truetype(font, 86)
    w_num = f_num.getlength(num) if num else 0
    w_rest = f_rest.getlength(rest)
    x = (size - w_num - w_rest) / 2
    if num:
        draw.text((x, size / 2), num, font=f_num, fill=(51, 51, 51), anchor="lm")
    draw.text((x + w_num + 4, size / 2 + 30), rest, font=f_rest, fill=(51, 51, 51), anchor="lm")
    img.save(out_path)


def make_endcard(out_path):
    """左上が明るく右下が少し暗い、ざらっとしたグレーの無地背景"""
    from PIL import Image, ImageFilter

    small = Image.new("L", (W // 8, H // 8))
    for y in range(small.height):
        for x in range(small.width):
            v = 222 - 30 * (x / small.width + y / small.height) / 2
            small.putpixel((x, y), int(v))
    base = small.resize((W, H), Image.BICUBIC)
    noise = Image.effect_noise((W, H), 18).filter(ImageFilter.GaussianBlur(1.2))
    img = Image.blend(base, noise, 0.10).convert("RGB")
    img.save(out_path, quality=92)


# ---- 作品集型（オープニング／シーン／クレジット）の画像 -----------------------
# 明朝の帯やロゴの箱は見た目が細かいので、画像として作って写真の上に重ねる

FONT_MINCHO = "C:/WINDOWS/Fonts/yumindb.ttf"
FONT_SERIF = "C:/WINDOWS/Fonts/georgia.ttf"
SCENE = {"top": 0.20, "size": 38, "left": 60, "pad": 26, "min_w": 0.62,
         "band": (30, 30, 30), "band_alpha": 0.45}


def _font(path, size):
    from PIL import ImageFont
    return ImageFont.truetype(path, size)


def _spaced_width(font, text, tracking):
    return sum(font.getlength(c) for c in text) + font.size * tracking * (len(text) - 1)


def _draw_spaced(draw, xy, text, font, fill, tracking):
    x, y = xy
    for c in text:
        draw.text((x, y), c, font=font, fill=fill)
        x += font.getlength(c) + font.size * tracking


def _brand_card(brand, brand_sub):
    """白い箱にブランド名（ロゴの代わり）"""
    from PIL import Image, ImageDraw
    f_big, f_small = _font(FONT_SERIF, 64), _font(FONT_SERIF, 18)
    w_big = _spaced_width(f_big, brand, 0.35)
    w_small = _spaced_width(f_small, brand_sub, 0.3) if brand_sub else 0
    cw = int(max(w_big, w_small, W * 0.40) + 120)
    ch = 190 if brand_sub else 150
    card = Image.new("RGBA", (cw, ch), (255, 255, 255, 240))
    d = ImageDraw.Draw(card)
    _draw_spaced(d, ((cw - w_big) / 2, 36), brand, f_big, (60, 56, 50), 0.35)
    if brand_sub:
        _draw_spaced(d, ((cw - w_small) / 2, 128), brand_sub, f_small, (110, 104, 96), 0.3)
    return card


def _soft_text(img, xy, text, font, fill, tracking=0.0, shadow=0.45, anchor_center=False):
    """文字の輪郭のすぐ外だけに薄い影を付けて描く（画像の上に直接）"""
    from PIL import Image, ImageDraw, ImageFilter
    layer = Image.new("L", img.size, 0)
    x, y = xy
    if anchor_center:
        x -= _spaced_width(font, text, tracking) / 2
    _draw_spaced(ImageDraw.Draw(layer), (x, y), text, font, 255, tracking)
    if shadow:
        sh = layer.filter(ImageFilter.GaussianBlur(3)).point(lambda v: int(v * shadow))
        img.paste(Image.new("RGB", img.size, (0, 0, 0)), (0, 0), sh)
    img.paste(Image.new("RGB", img.size, fill), (0, 0), layer)


def make_opening_overlay(brand, brand_sub, catch, out_path):
    from PIL import Image
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if brand:
        card = _brand_card(brand, brand_sub)
        img.paste(card, ((W - card.width) // 2, int(H * 0.27)), card)
    if catch:
        from PIL import ImageDraw, ImageFilter
        f = _font(FONT_MINCHO, 44)
        mask = Image.new("L", (W, H), 0)
        x = (W - _spaced_width(f, catch, 0.12)) / 2
        _draw_spaced(ImageDraw.Draw(mask), (x, int(H * 0.27) + 230), catch, f, 255, 0.12)
        # 透明な画像の上に、薄い影→白文字の順に重ねる
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(3)).point(lambda v: int(v * 0.5)))
        text = Image.new("RGBA", (W, H), (255, 255, 255, 0))
        text.putalpha(mask)
        img = Image.alpha_composite(Image.alpha_composite(img, shadow), text)
    img.save(out_path)


def make_scene_caption(text, out_path):
    """左上の半透明の帯に、明朝で説明を置く"""
    from PIL import Image, ImageDraw
    f = _font(FONT_MINCHO, SCENE["size"])
    lines = text.split("\n")
    line_h = int(SCENE["size"] * 1.7)
    text_w = max(_spaced_width(f, ln, 0.1) for ln in lines)
    band_w = int(max(text_w + SCENE["left"] * 2, W * SCENE["min_w"]))
    top = int(H * SCENE["top"])
    band_h = line_h * len(lines) + SCENE["pad"] * 2 - int(SCENE["size"] * 0.5)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    band = Image.new("RGBA", (band_w, band_h), (*SCENE["band"], int(255 * SCENE["band_alpha"])))
    img.paste(band, (0, top), band)
    d = ImageDraw.Draw(img)
    y = top + SCENE["pad"]
    for ln in lines:
        _draw_spaced(d, (SCENE["left"], y), ln, f, (255, 255, 255, 255), 0.1)
        y += line_h
    img.save(out_path)


def make_marble(out_path):
    """明るい石目調の背景（大理石風）"""
    import math
    import random
    from PIL import Image, ImageFilter

    rnd = random.Random(7)  # 毎回同じ模様にする
    sw, sh = W // 3, H // 3
    # 大小のぼかしたノイズを重ねて「ゆらぎ」を作る
    turb = [Image.effect_noise((sw, sh), 70).filter(ImageFilter.GaussianBlur(r)) for r in (40, 14, 5)]
    t0, t1, t2 = (im.load() for im in turb)
    # 筋の濃さのムラ（濃いところと消えかけるところを作る）
    strength = Image.effect_noise((sw, sh), 80).filter(ImageFilter.GaussianBlur(30)).load()
    vein = Image.new("L", (sw, sh))
    px = vein.load()
    phase = rnd.random() * 6
    for y in range(sh):
        for x in range(sw):
            t = ((t0[x, y] - 128) * 3.2 + (t1[x, y] - 128) * 1.0 + (t2[x, y] - 128) * 0.25) / 128
            # 斜めに流れる縞を大きくゆがめ、山のところだけを細い筋として残す
            v = abs(math.sin((x * 0.45 + y * 0.9) / 60 + t * 4.5 + phase))
            k = min(1.0, max(0.0, (strength[x, y] - 100) / 70))
            px[x, y] = int(255 * (1 - v) ** 14 * (0.25 + 0.75 * k))
    vein = vein.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.2))
    # 雲のような、ごく薄いグレーのムラ
    cloud = Image.effect_noise((sw, sh), 90).filter(ImageFilter.GaussianBlur(45)).resize((W, H), Image.BICUBIC)
    base = Image.composite(Image.new("RGB", (W, H), (224, 220, 214)), Image.new("RGB", (W, H), (240, 237, 232)),
                           cloud.point(lambda v: int(max(0, v - 110) * 1.4)))
    img = Image.composite(Image.new("RGB", (W, H), (170, 162, 152)), base, vein.point(lambda v: int(v * 0.6)))
    # ごく薄いざらつき
    grain = Image.effect_noise((W, H), 8).convert("RGB")
    img = Image.blend(img, grain, 0.04)
    img.save(out_path, quality=92)


def make_credit(brand, brand_sub, role, name, out_path):
    from PIL import Image
    make_marble(out_path)
    img = Image.open(out_path).convert("RGB")
    top = int(H * 0.30)
    if brand:
        card = _brand_card(brand, brand_sub)
        img.paste(card, ((W - card.width) // 2, top), card)
        top += card.height + 60
    if role:
        _soft_text(img, (W / 2, top), role, _font(FONT_SERIF, 36), (80, 74, 66), 0.08,
                   shadow=0, anchor_center=True)
        top += 64
    if name:
        _soft_text(img, (W / 2, top), name, _font(FONT_SERIF, 50), (60, 56, 50), 0.06,
                   shadow=0, anchor_center=True)
    img.save(out_path, quality=92)


# ---- 表紙テロップ／CTA（写真の上に重ねる画像） --------------------------------

CTA = {"top": 0.60, "shade": 0.72, "main": 40, "company": 44, "sub": 26}
TITLE_SHADE = 0.0  # 冒頭テロップの後ろ（写真の上側）を暗くする濃さ（0で暗くしない）


def _rgba_text(mask, shadow_blur=4, shadow_alpha=0.6, offset=(2, 3)):
    """文字の形（L画像）から、薄い影つきの白文字の透明画像を作る"""
    from PIL import Image, ImageFilter
    shadow = mask.filter(ImageFilter.GaussianBlur(shadow_blur)).point(lambda v: int(v * shadow_alpha))
    shadow = shadow.transform(mask.size, Image.AFFINE, (1, 0, -offset[0], 0, 1, -offset[1]))
    img = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    sh.putalpha(shadow)
    tx = Image.new("RGBA", mask.size, (255, 255, 255, 0))
    tx.putalpha(mask)
    return Image.alpha_composite(Image.alpha_composite(img, sh), tx)


def make_title_overlay(kicker, small, big, out_path, fonts="gothic"):
    """カバーと同じ見た目のテロップ（英字＋細線、小さい行、大きい行）を、動画の冒頭用に作る"""
    from PIL import Image, ImageDraw
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    max_w = W - THUMB_LEFT * 2

    jp_font, en_font = THUMB_FONT_SETS[fonts]

    def fit(text, size, path=jp_font, tracking=THUMB_TRACKING):
        while _spaced_width(_font(path, size), text, tracking) > max_w and size > 24:
            size -= 4
        return _font(path, size)

    y = int(H * THUMB_TOP)
    if kicker:
        f = fit(kicker.upper(), THUMB_KICKER, en_font, 0.4)
        _draw_spaced(d, (THUMB_LEFT, y), kicker.upper(), f, 255, 0.4)
        y += int(f.size * 1.6)
        d.rectangle((THUMB_LEFT + 2, y, THUMB_LEFT + 66, y + 2), fill=230)
        y += 34
    if small:
        f = fit(small, THUMB_SMALL)
        _draw_spaced(d, (THUMB_LEFT, y), small, f, 255, THUMB_TRACKING)
        y += int(f.size * 1.55)
    f = fit(big, THUMB_BIG)
    _draw_spaced(d, (THUMB_LEFT, y), big, f, 255, THUMB_TRACKING)

    # カバーと同じく、上から中ほどへゆるやかに暗くして、明るい空の上でも読めるようにする
    shade = Image.new("L", (1, H))
    for yy in range(H):
        shade.putpixel((0, yy), int(255 * max(0.0, 1 - yy / (H * 0.62)) ** 1.6 * TITLE_SHADE))
    dark = Image.new("RGBA", (W, H), (20, 16, 12, 255))
    dark.putalpha(shade.resize((W, H)))
    Image.alpha_composite(dark, _rgba_text(mask)).save(out_path)


# CTAのフォントの組（説明・企業名, 小さな一文）。カバーと同じく型に合わせる
CTA_FONT_SETS = {
    "gothic": ("C:/WINDOWS/Fonts/YuGothB.ttc", "C:/WINDOWS/Fonts/YuGothM.ttc"),
    "mincho": ("C:/WINDOWS/Fonts/yumindb.ttf", "C:/WINDOWS/Fonts/YuGothM.ttc"),
}


def make_cta_overlay(company, main, sub, out_path, fonts="mincho"):
    """最後のカット用：下からの暗いグラデーションの上に、CTAの文・細線・企業名・小さな一文"""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # 下側だけ、ゆるやかに暗くして文字を読みやすくする
    shade = Image.new("L", (1, H))
    start = int(H * (CTA["top"] - 0.22))
    for yy in range(H):
        k = max(0.0, (yy - start) / (H - start))
        shade.putpixel((0, yy), int(255 * CTA["shade"] * min(1.0, k * 2.2) ** 1.1))
    dark = Image.new("RGBA", (W, H), (12, 10, 8, 255))
    dark.putalpha(shade.resize((W, H)))
    img = Image.alpha_composite(img, dark)

    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    y = int(H * CTA["top"])
    main_font, sub_font = CTA_FONT_SETS[fonts]
    f_main = _font(main_font, CTA["main"])
    for line in main.split("\n"):
        if line:
            _draw_spaced(d, ((W - _spaced_width(f_main, line, 0.1)) / 2, y), line, f_main, 255, 0.1)
        y += int(CTA["main"] * 1.7)
    if company:
        y += 18
        d.rectangle((W / 2 - 34, y, W / 2 + 34, y + 2), fill=220)
        y += 42
        f_co = _font(main_font, CTA["company"])
        _draw_spaced(d, ((W - _spaced_width(f_co, company, 0.2)) / 2, y), company, f_co, 255, 0.2)
        y += int(CTA["company"] * 1.8)
    if sub:
        f_sub = _font(sub_font, CTA["sub"])
        _draw_spaced(d, ((W - _spaced_width(f_sub, sub, 0.12)) / 2, y), sub, f_sub, 235, 0.12)
    Image.alpha_composite(img, _rgba_text(mask, 3, 0.5, (1, 2))).save(out_path)


ENDCTA = {"top": 0.26, "main": 46, "logo": 230, "company": 46, "sub": 34, "account": 28,
          "color": (58, 58, 58), "sub_color": (90, 90, 90),
          "photo_blur": 8, "photo_veil": 0.68}  # 背景を写真にするときのぼかしと、白く薄める濃さ


def make_endcard_cta(main, company, sub, out_path, bg_photo=None):
    """アイデア型の最後：グレーの無地背景に、お礼・ロゴの丸（仮）・企業名・CTAの文・アカウント"""
    from PIL import Image, ImageDraw, ImageFilter
    if bg_photo:
        # 写真をぼかして白っぽく薄め、濃い文字が読める背景にする
        from PIL import ImageOps
        img = ImageOps.fit(ImageOps.exif_transpose(Image.open(bg_photo)).convert("RGB"), (W, H), Image.LANCZOS)
        img = img.filter(ImageFilter.GaussianBlur(ENDCTA["photo_blur"]))
        img = Image.blend(img, Image.new("RGB", (W, H), (246, 244, 240)), ENDCTA["photo_veil"])
    else:
        make_endcard(out_path)
        img = Image.open(out_path).convert("RGB")
    d = ImageDraw.Draw(img)
    f_main, f_co = _font(FONT_GOTHIC_B, ENDCTA["main"]), _font(FONT_GOTHIC_B, ENDCTA["company"])
    f_sub, f_acc = _font(FONT_GOTHIC_B, ENDCTA["sub"]), _font(THUMB_FONT_LIGHT, ENDCTA["account"])

    def center(text, font, y, fill, tracking):
        _draw_spaced(d, ((W - _spaced_width(font, text, tracking)) / 2, y), text, font, fill, tracking)

    y = int(H * ENDCTA["top"])
    for line in main.split("\n"):
        center(line, f_main, y, ENDCTA["color"], 0.06)
        y += int(ENDCTA["main"] * 1.6)
    # ロゴの丸（仮）。本物のロゴに差し替える前提で、うっすら影を付けた白い丸に「LOGO」
    y += 50
    r = ENDCTA["logo"] // 2
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).ellipse((W / 2 - r, y + 6, W / 2 + r, y + 2 * r + 6), fill=60)
    img.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img)
    d.ellipse((W / 2 - r, y, W / 2 + r, y + 2 * r), fill=(255, 255, 255))
    f_logo = _font(FONT_SERIF, 34)
    center("LOGO", f_logo, y + r - 22, (190, 186, 180), 0.3)
    y += 2 * r + 46
    if company:
        center(company, f_co, y, ENDCTA["color"], 0.12)
        y += int(ENDCTA["company"] * 1.7)
    d.rectangle((W / 2 - 34, y, W / 2 + 34, y + 2), fill=(150, 146, 140))
    y += 40
    for line in sub.split("\n"):
        if not line:
            continue
        if line.startswith("@"):
            y += 10
            center(line, f_acc, y, ENDCTA["sub_color"], 0.08)
            y += int(ENDCTA["account"] * 1.7)
        else:
            center(line, f_sub, y, ENDCTA["sub_color"], 0.06)
            y += int(ENDCTA["sub"] * 1.6)
    img.save(out_path, quality=92)


# ---- アイデア型・きれいめ版（スライドショー型④） ----------------------------
# 文字は明朝。つかみは中央に問いかけ＋見出し＋〇選、アイデアは「見出し→説明」の2カットで見せる

IDEA2 = {"left": 64, "top": 0.20, "label": 26, "title": 40, "desc": 36,
         "label_bg": (60, 60, 60), "label_alpha": 0.55, "hook_small": 40, "hook_big": 76,
         "shade": 0.26,  # 明るい写真でも読めるよう、文字の後ろに敷く影の濃さ
         "thumb_shade": 0.36,  # カバーは文字が大きく背景もにぎやかなので少し濃いめ
         "shade_blur": 22, "shade_pad": 18,  # 影のぼかしと、文字からはみ出す幅（小さいほど文字の近くだけ）
         "block_shade": False,  # True で文字のかたまりの後ろに四角い影を敷く。False なら文字の形に沿った影だけ
         "halo": 0.32, "halo_grow": 5, "halo_blur": 7,  # 文字の形に沿った影の濃さ・太らせ幅・ぼかし
         "halo_big": 0.28}  # 冒頭の見出しやカバーの大きい文字は、影が強いと威圧的なので薄め


def _text_halo(mask, alpha=None):
    """文字の形を少し太らせてぼかした、文字の裏だけに付く影（透明画像）"""
    from PIL import Image, ImageFilter
    a = IDEA2["halo"] if alpha is None else alpha
    halo = mask.filter(ImageFilter.MaxFilter(IDEA2["halo_grow"] * 2 + 1))
    halo = halo.filter(ImageFilter.GaussianBlur(IDEA2["halo_blur"])).point(lambda v: int(v * a))
    layer = Image.new("RGBA", mask.size, (10, 8, 6, 0))
    layer.putalpha(halo)
    return layer


def _soft_shade(box, alpha, fade_right=True):
    """box の範囲に、ふちをぼかした暗い影（右へ行くほど薄く）を作る"""
    from PIL import Image, ImageDraw, ImageFilter
    x0, y0, x1, y1 = box
    m = Image.new("L", (W, H), 0)
    px = ImageDraw.Draw(m)
    for x in range(int(x0), int(x1)):
        k = 1 - (x - x0) / max(1, x1 - x0) if fade_right else 1
        px.line((x, y0, x, y1), fill=int(255 * alpha * (0.35 + 0.65 * k)))
    m = m.filter(ImageFilter.GaussianBlur(IDEA2["shade_blur"]))
    shade = Image.new("RGBA", (W, H), (14, 12, 10, 255))
    shade.putalpha(m)
    return shade


def _white_text_layer(draw_fn, halo=None):
    """draw_fn(ImageDraw) で白文字の形を描き、薄い影つきの透明画像にして返す"""
    from PIL import Image, ImageDraw
    mask = Image.new("L", (W, H), 0)
    draw_fn(ImageDraw.Draw(mask))
    if halo is not None:  # 大きい文字は、輪郭の影も控えめにする
        return Image.alpha_composite(_text_halo(mask, halo), _rgba_text(mask, 3, 0.35, (1, 2)))
    return Image.alpha_composite(_text_halo(mask), _rgba_text(mask, 3, 0.4, (1, 2)))


def make_hook2_overlay(small, big, out_path):
    """中央に小さい問いかけと大きい見出し（明朝）"""
    f_small, f_big = _font(FONT_MINCHO, IDEA2["hook_small"]), _font(FONT_MINCHO, IDEA2["hook_big"])

    def draw(d):
        y = int(H * 0.27)
        if small:
            tw = _spaced_width(f_small, small, 0.12)
            _draw_spaced(d, ((W - tw) / 2, y), small, f_small, 255, 0.12)
            # 問いかけの両側に短い斜線（参考動画の「＼ ／」の代わり）
            d.line(((W - tw) / 2 - 46, y + 4, (W - tw) / 2 - 22, y + 36), fill=255, width=3)
            d.line(((W + tw) / 2 + 22, y + 36, (W + tw) / 2 + 46, y + 4), fill=255, width=3)
            y += int(IDEA2["hook_small"] * 2.0)
        for line in big.split("\n"):
            _draw_spaced(d, ((W - _spaced_width(f_big, line, 0.1)) / 2, y), line, f_big, 255, 0.1)
            y += int(IDEA2["hook_big"] * 1.45)
    n_big = len(big.split("\n"))
    top = int(H * 0.27) - 50
    bottom = top + 50 + (int(IDEA2["hook_small"] * 2.0) if small else 0) + int(IDEA2["hook_big"] * 1.45) * n_big + 30
    widest = max([_spaced_width(f_big, ln, 0.1) for ln in big.split("\n")]
                 + ([_spaced_width(f_small, small, 0.12) + 100] if small else []))
    pad = IDEA2["shade_pad"]
    shade = _soft_shade(((W - widest) / 2 - pad, top + 30, (W + widest) / 2 + pad, bottom - 10),
                        IDEA2["shade"] if IDEA2["block_shade"] else 0, fade_right=False)
    from PIL import Image
    Image.alpha_composite(shade, _white_text_layer(draw, IDEA2["halo_big"])).save(out_path)


def make_idea_caption(label, text, size, out_path):
    """左上に「idea N」の小さな箱、その下に明朝の文（見出しは1行、説明は2〜3行）"""
    from PIL import Image, ImageDraw
    f_label, f_text = _font(FONT_SERIF, IDEA2["label"]), _font(FONT_MINCHO, size)
    x, y = IDEA2["left"], int(H * IDEA2["top"])
    lines = text.split("\n")
    text_w = max(_spaced_width(f_text, ln, 0.1) for ln in lines)
    block_h = IDEA2["label"] + 48 + int(size * 1.7) * len(lines)
    pad = IDEA2["shade_pad"]
    img = _soft_shade((0, y - pad, x + text_w + pad * 3, y + block_h + pad),
                      IDEA2["shade"] if IDEA2["block_shade"] else 0)
    lw = _spaced_width(f_label, label, 0.1)
    box = Image.new("RGBA", (int(lw + 32), IDEA2["label"] + 22), (*IDEA2["label_bg"], int(255 * IDEA2["label_alpha"])))
    img.paste(box, (x, y), box)
    ImageDraw.Draw(img)
    label_y = y
    y += IDEA2["label"] + 22 + 26

    def draw(d):
        _draw_spaced(d, (x + 16, label_y + 8), label, f_label, 255, 0.1)
        yy = y
        for line in text.split("\n"):
            _draw_spaced(d, (x, yy), line, f_text, 255, 0.1)
            yy += int(size * 1.7)
    Image.alpha_composite(img, _white_text_layer(draw)).save(out_path)


def make_save_cta(company, thanks, sub, photos, out_path):
    """最後：グレーの背景に、企業名（ロゴの代わり）・お礼・写真4枚・投稿内容・保存の呼びかけ"""
    from PIL import Image, ImageDraw, ImageOps
    make_endcard(out_path)
    img = Image.open(out_path).convert("RGB")
    d = ImageDraw.Draw(img)
    dark, mid = (52, 52, 52), (80, 80, 80)

    def center(text, font, y, fill, tracking=0.08):
        _draw_spaced(d, ((W - _spaced_width(font, text, tracking)) / 2, y), text, font, fill, tracking)

    y = 150
    if company:
        center(company, _font(FONT_MINCHO, 52), y, dark, 0.15)
        y += 110
    if thanks:
        center(thanks.replace("\n", ""), _font(FONT_MINCHO, 34), y, dark)
        y += 80
    # 写真は2段×2枚。段ごとに左右へずらして、参考動画のような重なりのある並びにする
    cw, ch = 560, 380
    spots = [(70, y), (450, y + 40), (70, y + 470), (450, y + 510)]
    for (px, py), p in zip(spots, photos[:4]):
        im = ImageOps.fit(ImageOps.exif_transpose(Image.open(p)).convert("RGB"), (cw, ch), Image.LANCZOS)
        img.paste(im, (px, py))
    y += 470 + ch + 70
    if sub:
        for line in sub.split("\n"):
            center(line, _font(FONT_MINCHO, 34), y, dark)
            y += 56
    # 保存の呼びかけ：左に「↓ 公式サイト・他の投稿を見る」、右に栞の形と「気になった投稿を保存」
    y += 40
    f = _font(FONT_MINCHO, 28)
    lx, rx = 170, 600
    d.line((lx, y, lx, y + 60), fill=mid, width=3)
    d.line((lx - 12, y + 48, lx, y + 60), fill=mid, width=3)
    d.line((lx + 12, y + 48, lx, y + 60), fill=mid, width=3)
    _draw_spaced(d, (lx + 30, y), "公式サイト", f, mid, 0.06)
    _draw_spaced(d, (lx + 30, y + 40), "他の投稿を見る", f, mid, 0.06)
    d.polygon([(rx, y), (rx + 34, y), (rx + 34, y + 54), (rx + 17, y + 40), (rx, y + 54)], outline=mid, width=3)
    _draw_spaced(d, (rx + 54, y), "気になった", f, mid, 0.06)
    _draw_spaced(d, (rx + 54, y + 40), "投稿を保存", f, mid, 0.06)
    img.save(out_path, quality=92)


# ---- 動画ルームツアー型 --------------------------------------------------------
# 歩きながら撮った動画を部屋ごとに切ってつなぎ、上部中央に細めの白文字で説明を入れる

MOVIE = {"font": "C:/WINDOWS/Fonts/YuGothM.ttc", "caption": 46, "caption_y": 0.16, "tracking": 0.14,
         "title": 48, "title_y": 0.31, "badge": 34, "badge_y": 0.42, "halo": 0.38,
         "label": 30}  # 各場面の英語の空間名


def _centered_lines(d, lines, font, y, tracking, line_h):
    for line in lines:
        _draw_spaced(d, ((W - _spaced_width(font, line, tracking)) / 2, y), line, font, 255, tracking)
        y += line_h
    return y


def make_movie_caption(text, out_path, label=""):
    """画面上部の中央に、英語の空間名（細い線ではさむ）と、1〜2行の説明"""
    from PIL import Image, ImageDraw
    f = _font(MOVIE["font"], MOVIE["caption"])
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    y = int(H * MOVIE["caption_y"])
    if label:
        fl = _font(FONT_SERIF, MOVIE["label"])
        lw = _spaced_width(fl, label.upper(), 0.35)
        _draw_spaced(d, ((W - lw) / 2, y), label.upper(), fl, 255, 0.35)
        mid = y + MOVIE["label"] * 0.62
        gap, line = 26, 46
        d.line(((W - lw) / 2 - gap - line, mid, (W - lw) / 2 - gap, mid), fill=230, width=2)
        d.line(((W + lw) / 2 + gap, mid, (W + lw) / 2 + gap + line, mid), fill=230, width=2)
        y += int(MOVIE["label"] * 2.3)
    if text:
        _centered_lines(d, text.split("\n"), f, y, MOVIE["tracking"], int(MOVIE["caption"] * 1.7))
    Image.alpha_composite(_text_halo(mask, MOVIE["halo"]), _rgba_text(mask, 3, 0.35, (1, 2))).save(out_path)


def make_movie_opening(title, badge, out_path):
    """2行のタイトルと、細い枠で囲んだ「ROOM TOUR」"""
    from PIL import Image, ImageDraw
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    _centered_lines(d, title.split("\n"), _font(MOVIE["font"], MOVIE["title"]), int(H * MOVIE["title_y"]),
                    MOVIE["tracking"], int(MOVIE["title"] * 1.7))
    if badge:
        f = _font(FONT_SERIF, MOVIE["badge"])
        bw = _spaced_width(f, badge, 0.25)
        y = int(H * MOVIE["badge_y"])
        _draw_spaced(d, ((W - bw) / 2, y), badge, f, 255, 0.25)
        d.rectangle(((W - bw) / 2 - 44, y - 22, (W + bw) / 2 + 44, y + MOVIE["badge"] + 26), outline=235, width=2)
    Image.alpha_composite(_text_halo(mask, MOVIE["halo"]), _rgba_text(mask, 3, 0.35, (1, 2))).save(out_path)


def make_movie_ending(lines, out_path):
    """紙のような白い背景に、会社名・物件情報・ハッシュタグを中央にそろえて並べる（空行で段落を分ける）"""
    from PIL import Image, ImageDraw, ImageFilter
    paper = Image.effect_noise((W // 2, H // 2), 26).filter(ImageFilter.GaussianBlur(2.2)).resize((W, H), Image.BICUBIC)
    img = Image.blend(Image.new("L", (W, H), 236), paper, 0.10).convert("RGB")
    d = ImageDraw.Draw(img)
    f_big, f = _font(MOVIE["font"], 46), _font(MOVIE["font"], 34)
    y = int(H * 0.30)
    for k, line in enumerate(lines):
        if not line:
            y += 50
            continue
        font = f_big if k == 0 else f
        _draw_spaced(d, ((W - _spaced_width(font, line, 0.14)) / 2, y), line, font, (70, 70, 70), 0.14)
        y += int(font.size * 1.9)
    img.save(out_path, quality=92)


# ---- クライアント専用の型：HUGKUMI ------------------------------------------
# clients/<名前>/client.json にロゴ・色・アカウント・CTAの文言をまとめ、--client <名前> で読み込む

CLIENT_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clients")
CLIENT = None


def load_client(name):
    folder = os.path.join(CLIENT_ROOT, name)
    with open(os.path.join(folder, "client.json"), encoding="utf-8") as f:
        c = json.load(f)
    c["logo_path"] = os.path.join(folder, c["logo"])
    c["_key"] = name
    return c


def _client_logo(width):
    """白い背景を抜いたロゴを、指定の幅にして返す"""
    from PIL import Image
    logo = Image.open(CLIENT["logo_path"]).convert("RGBA")
    px = logo.load()
    for y in range(logo.height):
        for x in range(logo.width):
            r, g, b, a = px[x, y]
            m = min(r, g, b)
            if m > 200:  # 白に近いほど透明に（ふちをなめらかにする）
                px[x, y] = (r, g, b, int(a * max(0, 255 - m) / 55))
    h = int(logo.height * width / logo.width)
    return logo.resize((width, h), Image.LANCZOS)


def _rounded(img, box, radius, fill):
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius, fill=fill)
    return Image.alpha_composite(img, layer)


def _logo_plate(img, width=360, x=56, y=64):
    """左上に、背景を抜いたロゴ。明るい写真でも読めるよう、ロゴの形に沿って白くごく薄く光らせる"""
    from PIL import Image, ImageFilter
    logo = _client_logo(width)
    glow = logo.getchannel("A").filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    glow = glow.point(lambda v: int(v * 0.6))
    halo = Image.new("RGBA", logo.size, (255, 255, 255, 0))
    halo.putalpha(glow)
    img.alpha_composite(halo, (x, y))
    img.alpha_composite(logo, (x, y))
    return img


def _wrap_draw(d, text, font, x, y, fill, line_h, tracking=0.04):
    for line in text.split("\n"):
        _draw_spaced(d, (x, y), line, font, fill, tracking)
        y += line_h
    return y


FONT_NOTO = "C:/WINDOWS/Fonts/NotoSansJP-VF.ttf"


def _heavy(size, weight=900):
    """Noto Sans JP の太さを指定して読み込む（900＝Black）"""
    from PIL import ImageFont
    f = ImageFont.truetype(FONT_NOTO, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


# 表紙の文字の裏の白い光（濃さ・太らせ幅・ぼかし）
HUG_COVER = {"glow": 0.7, "glow_grow": 5, "glow_blur": 9, "title": 112, "num": 190, "sen": 96, "center_y": 0.47,
             "thumb_center_y": 0.31}  # サムネは写真の主役（キッチン）を隠さないよう、天井側に寄せる


def make_hug_cover(chip, title, num, sub, out_path, logo=False, center_y=None):
    """表紙：画面のほぼ中央に、英字チップ・太く大きいタイトル・緑の〇選。文字のまわりだけ白く光らせて読ませる"""
    from PIL import Image, ImageDraw, ImageFilter
    c = CLIENT
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f_chip, f_title = _font(FONT_GOTHIC_B, 32), _heavy(HUG_COVER["title"])
    f_num, f_sen = _heavy(HUG_COVER["num"]), _heavy(HUG_COVER["sen"])
    f_sub = _heavy(36, 700)
    lines = title.split("\n")
    line_h = int(HUG_COVER["title"] * 1.32)
    block_h = (100 if chip else 0) + line_h * len(lines) + 40 + (60 if sub else 0)
    y = int(H * (center_y or HUG_COVER["center_y"]) - block_h / 2)
    if chip:
        cw = _spaced_width(f_chip, chip, 0.18)
        x = (W - cw - 48) / 2
        img = _rounded(img, (x, y, x + cw + 48, y + 62), 31, (*c["green"], 255))
        d = ImageDraw.Draw(img)
        _draw_spaced(d, (x + 24, y + 13), chip, f_chip, (255, 255, 255), 0.18)
        y += 100
    for k, line in enumerate(lines):
        last = k == len(lines) - 1 and num
        lw = _spaced_width(f_title, line, 0.02)
        extra = (16 + f_num.getlength(num) + 4 + f_sen.getlength("選")) if last else 0
        x = (W - lw - extra) / 2
        base_y = y + int(HUG_COVER["title"] * 1.05)
        d.text((x, base_y), line, font=f_title, fill=(*c["ink"], 255), anchor="ls")
        if last:
            # 最後の行の後ろに、緑の大きな数字と「選」
            nx = x + f_title.getlength(line) + 16
            d.text((nx, base_y + 10), num, font=f_num, fill=(*c["green"], 255), anchor="ls")
            d.text((nx + f_num.getlength(num) + 4, base_y + 4), "選", font=f_sen, fill=(*c["green"], 255), anchor="ls")
        y += line_h
    if sub:
        sw = _spaced_width(f_sub, sub, 0.08)
        _draw_spaced(d, ((W - sw) / 2, y + 30), sub, f_sub, (*c["sub"], 255), 0.08)
    # 文字の形を少し太らせてぼかした、白い光を文字の裏にだけ敷く
    glow = img.getchannel("A").filter(ImageFilter.MaxFilter(HUG_COVER["glow_grow"] * 2 + 1))
    glow = glow.filter(ImageFilter.GaussianBlur(HUG_COVER["glow_blur"])).point(lambda v: int(v * HUG_COVER["glow"]))
    base = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    base.putalpha(glow)
    img = Image.alpha_composite(base, img)
    if logo:  # 左上のロゴはサムネだけ（動画の表紙には出さない）
        img = _logo_plate(img)
    img.save(out_path)


def busy_side(photo):
    """写真の上側と下側のどちらが空いているか（模様や物が少ないか）を調べ、カードを置く側を返す。
    縦画面に合わせて切り抜いた状態で、上（天井側）と下（床側）の帯の細かさを比べる"""
    from PIL import Image, ImageFilter, ImageOps, ImageStat
    im = ImageOps.fit(ImageOps.exif_transpose(Image.open(photo)).convert("L"), (W // 4, H // 4))
    edges = im.filter(ImageFilter.FIND_EDGES)
    h = edges.height
    top = ImageStat.Stat(edges.crop((0, int(h * 0.06), edges.width, int(h * 0.36)))).mean[0]
    bottom = ImageStat.Stat(edges.crop((0, int(h * 0.62), edges.width, int(h * 0.92)))).mean[0]
    return "上" if top <= bottom else "下"


def make_hug_idea(no, company, title, desc, out_path, pos="下"):
    """各アイデア：左上に小さいロゴ、下に白い角丸カード（緑の番号・工務店名・タイトル・説明）"""
    from PIL import Image, ImageDraw
    c = CLIENT
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # ロゴはサムネと最後だけに出す
    f_title, f_desc, f_co = _font(FONT_GOTHIC_B, 46), _font(THUMB_FONT_LIGHT, 32), _font(FONT_GOTHIC_B, 26)
    t_lines, d_lines = title.split("\n"), [ln for ln in desc.split("\n") if ln]
    card_h = 70 + 50 + len(t_lines) * 66 + (20 + len(d_lines) * 50 if d_lines else 0) + 40
    x0, x1 = 56, W - 56
    if pos == "上":  # 写真の主役が下にあるときは、天井側に置く
        y0 = 150
        y1 = y0 + card_h
    else:
        y1 = 1690
        y0 = y1 - card_h
    # うっすら影
    from PIL import ImageFilter
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 10, x1, y1 + 10), 34, fill=(0, 0, 0, 50))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(14)))
    img = _rounded(img, (x0, y0, x1, y1), 34, (255, 255, 255, 240))
    d = ImageDraw.Draw(img)
    # 番号（緑の丸に白い数字）と工務店名
    cx, cy, r = x0 + 70, y0 + 66, 38
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*c["green"], 255))
    d.text((cx, cy + 2), f"{no:02d}", font=_font(FONT_SERIF, 34), fill=(255, 255, 255), anchor="mm")
    if company:
        d.text((cx + r + 22, cy), company, font=f_co, fill=(*c["sub"], 255), anchor="lm")
    y = y0 + 132
    y = _wrap_draw(d, title, f_title, x0 + 44, y, (*c["ink"], 255), 66, 0.03)
    if d_lines:
        d.line((x0 + 44, y + 6, x0 + 44 + 60, y + 6), fill=(*c["green"], 255), width=4)
        _wrap_draw(d, "\n".join(d_lines), f_desc, x0 + 44, y + 28, (*c["sub"], 255), 50, 0.03)
    img.save(out_path)


def _layer_pos(cx, cy):
    """画面上の中心座標(px)を、CapCutの位置（中央が0、右と上が+1）に直す"""
    return (cx - W / 2) / (W / 2), -(cy - H / 2) / (H / 2)


def make_hug_cta(bg_photo, prefix):
    """最後：写真をぼかして白く薄めた背景に、ロゴ・資料請求への誘導・アカウントのボタン・保存の呼びかけ。
    動きを付けるため、部品ごとに切り抜いた画像にして返す"""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    c = CLIENT
    if bg_photo:
        bg = ImageOps.fit(ImageOps.exif_transpose(Image.open(bg_photo)).convert("RGB"), (W, H), Image.LANCZOS)
        bg = Image.blend(bg.filter(ImageFilter.GaussianBlur(10)), Image.new("RGB", (W, H), (250, 250, 247)), 0.78)
    else:
        bg = Image.new("RGB", (W, H), (250, 250, 247))
    bg_path = prefix + "_bg.jpg"
    bg.save(bg_path, quality=92)
    layers = []

    def save_layer(img, name):
        """全画面の透明画像から、描いた部分だけを切り抜いて保存する"""
        box = img.getbbox()
        pad = 24
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad))
        path = f"{prefix}_{name}.png"
        img.crop(box).save(path)
        layers.append((path, box[2] - box[0], (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, name))

    def blank():
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))

    def center(d, text, font, y, fill, tracking=0.04):
        _draw_spaced(d, ((W - _spaced_width(font, text, tracking)) / 2, y), text, font, fill, tracking)

    logo = _client_logo(560)
    img = blank()
    img.alpha_composite(logo, ((W - logo.width) // 2, 330))
    save_layer(img, "logo")

    y = 330 + logo.height + 130
    img = blank()
    d = ImageDraw.Draw(img)
    center(d, c["cta_lead"], _font(FONT_GOTHIC_B, 36), y, (*c["sub"], 255))
    y += 84
    f_big = _font(FONT_GOTHIC_B, 74)
    for k, line in enumerate(c["cta_main"]):
        center(d, line, f_big, y, (*(c["green"] if k == 0 else c["ink"]), 255), 0.02)
        y += 104
    save_layer(img, "main")

    y += 20
    img = blank()
    d = ImageDraw.Draw(img)
    center(d, c["cta_note"], _font(THUMB_FONT_LIGHT, 34), y, (*c["sub"], 255))
    save_layer(img, "note")

    # 緑のボタン：カメラのアイコン＋アカウント名（うっすら影つき）
    y += 100
    f_acc = _font(FONT_GOTHIC_B, 46)
    aw = f_acc.getlength(c["account"])
    bw, bh = aw + 190, 112
    bx = (W - bw) / 2
    sh = blank()
    ImageDraw.Draw(sh).rounded_rectangle((bx, y + 10, bx + bw, y + bh + 10), bh // 2, fill=(30, 90, 30, 70))
    img = sh.filter(ImageFilter.GaussianBlur(12))
    img = _rounded(img, (bx, y, bx + bw, y + bh), bh // 2, (*c["green"], 255))
    d = ImageDraw.Draw(img)
    ix, iy, s = bx + 56, y + bh / 2, 22
    d.rounded_rectangle((ix - s, iy - s, ix + s, iy + s), 12, outline=(255, 255, 255), width=4)
    d.ellipse((ix - 10, iy - 10, ix + 10, iy + 10), outline=(255, 255, 255), width=4)
    d.ellipse((ix + 11, iy - 16, ix + 16, iy - 11), fill=(255, 255, 255))
    d.text((ix + s + 30, iy), c["account"], font=f_acc, fill=(255, 255, 255), anchor="lm")
    save_layer(img, "button")
    tap = (bx + bw * 0.72, y + bh * 0.62)  # 押す位置（ボタンの右寄り）

    # 下に保存の呼びかけ（しおりのアイコン）
    y2 = H - 330
    img = blank()
    d = ImageDraw.Draw(img)
    f_save = _font(FONT_GOTHIC_B, 34)
    sw = _spaced_width(f_save, c["cta_save"], 0.06)
    sx = (W - (44 + 24 + sw)) / 2
    d.polygon([(sx, y2), (sx + 34, y2), (sx + 34, y2 + 48), (sx + 17, y2 + 34), (sx, y2 + 48)],
              outline=(*c["green"], 255), width=4)
    _draw_spaced(d, (sx + 58, y2 + 4), c["cta_save"], f_save, (*c["ink"], 255), 0.06)
    save_layer(img, "save")

    # クリックの演出に使う、矢印のカーソルと、広がる輪
    cur = Image.new("RGBA", (140, 160), (0, 0, 0, 0))
    pts = [(20, 10), (20, 118), (48, 92), (68, 138), (86, 130), (66, 86), (104, 86)]
    shd = Image.new("RGBA", cur.size, (0, 0, 0, 0))
    ImageDraw.Draw(shd).polygon([(px + 4, py + 6) for px, py in pts], fill=(0, 0, 0, 90))
    cur = Image.alpha_composite(cur, shd.filter(ImageFilter.GaussianBlur(5)))
    ImageDraw.Draw(cur).polygon(pts, fill=(255, 255, 255, 255), outline=(40, 40, 40, 255), width=5)
    cur_path = prefix + "_cursor.png"
    cur.save(cur_path)
    ring = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((10, 10, 210, 210), outline=(*c["green"], 255), width=10)
    ring_path = prefix + "_ring.png"
    ring.save(ring_path)
    return bg_path, layers, tap, cur_path, ring_path


# CTAの部品が出るタイミング（秒）と、ボタンを押す瞬間
HUG_CTA_TIMING = {"logo": 0.15, "main": 0.45, "note": 0.75, "button": 1.0, "save": 1.3, "tap": 2.35}


def add_hug_cta(draft, bg_photo, prefix, t, dur):
    """CTAを部品ごとに重ね、順番に現れる動きと、ボタンを押すクリックの演出を付ける"""
    bg_path, layers, tap, cur_path, ring_path = make_hug_cta(bg_photo, prefix)
    draft.add_photo(bg_path, t, dur, "soft", False)
    end = t + dur
    tm = HUG_CTA_TIMING
    for layer_no, (path, wpx, cx, cy, name) in enumerate(layers):
        st = t + int(tm[name] * SEC)
        x, y = _layer_pos(cx, cy)
        if name == "logo":
            keys = [("KFTypeScaleX", [(0, 0.92), (700_000, 1.0)]), ("KFTypeAlpha", [(0, 0.0), (500_000, 1.0)])]
        elif name == "button":
            k = int((tm["tap"] - tm["button"]) * SEC)
            keys = [("KFTypeScaleX", [(0, 0.7), (350_000, 1.06), (500_000, 1.0),
                                      (k - 40_000, 1.0), (k + 90_000, 0.93), (k + 260_000, 1.0)]),
                    ("KFTypeAlpha", [(0, 0.0), (300_000, 1.0)])]
        else:
            keys = [("KFTypePositionY", [(0, y - 0.04), (450_000, y + 0.003), (600_000, y)]),
                    ("KFTypeAlpha", [(0, 0.0), (350_000, 1.0)])]
        draft.add_overlay(path, st, end - st, wpx, y, x=x, layer=10 + layer_no, keys=keys)
    # 押した場所から、緑の輪が広がって消える
    rx, ry = _layer_pos(*tap)
    st = t + int(tm["tap"] * SEC)
    draft.add_overlay(ring_path, st, 600_000, 220, ry, x=rx, layer=29, keys=[
        ("KFTypeScaleX", [(0, 0.3), (550_000, 1.5)]),
        ("KFTypeAlpha", [(0, 0.9), (550_000, 0.0)]),
    ])
    # カーソル：右下から入ってきてボタンの上で止まり、押す（少し縮む）
    tx, ty = _layer_pos(tap[0] + 50, tap[1] + 60)  # 矢印の先がボタンに当たるよう、画像の中心をずらす
    fx, fy = _layer_pos(tap[0] + 260, tap[1] + 380)
    st = t + int((tm["tap"] - 0.6) * SEC)
    k = int(0.6 * SEC)
    draft.add_overlay(cur_path, st, end - st, 140, ty, x=tx, layer=30, keys=[
        ("KFTypePositionX", [(0, fx), (k - 80_000, tx)]),
        ("KFTypePositionY", [(0, fy), (k - 80_000, ty)]),
        ("KFTypeAlpha", [(0, 0.0), (200_000, 1.0)]),
        ("KFTypeScaleX", [(k - 40_000, 1.0), (k + 90_000, 0.82), (k + 260_000, 1.0)]),
    ])


# 表紙・サムネのタイトルの縦位置。台本の「位置」欄（上／中／下）で、写真の主役を隠さない所を選ぶ
HUG_TITLE_POS = {"上": 0.31, "中": 0.47, "下": 0.70}


def make_hug_thumbnail(photo, chip, title, num, sub, out_path, pos=""):
    from PIL import Image, ImageOps
    base = ImageOps.fit(ImageOps.exif_transpose(Image.open(photo)).convert("RGB"), (W, H), Image.LANCZOS).convert("RGBA")
    tmp = out_path + ".png"
    make_hug_cover(chip, title, num, sub, tmp, logo=True, center_y=HUG_TITLE_POS.get(pos, HUG_COVER["thumb_center_y"]))
    Image.alpha_composite(base, Image.open(tmp)).convert("RGB").save(out_path, quality=92)
    os.remove(tmp)


# ---- 明朝リール型（企業ごとのロゴで使う。最初はハンズワタベ様） -------------------------
# 白い太めの明朝を、写真の上に中央ぞろえで置く。影は文字の裏だけ（狭く・控えめ）。
# 文字は部品ごとに別の画像にして、少しずつずらして現れる動きを付ける。

FONT_SERIF_JP = "C:/WINDOWS/Fonts/NotoSerifJP-VF.ttf"
MINCHO_REEL = {
    "title": 70, "desc": 38, "num": 78, "cover_lead": 76, "cover_big": 118, "cover_num": 210,
    "tracking": 0.06,
    "halo": 0.5, "halo_grow": 3, "halo_blur": 6,  # 文字の裏の影：濃さ・太らせ幅・ぼかし（小さいほど狭い）
    "pos": {"上": 0.27, "中": 0.47, "下": 0.73},  # 文字のかたまりの中心の高さ（画面に対する割合）
    "logo_w": 300,
}
# 各部品が現れるタイミング（カットの頭からの秒）
MINCHO_TIMING = {"num": 0.25, "rule": 0.38, "t0": 0.5, "t1": 0.66, "desc": 0.95,
                 "logo": 0.1, "kicker": 0.3, "lead": 0.45, "big": 0.65, "count": 0.95, "sub": 1.2,
                 "c0": 0.3, "c1": 0.5, "area": 0.85, "button": 1.15}


def _serif(size, weight=700):
    from PIL import ImageFont
    f = ImageFont.truetype(FONT_SERIF_JP, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def _mincho_layer(draw_fn):
    """白文字＋文字の裏だけの狭い影の、画面サイズの透明画像"""
    from PIL import Image, ImageDraw, ImageFilter
    m = MINCHO_REEL
    mask = Image.new("L", (W, H), 0)
    draw_fn(ImageDraw.Draw(mask))
    halo = mask.filter(ImageFilter.MaxFilter(m["halo_grow"] * 2 + 1))
    halo = halo.filter(ImageFilter.GaussianBlur(m["halo_blur"])).point(lambda v: int(v * m["halo"]))
    sh = Image.new("RGBA", (W, H), (12, 10, 8, 0))
    sh.putalpha(halo)
    return Image.alpha_composite(sh, _rgba_text(mask, 2, 0.35, (1, 2)))


def _light_logo(width):
    from PIL import Image
    path = os.path.join(CLIENT_ROOT, CLIENT["_key"], CLIENT.get("logo_light") or CLIENT["logo"])
    logo = Image.open(path).convert("RGBA")
    return logo.resize((width, int(logo.height * width / logo.width)), Image.LANCZOS)


def _center_line(d, text, font, cy, tracking):
    w = _spaced_width(font, text, tracking)
    _draw_spaced(d, ((W - w) / 2, cy - font.size * 0.62), text, font, 255, tracking)


def _save_parts(prefix):
    parts = []

    def save(name, fn):
        p = f"{prefix}_{name}.png"
        _mincho_layer(fn).save(p)
        parts.append((name, p))
    return parts, save


def make_mincho_idea(no, title, desc, prefix, pos="上"):
    """アイデア1つ分：番号・細い線・タイトル（1行ずつ）・説明。部品ごとの画像を返す [(名前, パス)]"""
    m = MINCHO_REEL
    t_lines = [ln for ln in title.split("\n") if ln][:2]
    d_lines = [ln for ln in desc.split("\n") if ln]
    th, dh = int(m["title"] * 1.42), int(m["desc"] * 1.65)
    block = 96 + 46 + len(t_lines) * th + (28 + len(d_lines) * dh if d_lines else 0)
    y = int(H * m["pos"].get(pos, m["pos"]["上"]) - block / 2)
    parts, save = _save_parts(prefix)
    ny, ry = y + 40, y + 96
    save("num", lambda d: _center_line(d, f"{no:02d}", _font(FONT_SERIF, m["num"]), ny, 0.08))
    save("rule", lambda d: d.line(((W - 90) / 2, ry, (W + 90) / 2, ry), fill=255, width=3))
    y = ry + 46 + th // 2
    f_t = _serif(m["title"], 700)
    for k, ln in enumerate(t_lines):
        cy = y + k * th
        save(f"t{k}", lambda d, ln=ln, cy=cy: _center_line(d, ln, f_t, cy, m["tracking"]))
    yd = y + len(t_lines) * th - th // 2 + 28 + dh // 2
    if d_lines:
        f_d = _serif(m["desc"], 600)
        save("desc", lambda d: [_center_line(d, ln, f_d, yd + k * dh, 0.05) for k, ln in enumerate(d_lines)])
    return parts


def make_mincho_cover(kicker, lead, big, num, sub, prefix, center_y=0.33, logo=True):
    """表紙：左上にロゴ、英字・リード・大きい見出し＋数字の「〇選」・下の一文"""
    from PIL import Image, ImageFilter
    m = MINCHO_REEL
    parts, save = _save_parts(prefix)
    if logo:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        lg = _light_logo(m["logo_w"])
        sh = Image.new("RGBA", lg.size, (12, 10, 8, 0))
        sh.putalpha(lg.getchannel("A").filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(5))
                    .point(lambda v: int(v * 0.45)))
        img.alpha_composite(sh, (56, 70))
        img.alpha_composite(lg, (56, 70))
        p = f"{prefix}_logo.png"
        img.save(p)
        parts.append(("logo", p))
    f_k, f_lead = _font(FONT_SERIF, 34), _serif(m["cover_lead"], 700)
    f_big, f_num = _serif(m["cover_big"], 800), _font(FONT_SERIF, m["cover_num"])
    f_sub = _serif(36, 500)
    lead_h, big_h = int(m["cover_lead"] * 1.5), int(m["cover_big"] * 1.45)
    block = 70 + lead_h + big_h + (80 if sub else 0)
    y = int(H * center_y - block / 2)
    if kicker:
        yk = y + 20
        save("kicker", lambda d: _center_line(d, kicker, f_k, yk, 0.3))
    yl = y + 70 + lead_h // 2
    save("lead", lambda d: _center_line(d, lead, f_lead, yl, m["tracking"]))
    yb = yl + lead_h // 2 + big_h // 2 + 10
    # 「キッチン」＋大きい数字＋「選」を1行にそろえる。数字と「選」は別の部品にして、あとから弾ませる
    tr_ = m["tracking"]
    w_big = _spaced_width(f_big, big, tr_)
    w_num = f_num.getlength(num) if num else 0
    w_sen = _spaced_width(f_big, "選", tr_) if num else 0
    gap = 18 if num else 0
    x0 = (W - (w_big + gap + w_num + 4 + w_sen)) / 2
    base = yb + m["cover_big"] * 0.42  # 文字の下端（ベースライン）をそろえる
    yt = base - f_big.getmetrics()[0]  # 左上基準で描く文字の、上端の位置
    save("big", lambda d: _draw_spaced(d, (x0, yt), big, f_big, 255, tr_))
    if num:
        xn = x0 + w_big + gap

        def draw_count(d):
            d.text((xn, base + m["cover_num"] * 0.04), num, font=f_num, fill=255, anchor="ls")
            _draw_spaced(d, (xn + w_num + 4, yt), "選", f_big, 255, tr_)
        save("count", draw_count)
    if sub:
        ys = yb + big_h // 2 + 56

        def draw_sub(d):
            w = _spaced_width(f_sub, sub, 0.08)
            _draw_spaced(d, ((W - w) / 2, ys - 22), sub, f_sub, 255, 0.08)
            d.line(((W - w) / 2 - 70, ys, (W - w) / 2 - 22, ys), fill=255, width=2)
            d.line(((W + w) / 2 + 22, ys, (W + w) / 2 + 70, ys), fill=255, width=2)
        save("sub", draw_sub)
    return parts


def _mincho_keys(name, L, y=0.0, hold=False):
    """部品ごとの動き。L はその部品が出ている長さ、y はその部品の縦位置。最後は少し手前でふわっと消える"""
    alpha = [(0, 0.0), (400_000, 1.0)] if hold else [(0, 0.0), (400_000, 1.0), (L - 380_000, 1.0), (L - 60_000, 0.0)]
    if name == "rule":  # 細い線が中央から伸びる
        return [("KFTypeScaleX", [(0, 0.15), (550_000, 1.0)]), ("KFTypeAlpha", alpha)]
    if name in ("count", "button"):  # 数字の「〇選」は、少し大きくなってから落ち着く
        return [("KFTypeScaleX", [(0, 0.86), (320_000, 1.03), (520_000, 1.0)]), ("KFTypeAlpha", alpha)]
    if name == "logo":
        return [("KFTypeAlpha", alpha)]
    # 文字：少し下から、ふわっと上がりながら現れる
    return [("KFTypePositionY", [(0, y - 0.018), (550_000, y)]), ("KFTypeAlpha", alpha)]


def add_mincho_parts(draft, parts, t, dur, hold=False):
    """部品を、文字のある範囲だけに切り抜いて置く（拡大の動きが、その部品の中心から広がるように）"""
    from PIL import Image
    end = t + dur
    for k, (name, path) in enumerate(parts):
        im = Image.open(path)
        x0, y0, x1, y1 = im.getbbox()
        x0, y0, x1, y1 = max(0, x0 - 4), max(0, y0 - 4), min(W, x1 + 4), min(H, y1 + 4)
        im.crop((x0, y0, x1, y1)).save(path)
        x, y = _layer_pos((x0 + x1) / 2, (y0 + y1) / 2)
        st = t + int(MINCHO_TIMING.get(name, 0.8) * SEC)
        draft.add_overlay(path, st, end - st, x1 - x0, y, x=x, layer=40 + k, keys=_mincho_keys(name, end - st, y, hold))


def make_mincho_cta(catch, area, button, prefix, center_y=0.5):
    """最後のCTA：写真の上に、ロゴ・2行のキャッチ・ピンと地域名・半透明の箱に入った誘導文"""
    from PIL import Image, ImageDraw, ImageFilter
    m = MINCHO_REEL
    parts, save = _save_parts(prefix)
    # ロゴ（表紙と同じ位置）
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lg = _light_logo(m["logo_w"])
    sh = Image.new("RGBA", lg.size, (12, 10, 8, 0))
    sh.putalpha(lg.getchannel("A").filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(5))
                .point(lambda v: int(v * 0.45)))
    img.alpha_composite(sh, (56, 70))
    img.alpha_composite(lg, (56, 70))
    p = f"{prefix}_logo.png"
    img.save(p)
    parts.append(("logo", p))

    lines = [ln for ln in catch.split("\n") if ln][:2]
    f_c, f_a, f_b = _serif(68, 700), _serif(50, 700), _serif(46, 700)
    ch, ah, bh = 104, 90, 120
    block = len(lines) * ch + 70 + ah + 40 + bh
    y = int(H * center_y - block / 2) + ch // 2
    for k, ln in enumerate(lines):
        cy = y + k * ch
        save(f"c{k}", lambda d, ln=ln, cy=cy: _center_line(d, ln, f_c, cy, m["tracking"]))
    ya = y + (len(lines) - 1) * ch + ch // 2 + 70 + ah // 2
    if area:
        # 赤いピン＋地域名（白文字）
        tw = _spaced_width(f_a, area, 0.06)
        pin_w = 44
        x0 = (W - (pin_w + 18 + tw)) / 2
        txt = _mincho_layer(lambda d: _draw_spaced(d, (x0 + pin_w + 18, ya - 50 * 0.62), area, f_a, 255, 0.06))
        pin = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pin)
        px, py = x0 + pin_w / 2, ya - 6
        pd.polygon([(px - 17, py + 6), (px + 17, py + 6), (px, py + 34)], fill=(226, 54, 54, 255))
        pd.ellipse((px - 21, py - 21, px + 21, py + 21), fill=(226, 54, 54, 255))
        pd.ellipse((px - 8, py - 8, px + 8, py + 8), fill=(255, 255, 255, 255))
        sh2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh2.putalpha(pin.getchannel("A").filter(ImageFilter.GaussianBlur(4)).point(lambda v: int(v * 0.35)))
        layer = Image.alpha_composite(Image.alpha_composite(txt, sh2), pin)
        p = f"{prefix}_area.png"
        layer.save(p)
        parts.append(("area", p))
    if button:
        # 半透明の暗い箱に、白い明朝の誘導文
        yb = ya + ah // 2 + 40 + bh // 2
        tw = _spaced_width(f_b, button, 0.06)
        bw = tw + 110
        box = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(box).rounded_rectangle(((W - bw) / 2, yb - bh / 2, (W + bw) / 2, yb + bh / 2), 18,
                                              fill=(20, 18, 16, 140))
        txt = _mincho_layer(lambda d: _draw_spaced(d, ((W - tw) / 2, yb - 46 * 0.62), button, f_b, 255, 0.06))
        p = f"{prefix}_button.png"
        Image.alpha_composite(box, txt).save(p)
        parts.append(("button", p))
    return parts

def make_mincho_thumbnail(photo, kicker, lead, big, num, sub, out_path, center_y=0.33):
    from PIL import Image, ImageOps
    base = ImageOps.fit(ImageOps.exif_transpose(Image.open(photo)).convert("RGB"), (W, H), Image.LANCZOS).convert("RGBA")
    for _, p in make_mincho_cover(kicker, lead, big, num, sub, out_path + "_tmp", center_y):
        base = Image.alpha_composite(base, Image.open(p))
        os.remove(p)
    base.convert("RGB").save(out_path, quality=92)

def _mincho_lead_big(text):
    lead, _, big = (text or "").replace("／", "\n").partition("\n")
    return lead.strip(), big.strip()


def add_mincho_row(draft, rows, i, r, t, dur, photo_dir, video_dir, asset_dir):
    """明朝リール型の1行分を置き、次のカットの開始時刻を返す"""
    kind = r["種類"].strip()
    photo = (r.get("写真") or "").strip()
    last = i == len(rows) - 1
    if kind == "CTA動画":
        # 企業様から預かったCTA動画をそのまま流し、秒数が余れば最後のコマを静止画で続けて読ませる
        path = os.path.join(video_dir, photo)
        vlen = video_info(path)[2] - 40_000
        play = min(dur, vlen)
        draft.add_video(path, 0, t, play, False)
        if dur > play:
            still = video_frame(path, vlen / SEC, os.path.join(asset_dir, f"ctastill_{i}.jpg"))
            draft.add_photo(still, t + play, dur - play, "none", False)
        return t + dur
    if kind == "明朝CTA":
        # 写真の上に、キャッチ・地域・プロフィールへの誘導（最後まで出したままにする）
        draft.add_photo(os.path.join(photo_dir, photo), t, dur, "soft", not last, PORTFOLIO_TIMING["transition"])
        parts = make_mincho_cta((r.get("テキスト") or "").replace("／", "\n"), (r.get("見出し") or "").strip(),
                                (r.get("サブテキスト") or "").strip(), os.path.join(asset_dir, f"mcta_{i}"))
        add_mincho_parts(draft, parts, t, dur, hold=True)
        return t + dur
    ideas = [x for x in rows if x["種類"].strip() == "明朝アイデア"]
    no = sum(1 for x in rows[:i + 1] if x["種類"].strip() == "明朝アイデア")
    # 写真の動き：ズームと横移動を交互にして単調にしない
    motion = "zoom" if kind == "明朝表紙" or no % 2 == 0 else "pan"
    draft.add_photo(os.path.join(photo_dir, photo), t, dur, motion, not last, PORTFOLIO_TIMING["transition"])
    prefix = os.path.join(asset_dir, f"mincho_{i}")
    pos = (r.get("位置") or "").strip()
    if kind == "明朝表紙":
        lead, big = _mincho_lead_big(r.get("テキスト"))
        parts = make_mincho_cover((r.get("見出し") or "").strip(), lead, big,
                                  (r.get("サブテキスト") or "").strip() or str(len(ideas)),
                                  (r.get("補足") or "").strip(), prefix,
                                  MINCHO_REEL["pos"].get(pos, 0.33))
    else:
        pos = pos or busy_side(os.path.join(photo_dir, photo))
        parts = make_mincho_idea(no, (r.get("テキスト") or "").replace("／", "\n"),
                                 (r.get("サブテキスト") or "").replace("／", "\n"), prefix, pos)
    add_mincho_parts(draft, parts, t, dur)
    return t + dur

def build(csv_path, photo_dir, base, asset_dir, video_dir=None):
    draft = Draft(base)
    video_dir = video_dir or photo_dir
    rows = [r for r in read_rows(csv_path) if r["種類"].strip() != "サムネ"]
    n_ideas = sum(1 for r in rows if r["種類"].strip() in ("アイデア", "見出し"))
    n_hug = sum(1 for r in rows if r["種類"].strip() == "HUGアイデア")
    hug_no = 0
    portfolio = thumb_fonts(rows) == "mincho"
    text_in = PORTFOLIO_TIMING["text_in"] if portfolio else TEXT_IN
    trans_dur = PORTFOLIO_TIMING["transition"] if portfolio else None
    idea_no = 0
    t = 0
    for i, r in enumerate(rows):
        dur = int(float(r.get("秒数") or 3) * SEC)
        kind = r["種類"].strip()
        main = (r.get("テキスト") or "").replace("／", "\n")
        sub = (r.get("サブテキスト") or "").replace("／", "\n")
        label = (r.get("見出し") or "").strip()
        photo = (r.get("写真") or "").strip()
        if kind in ("明朝表紙", "明朝アイデア", "CTA動画", "明朝CTA"):
            t = add_mincho_row(draft, rows, i, r, t, dur, photo_dir, video_dir, asset_dir)
            continue
        if photo and is_video(photo):
            # 動画は「開始」列（秒）から、秒数ぶんを切り出して置く
            src_start = int(float(r.get("開始") or 0) * SEC)
            speed = 1.0
            if kind == "早送り":
                # 「終了」列までの移動を、秒数に縮める
                speed = (float(r["終了"]) - float(r["開始"])) * SEC / dur
            # 次のカットと映像が続いている（同じ動画で、終わりと次の始まりが同じ位置）ならそのままつなぐ。
            # 映像が飛ぶつなぎ目は、向きや場所のずれが目立つので、必ずトランジションでなじませる
            src_end = float(r["終了"]) if kind == "早送り" else float(r.get("開始") or 0) + dur / SEC
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            continuous = (nxt is not None and (nxt.get("写真") or "").strip() == photo
                          and abs(float(nxt.get("開始") or 0) - src_end) < 0.3)
            with_tr = nxt is not None and not continuous
            draft.add_video(os.path.join(video_dir, photo), src_start, t, dur, with_tr, trans_dur, speed)
            ts, td = t + text_in, dur - text_in - TEXT_OUT
            if kind == "動画オープニング":
                ov = os.path.join(asset_dir, f"mopen_{i}.png")
                make_movie_opening(main, label, ov)
                draft.add_overlay(ov, ts, td, W, 0.0)
            elif kind == "動画CTA":
                # いつもの形：下側を暗くして、プロフィールへの誘導・企業名・アカウント
                ov = os.path.join(asset_dir, f"mcta_{i}.png")
                make_cta_overlay(label, main, sub.replace("\n", " "), ov, "mincho")
                draft.add_overlay(ov, ts, dur - text_in, W, 0.0)
            elif main or label:
                ov = os.path.join(asset_dir, f"mcap_{i}.png")
                make_movie_caption(main, ov, label)
                draft.add_overlay(ov, ts, td, W, 0.0)
            t += dur
            continue
        if kind in ("HUG表紙", "HUGアイデア", "HUGCTA"):
            if kind == "HUGCTA":
                add_hug_cta(draft, os.path.join(photo_dir, photo) if photo else None,
                            os.path.join(asset_dir, f"hugcta_{i}"), t, dur)
            else:
                # 写真の動きは、ズームと横移動を交互にして単調にならないようにする
                motion = "zoom" if kind == "HUG表紙" or hug_no % 2 == 1 else "pan"
                draft.add_photo(os.path.join(photo_dir, photo), t, dur, motion, i < len(rows) - 1, trans_dur)
                ov = os.path.join(asset_dir, f"hug_{i}.png")
                if kind == "HUG表紙":
                    num = sub.strip() or (str(n_hug) if n_hug else "")
                    make_hug_cover(label, main, num, (r.get("補足") or "").strip(), ov,
                                   center_y=HUG_TITLE_POS.get((r.get("位置") or "").strip()))
                    draft.add_overlay(ov, t + 200_000, dur - 200_000 - TEXT_OUT, W, 0.0, anim="fade_scale")
                else:
                    hug_no += 1
                    # カードの位置：台本の「位置」欄（上／下）。空欄なら写真の空いている側を自動で選ぶ
                    pos = (r.get("位置") or "").strip() or busy_side(os.path.join(photo_dir, photo))
                    make_hug_idea(hug_no, label, main, sub, ov, pos)
                    draft.add_overlay(ov, t + text_in, dur - text_in - TEXT_OUT, W, 0.0, anim="fade_up")
            t += dur
            continue
        if kind == "動画エンディング":
            photo_path = os.path.join(asset_dir, f"mend_{i}.jpg")
            make_movie_ending([label, ""] + main.split("\n") + [""] + sub.split("\n"), photo_path)
            motion = "none"
        elif kind == "保存CTA":
            # 写真欄に「;」区切りで4枚。グレーの背景に並べた1枚の画像を作る
            picks = [os.path.join(photo_dir, p.strip()) for p in photo.split(";") if p.strip()]
            photo_path = os.path.join(asset_dir, f"savecta_{i}.jpg")
            make_save_cta(label, main, sub, picks, photo_path)
            motion = "none"
        elif kind == "エンディング" and label and (not photo or photo_dir):
            # 企業名ありのエンディングは、CTA入りの背景（写真があればそれを薄めたもの）を1枚の画像として作る
            photo_path = os.path.join(asset_dir, f"endcta_{i}.jpg")
            make_endcard_cta(main, label, sub, photo_path, os.path.join(photo_dir, photo) if photo else None)
            motion = "none"
        elif kind == "エンディング" and not photo:
            # 写真なしのエンディングは、グレーの無地背景を作って使う
            photo_path = os.path.join(asset_dir, "endcard.jpg")
            make_endcard(photo_path)
            motion = "none"
        elif kind == "クレジット":
            # 石目調の背景にブランドと名前を入れた1枚の画像を作る
            role, _, name = main.partition("\n")
            photo_path = os.path.join(asset_dir, f"credit_{i}.jpg")
            make_credit(label, sub.replace("\n", " "), role.strip(), name.strip(), photo_path)
            motion = "none"
        else:
            photo_path = os.path.join(photo_dir, photo)
            motion = "zoom" if kind in ("つかみ", "Point", "エンディング", "問いかけ", "説明") else "pan"
        draft.add_photo(photo_path, t, dur, motion, i < len(rows) - 1, trans_dur)

        ts, td = t + text_in, dur - text_in - TEXT_OUT
        if kind == "つかみ":
            draft.add_text("main", main, "hook", ts, td)
            badge = sub.strip() or (f"{n_ideas}選" if n_ideas else "")
            if badge:
                badge_path = os.path.join(asset_dir, "badge.png")
                make_badge(badge, badge_path)
                draft.add_overlay(badge_path, ts + 400_000, td - 400_000, BADGE["size_px"], BADGE["y"])
        elif kind == "問いかけ":
            ov = os.path.join(asset_dir, f"hook2_{i}.png")
            make_hook2_overlay(sub.replace("\n", ""), main, ov)
            draft.add_overlay(ov, t, dur - TEXT_OUT, W, 0.0)
            badge = label or (f"{n_ideas}選" if n_ideas else "")
            if badge:
                badge_path = os.path.join(asset_dir, "badge.png")
                make_badge(badge, badge_path, FONT_MINCHO, glow=True)
                draft.add_overlay(badge_path, ts + 400_000, td - 400_000, BADGE_POP["size_px"], -0.14, pop=True)
        elif kind in ("見出し", "説明"):
            if kind == "見出し":
                idea_no += 1
            ov = os.path.join(asset_dir, f"idea_{i}.png")
            make_idea_caption(label or f"idea {idea_no}", main,
                              IDEA2["title"] if kind == "見出し" else IDEA2["desc"], ov)
            draft.add_overlay(ov, ts, td, W, 0.0)
        elif kind in ("保存CTA", "動画エンディング"):
            pass  # 文字も写真も背景画像に入っている
        elif kind == "表紙":
            ov = os.path.join(asset_dir, f"title_{i}.png")
            make_title_overlay(label, sub.replace("\n", ""), main.replace("\n", ""), ov, thumb_fonts(rows))
            draft.add_overlay(ov, t, dur - TEXT_OUT, W, 0.0)  # 冒頭テロップは最初のコマから出す
        elif kind == "CTA":
            ov = os.path.join(asset_dir, f"cta_{i}.png")
            make_cta_overlay(label, main, sub.replace("\n", " "), ov, thumb_fonts(rows))
            draft.add_overlay(ov, ts, dur - text_in, W, 0.0)
        elif kind == "オープニング":
            ov = os.path.join(asset_dir, f"opening_{i}.png")
            make_opening_overlay(label, sub.replace("\n", " "), main.replace("\n", ""), ov)
            draft.add_overlay(ov, ts, td, W, 0.0)
        elif kind == "シーン":
            if main:  # テキストが空なら写真だけ見せる
                ov = os.path.join(asset_dir, f"scene_{i}.png")
                make_scene_caption(main, ov)
                draft.add_overlay(ov, ts, td, W, 0.0)
        elif kind == "アイデア":
            idea_no += 1
            draft.add_text("label", label or f"idea {idea_no}", "label", ts, td)
            draft.add_text("main", main, "caption", ts, td)
        elif kind == "エンディング" and label:
            pass  # 文字は背景画像に入っている
        elif kind == "エンディング" and not photo:
            draft.add_text("main", main, "endcard", ts, dur - TEXT_IN)
            if sub:
                draft.add_text("sub", sub, "endsub", ts + 500_000, dur - TEXT_IN - 500_000)
        elif kind == "タイトル":
            draft.add_text("main", main, "title", ts, td)
            if sub:
                draft.add_text("sub", sub, "info", ts + 400_000, td - 400_000)
        elif kind == "部屋":
            if label:
                draft.add_text("label", label, "label", ts, td)
            draft.add_text("main", main, "caption", ts, td)
        elif kind == "Point":
            draft.add_text("label", "Point", "point", ts, td)
            draft.add_text("sub", sub or main, "pointbox", ts, td)
        elif kind == "エンディング":
            draft.add_text("main", main, "ending", ts, dur - TEXT_IN)
        t += dur
    draft.d["duration"] = t
    return draft.d, t, len(rows)


def capcut_running():
    out = os.popen('tasklist /FI "IMAGENAME eq CapCut.exe" /NH').read()
    return "CapCut.exe" in out


def prepare_output(csv_path, photo_dir, folder):
    """作品フォルダを作り、台本と使う写真をコピーする。
    CapCutはここの写真を読むので、元の写真フォルダを動かしても動画は崩れない"""
    out_dir = os.path.join(OUTPUT_ROOT, folder)
    photos_out = os.path.join(out_dir, "素材", "写真")
    asset_dir = os.path.join(out_dir, "素材", "_generated")
    os.makedirs(photos_out, exist_ok=True)
    os.makedirs(asset_dir, exist_ok=True)
    for r in read_rows(csv_path):
        for photo in (r.get("写真") or "").split(";"):  # 保存CTAは「;」区切りで複数枚
            photo = photo.strip()
            if photo and is_video(photo):
                continue  # 動画は大きいので作品フォルダ（OneDrive）にはコピーせず、元の場所から読む
            if photo:
                src, dst = os.path.join(photo_dir, photo), os.path.join(photos_out, photo)
                # 同じ写真がもうあればコピーしない（CapCutが開いていて使用中のこともある）
                if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src)):
                    shutil.copy2(src, dst)
    shutil.copy2(csv_path, os.path.join(out_dir, "台本.csv"))
    return out_dir, photos_out, asset_dir


def main():
    args = sys.argv[1:]
    folder = None
    if "--folder" in args:
        k = args.index("--folder")
        folder = args[k + 1]
        del args[k:k + 2]
    if "--client" in args:
        global CLIENT
        k = args.index("--client")
        CLIENT = load_client(args[k + 1])
        del args[k:k + 2]
    positional = [a for a in args if not a.startswith("--")]
    csv_path, src_photo_dir, name = positional[0], positional[1], positional[2]

    # 作品フォルダ（AI自動編集サンプル\作品名）に、台本・写真・カバー・作った画像をまとめる
    out_dir, photo_dir, asset_dir = prepare_output(csv_path, src_photo_dir, folder or name)
    print(f"作品フォルダ: {out_dir}")

    # サムネはCapCutと関係ないので先に作る
    thumb = os.path.join(out_dir, f"{os.path.basename(out_dir)}_サムネ.jpg")
    if build_thumbnail(read_rows(csv_path), photo_dir, thumb, video_dir=src_photo_dir):
        print(f"サムネ: {thumb}")
    if "--thumb-only" in args:
        return

    proj = os.path.join(DRAFT_ROOT, name)
    if not os.path.isdir(proj):
        sys.exit(f"CapCutのプロジェクトが見つかりません: {name}")
    if capcut_running():
        sys.exit("CapCutが起動しています。閉じてからもう一度実行してください。")
    if not os.path.exists(TRANSITION["path"]):
        print("注意: トランジション「ミックス」がこのPCのCapCutにまだ読み込まれていません。"
              "CapCutで一度どこかのクリップに「ミックス」を付けると、次回から反映されます。")

    with open(os.path.join(proj, "Timelines", "project.json"), encoding="utf-8") as f:
        timeline_id = json.load(f)["main_timeline_id"]
    tl_dir = os.path.join(proj, "Timelines", timeline_id)
    with open(os.path.join(tl_dir, "draft_content.json"), encoding="utf-8") as f:
        base = json.load(f)

    content, total, n = build(csv_path, photo_dir, base, asset_dir, video_dir=src_photo_dir)

    os.makedirs(BACKUP_ROOT, exist_ok=True)
    backup = os.path.join(BACKUP_ROOT, f"{name}_{time.strftime('%Y%m%d_%H%M%S')}")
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

    print(f"完了: {n}カット / {total / SEC:.1f}秒 → プロジェクト「{name}」")
    print(f"元の状態のバックアップ: {backup}")
    print(f"CapCutで書き出すときは、保存先に作品フォルダを選んでください: {out_dir}")


if __name__ == "__main__":
    main()
