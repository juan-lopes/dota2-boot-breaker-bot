# dota2-boot-breaker-bot

Bot de visão computacional para o minigame **Boot Breaker** (Dark Carnival, Dota 2 — estilo Arkanoid). Captura a tela, rastreia a bota e move o carrinho com as setas para interceptá-la.

## Como detecta a bota (v2 — robusto)

A versão antiga rastreava a **trilha ciano** — que falhava porque gemas, power-ups e **tijolos de gelo** também são cianos. A v2 (inspirada em [DMustache/boot_catcher](https://github.com/DMustache/boot_catcher) e calibrada em vídeo real) detecta o **corpo marrom da bota em movimento**:

- **Cor + movimento**: pixels marrons (HSV hue ~0–24) que mudaram entre frames. Tijolos dourados parados são ignorados (sem movimento); gemas/gelo cianos nem entram (cor errada).
- **Busca por trajetória**: procura perto da posição prevista pela física de quicar; descarta blobs longe da bota (moedas, efeitos).
- **Rejeita** o carrinho (parte inferior/coluna vermelha) e detecções abaixo da linha do carrinho.
- **Direção**: move o carrinho para o x atual da bota, com zona morta e histerese (não treme).

Arquivos: [boot_vision.py](boot_vision.py) (detector, compartilhado) · [bot.py](bot.py) (loop ao vivo) · [analyze_video.py](analyze_video.py) (debug sobre gravação) · [calibrate.py](calibrate.py) (região) · [config.json](config.json).

## Passo essencial

A velocidade da bota escala com o FPS da UI (bug do jogo). Limite-o:
1. Steam → Dota 2 → Propriedades → Opções de inicialização: `-console`
2. No console do Dota: `fps_max_ui 30`

## Instalação

```powershell
cd <pasta-do-bot>
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```
(Se `activate` for bloqueado pela política do PowerShell, use `.venv\Scripts\python` direto, como acima.)

## Uso

1. Abra o Dota em **janela sem bordas** e entre no Boot Breaker.
2. **Região**: o `config.json` já vem com um preset para monitor 3440×1440 (monitor à esquerda, origem 0,0). Se sua tela/posição diferir, recalibre:
   ```powershell
   .venv\Scripts\python calibrate.py
   ```
   Escolha o monitor e arraste um retângulo sobre **só o campo azul de jogo** (abaixo do placar, entre as colunas douradas).
3. Rode **como administrador** (senão o Dota ignora as teclas):
   ```powershell
   .venv\Scripts\python bot.py
   ```
4. Dê foco ao Dota e pressione **F8** para ligar.

| Tecla | Ação |
|---|---|
| F8 | liga/desliga |
| F10 | janela de debug (magenta = bota, laranja = carrinho, linha = alvo) |
| F9 | encerra |

## Debug sobre uma gravação

Grave um trecho (Win+G) e rode:
```powershell
.venv\Scripts\python analyze_video.py "caminho\video.mp4"
```
Arraste o retângulo sobre o campo, veja o overlay quadro a quadro (ESPAÇO pausa, `.` avança, clique imprime o HSV do pixel). Útil para reportar onde erra.

## Ajustes principais (`config.json`)

| Campo | Para quê |
|---|---|
| `region` | área capturada (use `calibrate.py`) |
| `deadzone_frac` | tolerância de alinhamento do carrinho (fração da largura) |
| `brown_hsv_low`/`high` | faixa de cor do corpo da bota |
| `motion_thresh` | sensibilidade ao movimento (menor = mais sensível) |
| `min_area_frac` | tamanho mínimo do blob da bota |
| `gate_base` | quão longe o lock pode saltar entre frames (fração da largura) |
| `search_bottom`/`cart_y` | onde termina a busca / linha do carrinho |
| `launch_delay_s` | segundos sem bota antes de apertar espaço para lançar |
| `key_left`/`right`/`launch` | teclas (padrão setas + espaço) |

## Aviso

Automação de input pode violar os termos da Steam/Valve. É minigame casual, input externo (não toca no processo do jogo), mas o uso é por sua conta e risco.
