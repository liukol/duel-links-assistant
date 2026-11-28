"""Check display adaptation; --prepare adjusts the window without starting tasks."""
import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from duel_assist import (ROOT, GameWindow, ScreenGrabber, OCRReader, classify_text,
                         find_game_window, load_config, live_session_lock)
from window_layout import prepare_game_window


def main():
    parser = argparse.ArgumentParser(description='检测屏幕缩放和游戏窗口适配')
    parser.add_argument('--prepare', action='store_true', help='调整游戏窗口，不进行点击或决斗')
    parser.add_argument('--config', type=Path, default=ROOT/'config.json')
    parser.add_argument('--ocr', action='store_true', help='识别适配后的当前页面')
    args = parser.parse_args()
    config = load_config(args.config)
    hwnd = find_game_window(config['window']['title_contains'])
    if hwnd is None:
        raise RuntimeError('请先打开唯一的Steam决斗链接窗口')
    with live_session_lock(ROOT/'.live-session.lock') if args.prepare else nullcontext():
        game = GameWindow(hwnd, config['window']['client_layout'])
        report = prepare_game_window(game, config['window'], resize=args.prepare)
        grabber = ScreenGrabber(game)
        image = grabber.grab()
        report['canonical_image_size'] = list(image.size)
        report['content_center_screen'] = list(game.point((.5, (58+450)/971)))
        if args.ocr:
            text = OCRReader().text(image)
            report['screen_state'] = classify_text(text).value
            report['ocr_text'] = text
        directory = ROOT/'diagnostics'
        directory.mkdir(exist_ok=True)
        image.save(directory/'display_check.png')
        (directory/'display_check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
