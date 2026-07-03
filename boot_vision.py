"""Detector e rastreador da bota do Boot Breaker.

Abordagem (portada do bot de referência DMustache/boot_catcher, em Rust):
  - A bota é o CORPO MARROM (HSV hue ~0-24) que está EM MOVIMENTO.
    Marrom + movimento é imune a gemas/tijolos de gelo cianos (hue ~90-120)
    e aos tijolos dourados PARADOS (removidos pelo filtro de movimento).
  - Busca é restrita a ROIs ao longo da TRAJETÓRIA balística prevista
    (reflexões nas paredes), o que dá robustez e descarta falsos positivos
    longe da bota.
  - Rejeita detecções abaixo da linha do carrinho e na coluna do carrinho.

Este módulo é usado tanto pelo bot ao vivo (bot.py) quanto pelo avaliador
offline (eval_offline.py), garantindo que o que é medido é o que roda.
"""
import cv2
import numpy as np

# Tamanho de referência da bota medido no vídeo (região de 615px de largura)
REF_REGION_W = 615.0
REF_BOOT_W = 46.0
REF_BOOT_H = 40.0


class BootTracker:
    def __init__(self, region_w, region_h, cfg=None):
        cfg = cfg or {}
        self.w = int(region_w)
        self.h = int(region_h)

        # limites de busca (fração da região)
        self.search_top = cfg.get("search_top", 0.13)
        self.search_bottom = cfg.get("search_bottom", 0.90)
        self.search_margin = cfg.get("search_margin", 0.015)
        self.cart_y = cfg.get("cart_y", 0.90)

        # cor do corpo marrom da bota (OpenCV HSV: H 0-179)
        self.brown_low = np.array(cfg.get("brown_hsv_low", [0, 60, 45]), np.uint8)
        self.brown_high = np.array(cfg.get("brown_hsv_high", [24, 255, 235]), np.uint8)
        self.motion_thresh = cfg.get("motion_thresh", 16)

        # tamanho/área da bota escalados pela largura real da região
        self.scale = self.w / REF_REGION_W
        bw = REF_BOOT_W * self.scale
        bh = REF_BOOT_H * self.scale
        self.boot_w, self.boot_h = bw, bh
        self.min_area = cfg.get("min_area_frac", 0.10) * bw * bh
        self.max_area = cfg.get("max_area_frac", 4.0) * bw * bh
        self.min_side = max(5, int(0.18 * min(bw, bh)))
        self.boot_radius = 0.5 * (bw + bh) * 0.5

        # modo de alvo: "follow" (x atual da bota — igual ao ref, robusto em
        # campo de tijolos), "blend" (mistura com queda prevista), "landing"
        self.target_mode = cfg.get("target_mode", "follow")

        # rastreio / física
        self.vel_alpha = cfg.get("vel_alpha", 0.45)
        self.gate_base = cfg.get("gate_base", 0.24) * self.w  # gate ~24% largura
        self.lost_keep = cfg.get("lost_keep_frames", 18)
        self.roi_pad = cfg.get("roi_pad_frac", 0.14) * self.w
        self.cart_blind_half = cfg.get("cart_blind_half_frac", 0.11) * self.w

        # estado do rastreio
        self.x = self.y = self.vx = self.vy = None
        self.seen = 0
        self.lost = 0
        self.prev_gray = None
        self.last_boot_x = None

    # ---- geometria de busca ----
    def _bounds(self):
        left = self.w * self.search_margin
        right = self.w * (1.0 - self.search_margin)
        top = self.h * self.search_top
        bottom = self.h * self.search_bottom
        return left, right, top, bottom

    def _reflect_to(self, y_target):
        """Simula a trajetória balística até y_target refletindo nas paredes.
        Retorna x previsto, ou None se não estiver descendo."""
        if self.x is None or self.vy is None or self.vy <= 1e-3:
            return None
        left, right, top, bottom = self._bounds()
        x, y, vx, vy = self.x, self.y, self.vx, self.vy
        # integra em passos pequenos com reflexão nas laterais
        t = (y_target - y) / vy if vy > 0 else 0
        if t <= 0:
            return None
        span = right - left
        if span <= 1:
            return x
        # posição horizontal com reflexão (dobra triangular)
        raw = (x - left) + vx * t
        period = 2 * span
        m = raw % period
        if m < 0:
            m += period
        xf = m if m <= span else period - m
        return left + xf

    def predicted_landing_x(self):
        _, _, _, bottom = self._bounds()
        return self._reflect_to(bottom)

    def target_x(self):
        """Para onde mover o carrinho, conforme target_mode."""
        if self.x is None:
            return self.last_boot_x
        if self.target_mode == "follow":
            return self.x
        landing = self.predicted_landing_x()
        if landing is None:
            return self.x
        if self.target_mode == "landing":
            return landing
        # "blend": quanto mais baixa a bota, mais confia na posição atual
        _, _, top, bottom = self._bounds()
        frac = np.clip((self.y - top) / max(bottom - top, 1), 0.0, 1.0)
        return frac * self.x + (1.0 - frac) * landing

    # ---- detecção ----
    def _search_mask(self, moving_brown, cart_x):
        left, right, top, bottom = self._bounds()
        mask = moving_brown
        mask[: int(top), :] = 0
        mask[int(bottom):, :] = 0
        mask[:, : int(left)] = 0
        mask[:, int(right):] = 0
        # coluna do carrinho no rodapé (partes marrons dele se movem)
        if cart_x is not None:
            cart_line = int(self.h * self.cart_y)
            x0 = max(int(cart_x - self.cart_blind_half), 0)
            x1 = int(cart_x + self.cart_blind_half)
            mask[cart_line:, x0:x1] = 0
        return mask

    def _pick_blob(self, mask, expected):
        num, labels, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
        best, best_score = None, -1e9
        for i in range(1, num):
            area = stats[i, cv2.CC_STAT_AREA]
            if area < self.min_area or area > self.max_area:
                continue
            bw = stats[i, cv2.CC_STAT_WIDTH]
            bh = stats[i, cv2.CC_STAT_HEIGHT]
            if bw < self.min_side or bh < self.min_side:
                continue
            aspect = bw / max(bh, 1)
            if not (0.25 <= aspect <= 3.5):
                continue
            cx, cy = cents[i]
            fill = area / float(bw * bh)
            size_score = min(area / (self.boot_w * self.boot_h), 1.5)
            score = 0.45 * fill + 0.55 * size_score
            if expected is not None:
                d = np.hypot(cx - expected[0], cy - expected[1])
                diag = np.hypot(self.w, self.h)
                score -= 0.9 * min(d / diag, 1.0)
            if score > best_score:
                best_score = score
                best = (cx, cy, area, (stats[i, 0], stats[i, 1], bw, bh))
        return best

    def update(self, frame_bgr, cart_x, dt):
        """Processa um frame. Retorna dict com estado para debug/controle."""
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        result = {"boot": None, "bbox": None, "target_x": None,
                  "landing_x": None, "lost": self.lost}

        if self.prev_gray is None:
            self.prev_gray = gray
            return result
        motion = cv2.absdiff(self.prev_gray, gray) >= self.motion_thresh
        self.prev_gray = gray

        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        brown = cv2.inRange(hsv, self.brown_low, self.brown_high) > 0
        moving_brown = (motion & brown).astype(np.uint8) * 255
        moving_brown = cv2.morphologyEx(
            moving_brown, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        mask = self._search_mask(moving_brown, cart_x)

        # posição esperada (trajetória) se já rastreando
        expected = None
        if self.x is not None and self.seen >= 2 and self.lost <= 6:
            expected = (self.x + self.vx * dt, self.y + self.vy * dt)

        blob = self._pick_blob(mask, expected)

        # rejeita abaixo da linha do carrinho
        if blob is not None:
            cart_line = self.h * self.cart_y
            if blob[1] > cart_line + self.boot_radius:
                blob = None

        # gate de aceitação quando rastreando estável
        if blob is not None and expected is not None:
            d = np.hypot(blob[0] - expected[0], blob[1] - expected[1])
            speed = np.hypot(self.vx, self.vy)
            gate = self.gate_base + speed * 0.12 * dt + self.lost * 0.05 * self.w
            if d > gate:
                blob = None

        if blob is not None:
            cx, cy = blob[0], blob[1]
            if self.x is not None and self.seen >= 1 and dt > 0:
                raw_vx = (cx - self.x) / dt
                raw_vy = (cy - self.y) / dt
                a = self.vel_alpha
                self.vx = (1 - a) * self.vx + a * raw_vx
                self.vy = (1 - a) * self.vy + a * raw_vy
            else:
                self.vx = self.vy = 0.0
            self.x, self.y = cx, cy
            self.seen += 1
            self.lost = 0
            self.last_boot_x = cx
            result["boot"] = (cx, cy)
            result["bbox"] = blob[3]
        else:
            self.lost += 1
            if self.x is not None and self.vy is not None and dt > 0:
                # projeta a previsão para manter o alvo enquanto "perdido",
                # com clamp aos limites (senão o x pode disparar)
                left, right, top, bottom = self._bounds()
                self.x = float(np.clip(self.x + self.vx * dt, left, right))
                self.y = float(np.clip(self.y + self.vy * dt, top, bottom))
            if self.lost > self.lost_keep:
                self.x = self.y = self.vx = self.vy = None
                self.seen = 0
                self.last_boot_x = None

        result["lost"] = self.lost
        result["landing_x"] = self.predicted_landing_x()
        result["target_x"] = self.target_x()
        result["mask"] = mask
        return result


def find_cart_x(frame_bgr, region_h, cart_band=(0.90, 1.0), margin_frac=0.03):
    """Centro do carrinho: maior grupo contíguo de colunas vermelhas na faixa
    inferior. Robusto a cortina/efeitos vermelhos isolados."""
    h, w = frame_bgr.shape[:2]
    y0 = int(h * cart_band[0])
    band = frame_bgr[y0:, :]
    b = band[:, :, 0].astype(int)
    g = band[:, :, 1].astype(int)
    r = band[:, :, 2].astype(int)
    red = (r > 120) & (r - g > 45) & (r - b > 45)
    counts = red.sum(axis=0)
    cols = np.nonzero(counts > 2)[0]
    if cols.size < 5:
        return None
    groups = np.split(cols, np.nonzero(np.diff(cols) > 12)[0] + 1)
    cart = max(groups, key=lambda cg: counts[cg].sum())
    return float(np.average(cart, weights=counts[cart]))
