from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from duel_assist import DuelAssistant, load_config, red_gate_level_config, blue_training_config


def main() -> int:
    parser = argparse.ArgumentParser(description="Steam 决斗链接本地自动化助手")
    parser.add_argument(
        "--live",
        action="store_true",
        help="启用实际点击；默认只识别和记录",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="只做一次识别；适合校准和验证，不启动热键监听",
    )
    parser.add_argument("--config", type=Path, help="使用指定配置文件")
    parser.add_argument("--check-config", action="store_true", help="验证配置，不连接游戏窗口")
    parser.add_argument("--max-actions", type=int, help="达到点击次数后退出")
    parser.add_argument("--max-seconds", type=float, help="达到运行时间后退出")
    parser.add_argument("--cleanup-once", action="store_true", help="立即清理一轮路人，完成或异常时退出")
    parser.add_argument("--red-until-level", type=int, help="只刷红门，当前角色达到指定等级并结算后退出")
    parser.add_argument("--blue-training", action="store_true", help="先清路人，再刷蓝门练到39级并换角色；清理间隔4小时")
    args = parser.parse_args()
    if args.live and (args.once or args.check_config):
        parser.error("--once 和 --check-config 是只读模式，不能与 --live 一起使用")
    if args.cleanup_once and (args.once or args.check_config):
        parser.error("--cleanup-once 不能与 --once 或 --check-config 一起使用")
    if args.blue_training and (args.cleanup_once or args.red_until_level is not None):
        parser.error("--blue-training 不能与 --cleanup-once 或 --red-until-level 一起使用")
    if args.red_until_level is not None:
        if not 1 <= args.red_until_level <= 60:
            parser.error("--red-until-level 必须在 1 到 60 之间")
        if args.cleanup_once:
            parser.error("--red-until-level 不能与 --cleanup-once 一起使用")
    if args.max_actions is not None and args.max_actions <= 0:
        parser.error("--max-actions 必须大于 0")
    if args.max_seconds is not None and args.max_seconds <= 0:
        parser.error("--max-seconds 必须大于 0")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        config = load_config(args.config)
        if args.red_until_level is not None:
            config = red_gate_level_config(config, args.red_until_level)
        if args.blue_training:
            config = blue_training_config(config)
            unverified = [character["name"] for character in config["characters"] if character.get("enabled") and not character.get("selection_verified")]
            if unverified:
                logging.warning("角色选择尚未实机验证：%s；流程到达对应切换步骤会停止，不会盲点", ", ".join(unverified))
        if args.check_config:
            logging.info("配置验证通过")
            return 0
        assistant = DuelAssistant(config, dry_run=not args.live)
        if args.once:
            state, text = assistant.observe()
            logging.info("识别页面: %s; OCR: %s", state.value, text)
        else:
            completed = assistant.run(max_actions=args.max_actions, max_seconds=args.max_seconds, cleanup_once=args.cleanup_once)
            if not completed:
                return 2
    except KeyboardInterrupt:
        logging.info("已退出")
        return 0
    except Exception as exc:
        logging.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
