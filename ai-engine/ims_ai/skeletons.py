"""Code-drawn pose skeletons for preset poses (no pose estimator, no third-party weights).

Each preset is 18 keypoints in the COCO-18 order used by OpenPose-style ControlNets, normalised to a 2:3 portrait
figure box (x right, y down, 0..1). Keypoints that are not visible in the pose are None. Rendering follows the
common OpenPose drawing convention - black background, one colour per limb, slightly darker limbs, round joints -
which is what pose ControlNets are trained to read. Implemented here from the published keypoint/limb layout.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

KEYPOINTS = ["nose", "neck", "r_shoulder", "r_elbow", "r_wrist", "l_shoulder", "l_elbow", "l_wrist", "r_hip",
             "r_knee", "r_ankle", "l_hip", "l_knee", "l_ankle", "r_eye", "l_eye", "r_ear", "l_ear"]
# Limb connections (0-based indices into KEYPOINTS) and per-limb / per-joint colours (RGB).
LIMBS = [(1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13),
         (1, 0), (0, 14), (14, 16), (0, 15), (15, 17)]
COLORS = [(255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0),
          (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255),
          (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85)]

P = tuple[float, float] | None


def _figure(**over: P) -> list[P]:
    """Neutral front-facing standing figure (subject's right side is image-left), with overrides by keypoint name."""
    base: dict[str, P] = {
        "nose": (0.50, 0.15), "neck": (0.50, 0.25),
        "r_shoulder": (0.39, 0.26), "r_elbow": (0.36, 0.40), "r_wrist": (0.35, 0.53),
        "l_shoulder": (0.61, 0.26), "l_elbow": (0.64, 0.40), "l_wrist": (0.65, 0.53),
        "r_hip": (0.44, 0.53), "r_knee": (0.44, 0.71), "r_ankle": (0.44, 0.90),
        "l_hip": (0.56, 0.53), "l_knee": (0.56, 0.71), "l_ankle": (0.56, 0.90),
        "r_eye": (0.48, 0.135), "l_eye": (0.52, 0.135), "r_ear": (0.46, 0.145), "l_ear": (0.54, 0.145),
    }
    base.update(over)
    return [base[k] for k in KEYPOINTS]


PRESETS: dict[str, list[P]] = {
    "standing_front": _figure(),
    "hands_on_hips": _figure(r_elbow=(0.30, 0.42), r_wrist=(0.42, 0.52), l_elbow=(0.70, 0.42), l_wrist=(0.58, 0.52)),
    "arms_crossed": _figure(r_elbow=(0.38, 0.41), r_wrist=(0.58, 0.39), l_elbow=(0.62, 0.41), l_wrist=(0.42, 0.39)),
    "walking": _figure(r_elbow=(0.37, 0.40), r_wrist=(0.40, 0.51), l_elbow=(0.64, 0.39), l_wrist=(0.62, 0.50),
                       r_knee=(0.43, 0.70), r_ankle=(0.41, 0.88), l_knee=(0.58, 0.68), l_ankle=(0.60, 0.84)),
    "seated": _figure(r_hip=(0.44, 0.58), l_hip=(0.56, 0.58), r_knee=(0.41, 0.66), l_knee=(0.59, 0.66),
                      r_ankle=(0.41, 0.88), l_ankle=(0.59, 0.88), r_elbow=(0.37, 0.43), r_wrist=(0.42, 0.62),
                      l_elbow=(0.63, 0.43), l_wrist=(0.58, 0.62)),
    "standing_three_quarter": _figure(nose=(0.53, 0.15), r_eye=(0.51, 0.135), l_eye=(0.55, 0.135), r_ear=(0.47, 0.145),
                                      l_ear=None, r_shoulder=(0.41, 0.26), l_shoulder=(0.57, 0.265),
                                      r_elbow=(0.38, 0.40), r_wrist=(0.38, 0.53), l_elbow=(0.60, 0.40),
                                      l_wrist=(0.61, 0.52), r_hip=(0.45, 0.53), l_hip=(0.54, 0.53),
                                      r_knee=(0.45, 0.71), l_knee=(0.53, 0.71), r_ankle=(0.46, 0.90),
                                      l_ankle=(0.52, 0.89)),
    "side_profile": _figure(nose=(0.56, 0.155), r_eye=(0.535, 0.14), l_eye=None, r_ear=(0.48, 0.15), l_ear=None,
                            neck=(0.50, 0.25), r_shoulder=(0.50, 0.26), l_shoulder=None, r_elbow=(0.49, 0.40),
                            r_wrist=(0.50, 0.53), l_elbow=None, l_wrist=None, r_hip=(0.49, 0.53), l_hip=None,
                            r_knee=(0.50, 0.71), r_ankle=(0.49, 0.90), l_knee=(0.47, 0.71), l_ankle=(0.47, 0.90)),
    # back view: facing away, so the subject's right side appears image-right and the face is hidden
    "back_view": _figure(nose=None, r_eye=None, l_eye=None, r_ear=(0.54, 0.145), l_ear=(0.46, 0.145),
                         r_shoulder=(0.61, 0.26), r_elbow=(0.64, 0.40), r_wrist=(0.65, 0.53),
                         l_shoulder=(0.39, 0.26), l_elbow=(0.36, 0.40), l_wrist=(0.35, 0.53),
                         r_hip=(0.56, 0.53), r_knee=(0.56, 0.71), r_ankle=(0.56, 0.90),
                         l_hip=(0.44, 0.53), l_knee=(0.44, 0.71), l_ankle=(0.44, 0.90)),
    "over_shoulder": _figure(nose=(0.42, 0.16), r_eye=(0.44, 0.14), l_eye=None, r_ear=(0.52, 0.15), l_ear=None,
                             r_shoulder=(0.61, 0.26), r_elbow=(0.64, 0.40), r_wrist=(0.65, 0.53),
                             l_shoulder=(0.39, 0.26), l_elbow=(0.36, 0.40), l_wrist=(0.36, 0.53),
                             r_hip=(0.56, 0.53), r_knee=(0.56, 0.71), r_ankle=(0.56, 0.90),
                             l_hip=(0.44, 0.53), l_knee=(0.44, 0.71), l_ankle=(0.44, 0.90)),
    "leaning": _figure(nose=(0.46, 0.16), r_eye=(0.44, 0.145), l_eye=(0.48, 0.14), r_ear=(0.42, 0.155),
                       l_ear=(0.50, 0.15), neck=(0.47, 0.26), r_shoulder=(0.36, 0.28), l_shoulder=(0.58, 0.26),
                       r_elbow=(0.30, 0.38), r_wrist=(0.29, 0.30), l_elbow=(0.62, 0.40), l_wrist=(0.60, 0.52),
                       r_hip=(0.44, 0.54), l_hip=(0.55, 0.53), r_knee=(0.45, 0.72), l_knee=(0.50, 0.70),
                       r_ankle=(0.46, 0.90), l_ankle=(0.40, 0.88)),
    "headshot": [
        (0.50, 0.40), (0.50, 0.66), (0.26, 0.72), None, None, (0.74, 0.72), None, None, None, None, None, None, None,
        None, (0.45, 0.34), (0.55, 0.34), (0.40, 0.37), (0.60, 0.37),
    ],
}
FULL_FRAME = {"headshot"}  # already framed to the canvas (not a full-body figure box)


def render(preset: str, width: int, height: int) -> Image.Image | None:
    """Render a preset skeleton onto a black canvas, fitting the 2:3 figure box inside width x height."""
    kps = PRESETS.get(preset)
    if kps is None:
        return None
    import cv2

    canvas = np.zeros((height, width, 3), np.uint8)
    if preset in FULL_FRAME:
        box_w, box_h, ox, oy = width, height, 0.0, 0.0
    else:
        box_h = height * 0.98
        box_w = box_h * 2 / 3
        if box_w > width:
            box_w = width
            box_h = box_w * 3 / 2
        ox, oy = (width - box_w) / 2, (height - box_h) / 2
    pts = [None if p is None else (ox + p[0] * box_w, oy + p[1] * box_h) for p in kps]
    stick = max(4, round(min(width, height) / 128))
    for i, (a, b) in enumerate(LIMBS):
        if pts[a] is None or pts[b] is None:
            continue
        (x1, y1), (x2, y2) = pts[a], pts[b]
        length = math.hypot(x1 - x2, y1 - y2)
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
        poly = cv2.ellipse2Poly((int((x1 + x2) / 2), int((y1 + y2) / 2)), (int(length / 2), stick), int(angle), 0, 360, 1)
        cv2.fillConvexPoly(canvas, poly, [int(c * 0.6) for c in COLORS[i]])
    for i, p in enumerate(pts):
        if p is not None:
            cv2.circle(canvas, (int(p[0]), int(p[1])), stick, COLORS[i], thickness=-1)
    return Image.fromarray(canvas)
