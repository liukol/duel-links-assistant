from __future__ import annotations

import json
import sys
from pathlib import Path

from duel_assist import GameWindow, ScreenGrabber, find_game_window, load_config
from window_layout import prepare_game_window


ROOT = Path(__file__).resolve().parent


def main() -> int:
    config = load_config(ROOT / 'config.json')
    window = find_game_window(config["window"]["title_contains"])
    if window is None:
        print("未找到游戏窗口。请确认 Steam 版游戏已打开，标题包含："
              f'{config["window"]["title_contains"]}')
        return 2

    game = GameWindow(window, config['window']['client_layout'])
    profile = prepare_game_window(game, config['window'], resize=False)
    width, height = game.size
    grabber = ScreenGrabber(game)
    path = grabber.save("diagnostics/calibration.png")
    if width < config["window"]["min_width"] or height < config["window"]["min_height"]:
        print(f"窗口尺寸过小：{width}x{height}，截图仍已保存：{path}")
        return 3

    print(f"窗口句柄: {window}")
    print(f"窗口区域: {game.rect}")
    print(f"窗口尺寸: {width}x{height}")
    print(f"显示器: {profile['resolution']}，缩放{profile['scale_percent']}%")
    print('截图已统一为1626×971参考布局，标题栏和边框不参与游戏坐标换算。')
    print(f"截图已保存: {path}")
    print("请在这张截图上核对 config.json 中的相对位置和 ROI。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
