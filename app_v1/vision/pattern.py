"""Patrón de contorno (OpenCV): extracción desde imagen y comparación.

MVP para:
- Cargar imagen de patrón, extraer un contorno dominante y sus descriptores (Hu moments)
- Comparar frames (webcam) contra el patrón mediante matchShapes (Hu)

Nota: Estado en memoria de proceso (idóneo para demo y desarrollo).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np


@dataclass
class PatternParams:
    mode: str = "canny"  # "canny" | "thresh"
    blur: int = 5  # impar >=1
    canny1: int = 50
    canny2: int = 150
    thresh: int = 128
    invert: bool = False
    min_area: int = 200  # píxeles (área mínima)
    min_arc: int = 40    # longitud mínima de perímetro del contorno
    # Morfología y ajuste básico
    erode: int = 0
    dilate: int = 0
    alpha: float = 1.0  # contraste
    beta: float = 0.0   # brillo
    # ROI (opcional)
    roi_x: Optional[int] = None
    roi_y: Optional[int] = None
    roi_w: Optional[int] = None
    roi_h: Optional[int] = None
    # Modo de comparación
    compare_mode: str = "shape"  # "shape" | "mask_iou"


@dataclass
class Pattern:
    contour: np.ndarray  # (N,1,2) int32
    hu: np.ndarray  # (7,) float64
    area: float
    bbox: Tuple[int, int, int, int]  # x,y,w,h
    params: PatternParams
    mask: np.ndarray  # patrón binario (uint8 0/255)
    img_w: int
    img_h: int


class PatternState:
    def __init__(self) -> None:
        self._pattern: Optional[Pattern] = None

    def clear(self) -> None:
        self._pattern = None

    def has(self) -> bool:
        return self._pattern is not None

    def get(self) -> Optional[Pattern]:
        return self._pattern

    def set(self, p: Pattern) -> None:
        self._pattern = p


state = PatternState()


def _ensure_odd(x: int) -> int:
    x = max(1, int(x))
    return x if x % 2 == 1 else x + 1


def _preprocess(img_bgr: np.ndarray, params: PatternParams) -> Tuple[np.ndarray, np.ndarray]:
    """Devuelve (gray, mask_full) según parámetros (canny/threshold), con ROI/morfología/ajustes."""
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    # brillo/contraste
    if params.alpha != 1.0 or params.beta != 0.0:
        gray = cv2.convertScaleAbs(gray, alpha=float(params.alpha), beta=float(params.beta))
    if params.blur and params.blur > 1:
        gray = cv2.GaussianBlur(gray, (_ensure_odd(params.blur), _ensure_odd(params.blur)), 0)

    # ROI
    x = params.roi_x if params.roi_x is not None else 0
    y = params.roi_y if params.roi_y is not None else 0
    rw = params.roi_w if params.roi_w is not None else w
    rh = params.roi_h if params.roi_h is not None else h
    x = max(0, min(int(x), w - 1))
    y = max(0, min(int(y), h - 1))
    rw = max(1, min(int(rw), w - x))
    rh = max(1, min(int(rh), h - y))
    roi = gray[y : y + rh, x : x + rw]

    # Binarización/bordes en ROI
    if params.mode == "thresh":
        _, bin_img = cv2.threshold(
            roi,
            int(params.thresh),
            255,
            cv2.THRESH_BINARY_INV if params.invert else cv2.THRESH_BINARY,
        )
        mask_roi = bin_img
    else:
        edges = cv2.Canny(roi, int(params.canny1), int(params.canny2))
        mask_roi = edges

    # Morfología simple
    if (params.erode or 0) > 0 or (params.dilate or 0) > 0:
        k = np.ones((3, 3), np.uint8)
        if (params.erode or 0) > 0:
            mask_roi = cv2.erode(mask_roi, k, iterations=int(params.erode))
        if (params.dilate or 0) > 0:
            mask_roi = cv2.dilate(mask_roi, k, iterations=int(params.dilate))

    # Ensamblar máscara completa
    mask_full = np.zeros((h, w), dtype=np.uint8)
    mask_full[y : y + rh, x : x + rw] = mask_roi
    return gray, mask_full


def _extract_contours(mask: np.ndarray, params: PatternParams) -> list[np.ndarray]:
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    scored: list[tuple[np.ndarray, float]] = []
    use_bbox_boost = (params.mode.lower() == "canny")
    for c in cnts:
        a = float(cv2.contourArea(c))
        arc = float(cv2.arcLength(c, True))
        x, y, w, h = cv2.boundingRect(c)
        bbox_area = float(w * h)
        # Para bordes finos (Canny), el área puede ser ~0; usamos bbox como ref.
        score = max(a, bbox_area * (0.6 if use_bbox_boost else 1.0))
        if arc >= float(getattr(params, "min_arc", 0)) and score >= float(params.min_area):
            scored.append((c, score))
    scored.sort(key=lambda t: t[1], reverse=True)
    return [c for (c, _) in scored]


def _hu_from_contour(c: np.ndarray) -> np.ndarray:
    m = cv2.moments(c)
    hu = cv2.HuMoments(m).flatten()
    # Escala log para estabilidad
    with np.errstate(divide='ignore'):
        hu = -np.sign(hu) * np.log10(np.abs(hu) + 1e-12)
    return hu


def extract_pattern(img_bgr: np.ndarray, params: Optional[PatternParams] = None) -> Tuple[Optional[Pattern], np.ndarray]:
    """Extrae el patrón principal y devuelve (pattern, preview_bgr).

    preview_bgr: visualización con contorno y bbox dibujados.
    """
    params = params or PatternParams()
    gray, mask = _preprocess(img_bgr, params)
    cnts = _extract_contours(mask, params)
    # Fallback: si no hay contornos y estamos en Canny, intentar dilatar para engrosar
    if not cnts and params.mode.lower() == "canny":
        k = np.ones((3, 3), np.uint8)
        mask2 = cv2.dilate(mask, k, iterations=1)
        cnts = _extract_contours(mask2, params)
        if cnts:
            mask = mask2
    preview = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    if not cnts:
        return None, preview
    c = cnts[0]
    x, y, w, h = cv2.boundingRect(c)
    hu = _hu_from_contour(c)
    hh, ww = gray.shape[:2]
    p = Pattern(
        contour=c,
        hu=hu,
        area=float(cv2.contourArea(c)),
        bbox=(int(x), int(y), int(w), int(h)),
        params=params,
        mask=mask.copy(),
        img_w=int(ww),
        img_h=int(hh),
    )
    cv2.drawContours(preview, [c], -1, (0, 255, 0), 2)
    cv2.rectangle(preview, (x, y), (x + w, y + h), (0, 200, 255), 2)
    return p, preview


def compare_frame(img_bgr: np.ndarray, params: Optional[PatternParams] = None) -> Dict[str, Any]:
    """Compara el frame con el patrón cargado. Retorna resultado y candidatos.

    Response keys: ok, distance, similarity_pct, bbox, has_pattern, candidates (opcional), best_idx
    """
    params = params or PatternParams()
    pat = state.get()
    res: Dict[str, Any] = {"ok": True, "has_pattern": pat is not None}
    if pat is None:
        return res
    # Preprocesar con mismos parámetros del patrón por defecto si no se especifican
    if params is None:
        params = pat.params
    gray, mask = _preprocess(img_bgr, params)
    if (params.compare_mode or "shape") == "mask_iou":
        pmask = pat.mask
        mh, mw = mask.shape[:2]
        ph, pw = pmask.shape[:2]
        m2 = mask
        if (mh != ph) or (mw != pw):
            m2 = cv2.resize(mask, (pw, ph), interpolation=cv2.INTER_NEAREST)
        # IoU
        a = (m2 > 0).astype(np.uint8)
        b = (pmask > 0).astype(np.uint8)
        inter = int(np.count_nonzero(a & b))
        union = int(np.count_nonzero(a | b))
        iou = (inter / union) if union > 0 else 0.0
        similarity = float(iou * 100.0)
        # bbox a partir del frame actual
        cnts = _extract_contours(mask, params)
        bbox = None
        if cnts:
            x, y, w, h = cv2.boundingRect(cnts[0])
            bbox = {"x": int(x), "y": int(y), "w": int(w), "h": int(h)}
        res.update({
            "method": "mask_iou",
            "distance": None,
            "similarity_pct": similarity,
            "bbox": bbox,
            "params": asdict(params),
        })
        return res
    else:
        # Forma (Hu/matchShapes)
        cnts = _extract_contours(mask, params)
        if not cnts:
            res.update({"distance": None, "similarity_pct": 0.0, "bbox": None, "candidates": []})
            return res
        ds = []
        for c in cnts:
            d = float(cv2.matchShapes(pat.contour, c, cv2.CONTOURS_MATCH_I1, 0.0))
            ds.append(d)
        best_idx = int(np.argmin(ds))
        best = cnts[best_idx]
        d = float(ds[best_idx])
        similarity = float(np.clip(np.exp(-5.0 * d), 0.0, 1.0)) * 100.0
        x, y, w, h = cv2.boundingRect(best)
        res.update({
            "method": "shape",
            "distance": d,
            "similarity_pct": similarity,
            "bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
            "best_idx": best_idx,
            "candidates": [{"area": float(cv2.contourArea(c)), "distance": float(di)} for c, di in zip(cnts, ds)],
            "params": asdict(params),
        })
        return res

def pattern_from_mask(mask: np.ndarray, params: PatternParams) -> Optional[Pattern]:
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    cnts.sort(key=cv2.contourArea, reverse=True)
    c = cnts[0]
    x, y, w, h = cv2.boundingRect(c)
    hu = _hu_from_contour(c)
    hh, ww = mask.shape[:2]
    return Pattern(contour=c, hu=hu, area=float(cv2.contourArea(c)), bbox=(int(x), int(y), int(w), int(h)), params=params, mask=mask.copy(), img_w=int(ww), img_h=int(hh))

def metrics_and_overlay(pmask: np.ndarray, mask: np.ndarray) -> Dict[str, Any]:
    ph, pw = pmask.shape[:2]
    mh, mw = mask.shape[:2]
    if (ph, pw) != (mh, mw):
        mask = cv2.resize(mask, (pw, ph), interpolation=cv2.INTER_NEAREST)
    a = (pmask > 0).astype(np.uint8)
    b = (mask > 0).astype(np.uint8)
    tp = int(np.count_nonzero(a & b))
    fp = int(np.count_nonzero((1 - a) & b))
    fn = int(np.count_nonzero(a & (1 - b)))
    inter = tp
    union = int(np.count_nonzero(a | b))
    iou = (inter / union) if union > 0 else 0.0
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    # Overlay: TP=verde, FP=rojo, FN=azul
    overlay = np.zeros((ph, pw, 3), dtype=np.uint8)
    overlay[(a == 1) & (b == 1)] = (0, 180, 0)
    overlay[(a == 0) & (b == 1)] = (0, 0, 220)
    overlay[(a == 1) & (b == 0)] = (220, 0, 0)
    return {"iou": float(iou), "precision": float(precision), "recall": float(recall), "overlay": overlay}


def _scale_contour(c: np.ndarray, src_w: int, src_h: int, dst_w: int, dst_h: int) -> np.ndarray:
    sx = float(dst_w) / float(max(src_w, 1))
    sy = float(dst_h) / float(max(src_h, 1))
    cc = c.astype(np.float32)
    cc[:, 0, 0] *= sx
    cc[:, 0, 1] *= sy
    return cc.astype(np.int32)


def overlay_blend(frame_bgr: np.ndarray, pat: Pattern, frame_mask: Optional[np.ndarray] = None, alpha_pat: float = 0.35, alpha_mask: float = 0.25) -> np.ndarray:
    """Superpone la máscara/contorno del patrón (y opcionalmente la máscara actual) sobre el frame en color.

    - Patrón: verde translúcido + contorno cian
    - Máscara actual (si se pasa): magenta translúcido
    """
    out = frame_bgr.copy()
    h, w = out.shape[:2]
    # Redimensionar máscara del patrón al tamaño del frame
    pmask = cv2.resize(pat.mask, (w, h), interpolation=cv2.INTER_NEAREST)
    # Mezclar patrón en verde
    green = np.zeros_like(out)
    green[:, :] = (0, 200, 0)
    mask_bool = pmask > 0
    out[mask_bool] = cv2.addWeighted(out[mask_bool], 1.0 - alpha_pat, green[mask_bool], alpha_pat, 0)
    # Dibujar contorno del patrón
    pc = _scale_contour(pat.contour, pat.img_w, pat.img_h, w, h)
    cv2.drawContours(out, [pc], -1, (0, 255, 255), 2)
    # Mezclar máscara actual si existe
    if frame_mask is not None:
        if frame_mask.shape[:2] != (h, w):
            fmask = cv2.resize(frame_mask, (w, h), interpolation=cv2.INTER_NEAREST)
        else:
            fmask = frame_mask
        magenta = np.zeros_like(out)
        magenta[:, :] = (200, 0, 200)
        fbool = fmask > 0
        out[fbool] = cv2.addWeighted(out[fbool], 1.0 - alpha_mask, magenta[fbool], alpha_mask, 0)
    return out
def preview_mask(img_bgr: np.ndarray, params: Optional[PatternParams] = None) -> np.ndarray:
    params = params or PatternParams()
    _, mask = _preprocess(img_bgr, params)
    return mask


def decode_data_url(data_url: str) -> np.ndarray:
    """Decodifica un data URL (image/*;base64,...) a BGR np.ndarray."""
    s = (data_url or "").strip()
    idx = s.find(",")
    if idx >= 0 and s[:5] == "data:":
        s = s[idx + 1 :]
    import base64

    try:
        raw = base64.b64decode(s)
    except Exception as e:
        raise ValueError(f"base64 inválido: {e}")
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("No se pudo decodificar la imagen")
    return img


def encode_png_b64(img_bgr: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img_bgr)
    if not ok:
        raise ValueError("No se pudo codificar PNG")
    import base64

    b64 = base64.b64encode(buf).decode("ascii")
    return f"data:image/png;base64,{b64}"
