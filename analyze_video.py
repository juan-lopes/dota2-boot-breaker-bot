"""Analisa uma gravação do Boot Breaker com o MESMO detector do bot.

Uso:
    python analyze_video.py video.mp4

Na 1ª vez pede para você arrastar um retângulo sobre o CAMPO DE JOGO (área
azul entre as colunas douradas). Depois reproduz com o overlay do detector.

Controles:
  ESPAÇO  pausa/continua
  .       avança 1 frame (pausado)
  clique  imprime o HSV do pixel (útil para calibrar cores)
  Q/ESC   sai

Overlay: círculo magenta = bota | caixa verde = bbox | linha magenta = alvo
         círculo laranja = carrinho detectado | linha amarela = altura do carrinho
"""
import json
import sys

import cv2
import numpy as np

from boot_vision import BootTracker, find_cart_x

WINDOW = "analyze-video"


def on_mouse(event, x, y, _flags, param):
    if event == cv2.EVENT_LBUTTONDOWN and param.get("roi") is not None:
        bgr = param["roi"][y, x]
        hsv = cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2HSV)[0][0]
        print(f"pixel ({x},{y}) BGR={list(map(int, bgr))} HSV={list(map(int, hsv))}")


def main():
    if len(sys.argv) < 2:
        print("Uso: python analyze_video.py <video.mp4>")
        return
    cap = cv2.VideoCapture(sys.argv[1])
    if not cap.isOpened():
        print(f"Não abriu: {sys.argv[1]}")
        return
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0

    ok, first = cap.read()
    if not ok:
        print("Vídeo vazio.")
        return
    scale = min(1.0, 1400 / first.shape[1])
    prev = cv2.resize(first, None, fx=scale, fy=scale)
    r = cv2.selectROI("Arraste sobre o campo de jogo (ENTER confirma)", prev, showCrosshair=True)
    cv2.destroyAllWindows()
    rx, ry, rw, rh = [int(v / scale) for v in r]
    if rw == 0 or rh == 0:
        print("Cancelado.")
        return
    print(json.dumps({"region_no_video": [rx, ry, rw, rh]}))

    cfg = {"target_mode": "follow"}
    tracker = BootTracker(rw, rh, cfg)
    state = {"roi": None}
    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
    cv2.moveWindow(WINDOW, 40, 40)
    cv2.setMouseCallback(WINDOW, on_mouse, state)

    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    dt = 1.0 / fps
    paddle_top = int(rh * 0.90)
    det = tot = 0
    paused = False
    frame = None
    while True:
        if not paused or frame is None:
            ok, frame = cap.read()
            if not ok:
                break
            roi = frame[ry:ry + rh, rx:rx + rw]
            state["roi"] = roi
            cart_x = find_cart_x(roi, rh)
            res = tracker.update(roi, cart_x, dt)
            tot += 1
            v = roi.copy()
            cv2.line(v, (0, paddle_top), (rw, paddle_top), (0, 255, 255), 1)
            if res["boot"] is not None:
                det += 1
                b = res["boot"]
                cv2.circle(v, (int(b[0]), int(b[1])), 13, (255, 0, 255), 3)
                bb = res.get("bbox")
                if bb:
                    cv2.rectangle(v, (bb[0], bb[1]), (bb[0] + bb[2], bb[1] + bb[3]), (0, 255, 0), 1)
            if res["target_x"] is not None:
                tx = int(res["target_x"])
                cv2.line(v, (tx, paddle_top - 30), (tx, rh), (255, 0, 255), 2)
            if cart_x is not None:
                cv2.circle(v, (int(cart_x), paddle_top + 12), 9, (0, 200, 255), 2)
            state["view"] = v

        cv2.imshow(WINDOW, state.get("view", frame))
        key = cv2.waitKey(0 if paused else int(1000 / fps)) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord(" "):
            paused = not paused
        elif paused and key == ord("."):
            frame = None

    cap.release()
    cv2.destroyAllWindows()
    if tot:
        print(f"bota detectada em {det}/{tot} frames ({100 * det / tot:.0f}%)")


if __name__ == "__main__":
    main()
