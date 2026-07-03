"""Bot do minigame Boot Breaker (Dota 2 Dark Carnival).

Detecção da bota: corpo MARROM em movimento, buscado ao longo da trajetória
balística prevista (módulo boot_vision) — imune a gemas/tijolos de gelo cianos
e a tijolos dourados parados. Abordagem portada do bot de referência
DMustache/boot_catcher (Rust) e ajustada por medição em vídeo real.

Hotkeys:
  F8  — liga/desliga o bot (começa DESLIGADO)
  F10 — liga/desliga janela de debug
  F9  — encerra

Passo essencial (deixa o bot quase perfeito): no console do Dota (opção de
inicialização -console) rode  fps_max_ui 30  — a bota escala com o FPS da UI.
"""
import json
import pathlib
import time

import cv2
import keyboard
import mss
import numpy as np
import pydirectinput

from boot_vision import BootTracker, find_cart_x

pydirectinput.PAUSE = 0

CFG = json.loads((pathlib.Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
REGION = CFG["region"]
KEY_LEFT = CFG.get("key_left", "left")
KEY_RIGHT = CFG.get("key_right", "right")
KEY_LAUNCH = CFG.get("key_launch", "space")
DEADZONE = max(6, int(CFG.get("deadzone_frac", 0.025) * REGION["width"]))
LAUNCH_DELAY = CFG.get("launch_delay_s", 1.1)   # s sem bota antes de lançar
LAUNCH_COOLDOWN = CFG.get("launch_cooldown_s", 1.4)
DEBUG_POS = CFG.get("debug_window_pos")


class KeyHolder:
    """Segura no máximo uma seta por vez, com histerese na troca."""

    def __init__(self):
        self.held = None

    def hold(self, key):
        if self.held == key:
            return
        self.release()
        pydirectinput.keyDown(key)
        self.held = key

    def release(self):
        if self.held:
            pydirectinput.keyUp(self.held)
            self.held = None


def steer(keys, target_x, cart_x):
    """Move o carrinho até target_x com zona morta e histerese (evita tremer)."""
    error = target_x - cart_x
    switch_zone = DEADZONE * 1.45
    release_zone = DEADZONE * 0.55
    if keys.held == KEY_RIGHT:
        if error < -switch_zone:
            keys.hold(KEY_LEFT)
        elif error <= release_zone:
            keys.release()
    elif keys.held == KEY_LEFT:
        if error > switch_zone:
            keys.hold(KEY_RIGHT)
        elif error >= -release_zone:
            keys.release()
    else:
        if error > DEADZONE:
            keys.hold(KEY_RIGHT)
        elif error < -DEADZONE:
            keys.hold(KEY_LEFT)


def launch_ball():
    """Segura o espaço por 60ms (down+up instantâneos são ignorados pelo jogo)."""
    pydirectinput.keyDown(KEY_LAUNCH)
    time.sleep(0.06)
    pydirectinput.keyUp(KEY_LAUNCH)


def main():
    enabled = False
    debug = CFG.get("debug", False)
    dbg_ready = False
    keys = KeyHolder()
    tracker = BootTracker(REGION["width"], REGION["height"], CFG)

    last_time = time.perf_counter()
    last_boot_seen = last_time
    last_launch = 0.0

    print("Bot pronto. F8 liga/desliga | F10 debug | F9 sai.")
    print(f"Região: {REGION} | deadzone={DEADZONE}px")

    with mss.mss() as sct:
        while True:
            if keyboard.is_pressed("f9"):
                break
            if keyboard.is_pressed("f8"):
                enabled = not enabled
                keys.release()
                print(f"Bot {'LIGADO' if enabled else 'DESLIGADO'}")
                time.sleep(0.35)
            if keyboard.is_pressed("f10"):
                debug = not debug
                if not debug:
                    cv2.destroyAllWindows()
                    dbg_ready = False
                time.sleep(0.35)

            frame = np.array(sct.grab(REGION))
            frame_bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

            now = time.perf_counter()
            dt = max(now - last_time, 1e-4)
            last_time = now

            cart_x = find_cart_x(frame_bgr, REGION["height"])
            res = tracker.update(frame_bgr, cart_x, dt)
            boot = res["boot"]
            target_x = res["target_x"]
            if boot is not None:
                last_boot_seen = now

            if enabled:
                if boot is not None and target_x is not None and cart_x is not None:
                    steer(keys, target_x, cart_x)
                else:
                    keys.release()
                # sem bota há um tempo → lança
                if now - last_boot_seen > LAUNCH_DELAY and now - last_launch > LAUNCH_COOLDOWN:
                    keys.release()
                    launch_ball()
                    last_launch = now
            else:
                keys.release()

            if debug:
                _draw_debug(frame_bgr, res, cart_x, enabled, REGION)
                if not dbg_ready:
                    cv2.namedWindow("boot-breaker-bot", cv2.WINDOW_AUTOSIZE)
                    pos = DEBUG_POS or [REGION["left"] + REGION["width"] + 16, max(REGION["top"], 0)]
                    cv2.moveWindow("boot-breaker-bot", int(pos[0]), int(pos[1]))
                    dbg_ready = True
                cv2.waitKey(1)

    keys.release()
    cv2.destroyAllWindows()
    print("Encerrado.")


def _draw_debug(frame_bgr, res, cart_x, enabled, region):
    h = region["height"]
    paddle_top = int(h * 0.90)
    v = frame_bgr.copy()
    cv2.line(v, (0, paddle_top), (region["width"], paddle_top), (0, 255, 255), 1)
    boot = res["boot"]
    if boot is not None:
        cv2.circle(v, (int(boot[0]), int(boot[1])), 13, (255, 0, 255), 3)
        bb = res.get("bbox")
        if bb:
            cv2.rectangle(v, (bb[0], bb[1]), (bb[0] + bb[2], bb[1] + bb[3]), (0, 255, 0), 1)
    if res["target_x"] is not None:
        tx = int(res["target_x"])
        cv2.line(v, (tx, paddle_top - 30), (tx, h), (255, 0, 255), 2)
    if cart_x is not None:
        cv2.circle(v, (int(cart_x), paddle_top + 12), 9, (0, 200, 255), 2)
    status = "ON" if enabled else "OFF (F8)"
    cv2.putText(v, status, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (0, 255, 0) if enabled else (0, 0, 255), 2)
    scale = min(1.0, 470.0 / v.shape[1])
    if scale < 1.0:
        v = cv2.resize(v, None, fx=scale, fy=scale)
    cv2.imshow("boot-breaker-bot", v)


if __name__ == "__main__":
    main()
