"""Calibração da região de captura do Boot Breaker.

Uso:
  1. Deixe o Dota 2 aberto com o minigame na tela (janela sem bordas / borderless).
  2. Rode: python calibrate.py
  3. Informe em qual monitor o Dota está (lista exibida no terminal).
  4. Na janela que abrir, arraste um retângulo cobrindo SOMENTE o campo de jogo
     (a área azul entre as colunas douradas, do topo dos tijolos até logo
     abaixo do carrinho). Pressione ENTER para confirmar, C para cancelar.
"""
import json
import pathlib

import cv2
import mss
import numpy as np

CONFIG_PATH = pathlib.Path(__file__).parent / "config.json"
WINDOW = "Selecione o campo de jogo (ENTER confirma, C cancela)"


def escolher_monitor(sct):
    monitores = sct.monitors[1:]  # [0] é o virtual combinado
    print("Monitores detectados:")
    for i, m in enumerate(monitores, start=1):
        print(f"  {i}: {m['width']}x{m['height']} em ({m['left']}, {m['top']})")
    while True:
        escolha = input(f"Em qual monitor está o Dota 2? [1-{len(monitores)}]: ").strip()
        if escolha.isdigit() and 1 <= int(escolha) <= len(monitores):
            return sct.monitors[int(escolha)]
        print("Opção inválida.")


def main():
    with mss.mss() as sct:
        monitor = escolher_monitor(sct)
        shot = np.array(sct.grab(monitor))
    frame = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)

    # Reduz para caber na tela durante a seleção
    scale = min(1.0, 1400 / frame.shape[1])
    preview = cv2.resize(frame, None, fx=scale, fy=scale)

    # Cria a janela antes e a move para o monitor principal (0,0),
    # senão o OpenCV pode abri-la em qualquer monitor.
    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
    cv2.moveWindow(WINDOW, 50, 50)
    roi = cv2.selectROI(WINDOW, preview, showCrosshair=True)
    cv2.destroyAllWindows()

    x, y, w, h = [int(v / scale) for v in roi]
    if w == 0 or h == 0:
        print("Seleção cancelada — config.json não foi alterado.")
        return

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    config["region"] = {
        "left": monitor["left"] + x,
        "top": monitor["top"] + y,
        "width": w,
        "height": h,
    }
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(f"Região salva em config.json: {config['region']}")


if __name__ == "__main__":
    main()
