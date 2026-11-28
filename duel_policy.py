"""A small, observed-step policy for low-level monsters and equip spells.

Game rules remain enforced by the game. Each command requires a fresh frame;
the policy never blindly executes a queue of clicks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from game_vision import text_target


@dataclass
class DuelFrame:
    text: str
    boxes: list
    size: tuple[int, int]
    own_turn: bool
    phase: str
    turn: str
    hand: list[tuple[float, float]] = field(default_factory=list)
    own_monsters: list[dict] = field(default_factory=list)
    enemy_monsters: list[dict] = field(default_factory=list)
    enemy_empty_confirmed: bool = False
    selected_name: str = ""
    selected_kind: str = ""
    selected_level: int | None = None
    empty_own_zones: list[tuple[float, float]] = field(default_factory=list)


@dataclass(frozen=True)
class Command:
    kind: str
    position: tuple[float, float]
    label: str
    destination: tuple[float, float] | None = None


class SimpleEquipPolicy:
    def __init__(self, config: dict):
        self.config = config
        self.reset()

    def reset(self) -> None:
        self.turn = None
        self.stage = "scan"
        self.hand_index = 0
        self.selected_position = None
        self.summoned = False
        self.target = None
        self.attempted_attacks: set[str] = set()
        self.expected = None
        self.previous_own_count = 0
        self.placement_requested = False

    def button(self, frame: DuelFrame, words: list[str]) -> tuple[float, float] | None:
        return text_target(frame.boxes, words, self.config["controls_roi"], frame.size)

    def click_button(self, frame: DuelFrame, words: list[str], label: str) -> Command | None:
        position = self.button(frame, words)
        return Command("click", position, label) if position else None

    def next(self, frame: DuelFrame) -> Command | None:
        compact = "".join(frame.text.split())
        if self.turn != frame.turn:
            self.reset()
            self.turn = frame.turn
        if self.stage == "equip_target":
            if not frame.own_turn or not any(word in compact for word in ("选择装备", "选择对象", "选择目标")):
                return None
            known = [m for m in frame.own_monsters if m.get("attack") is not None]
            if not known:
                return None
            monster = max(known, key=lambda m: m["attack"])
            self.target = monster["id"]
            self.stage = "equip_confirm"
            return Command("click", tuple(monster["position"]), "选择装备对象")
        if self.stage == "equip_confirm":
            selecting = any(word in compact for word in ("选择装备", "选择对象", "选择目标"))
            command = self.click_button(frame, ["确定", "确认", "好"], "确认装备对象") if selecting and frame.own_turn else None
            if command:
                self.stage = "equip_wait"
                return command
            if "选择" not in compact and frame.phase == "main":
                self.stage = "scan"
                self.hand_index = 0
            return None
        if self.stage == "equip_wait":
            if "选择" not in compact and frame.phase == "main":
                self.stage = "scan"
                self.hand_index = 0
            return None
        if self.stage == "summon_wait":
            if len(frame.own_monsters) > self.previous_own_count:
                self.summoned = True
                self.stage = "scan"
                self.hand_index = 0
                self.placement_requested = False
            elif any(word in compact for word in ("选择区域", "选择怪兽区")) and frame.own_turn and frame.empty_own_zones and not self.placement_requested:
                self.placement_requested = True
                return Command("click", frame.empty_own_zones[0], "选择空的怪兽区域")
            else:
                return None
        if self.stage == "end_confirm":
            command = self.click_button(frame, ["确定", "确认", "是"], "确认结束回合")
            if command and "结束回合" in compact:
                self.stage = "waiting"
                return command
            return None
        if self.stage == "attack_target":
            if not frame.own_turn or "选择攻击" not in compact:
                return None
            enemy = next((m for m in frame.enemy_monsters if m["id"] == self.target), None)
            if enemy is None:
                return None
            self.stage = "attack_wait"
            return Command("click", tuple(enemy["position"]), "选择攻击目标")
        if self.stage == "attack_wait":
            if "选择攻击" in compact:
                return None
            self.stage = "scan"
            return None
        if not frame.own_turn or self.stage == "waiting":
            return None
        if frame.phase == "main":
            if self.stage == "inspect":
                self.stage = "scan"
                if frame.selected_kind == "monster" and frame.selected_level is not None and 1 <= frame.selected_level <= 4 and not self.summoned:
                    command = self.click_button(frame, ["召唤", "通常召唤", "普通召唤"], "通常召唤怪兽")
                    if command:
                        self.previous_own_count = len(frame.own_monsters)
                        self.stage = "summon_wait"
                        return command
                equips = self.config.get("equip_cards", [])
                if frame.selected_kind == "equip" and frame.selected_name in equips and frame.own_monsters:
                    command = self.click_button(frame, ["发动", "发动效果"], "发动装备魔法")
                    if command:
                        self.stage = "equip_target"
                        return command
                return self.click_button(frame, ["取消", "返回"], "收起手牌菜单")
            if self.hand_index < len(frame.hand):
                position = frame.hand[self.hand_index]
                self.hand_index += 1
                self.selected_position = position
                self.stage = "inspect"
                return Command("click", position, "检查当前手牌")
            command = self.click_button(frame, ["战斗阶段", "进入战斗阶段"], "进入战斗阶段")
            if command:
                return command
            command = self.click_button(frame, ["结束回合"], "结束回合")
            if command:
                self.stage = "end_confirm"
            return command
        if frame.phase == "battle":
            attackers = [m for m in frame.own_monsters if m.get("attack") is not None and m.get("can_attack") and m["id"] not in self.attempted_attacks]
            for monster in sorted(attackers, key=lambda m: m["attack"], reverse=True):
                if frame.enemy_empty_confirmed:
                    self.attempted_attacks.add(monster["id"])
                    return Command("drag", tuple(monster["position"]), "直接攻击", tuple(self.config["direct_attack_position"]))
                targets = [m for m in frame.enemy_monsters if m.get("value") is not None and m.get("position_mode") in ("attack", "defense") and m["value"] < monster["attack"]]
                if targets:
                    enemy = min(targets, key=lambda m: m["value"])
                    self.attempted_attacks.add(monster["id"])
                    return Command("drag", tuple(monster["position"]), "攻击可击破的怪兽", tuple(enemy["position"]))
            command = self.click_button(frame, ["结束回合"], "结束回合")
            if command:
                self.stage = "end_confirm"
            return command
        return None


def selected_card(text: str) -> tuple[str, str, int | None]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    name = lines[0] if lines else ""
    compact = "".join(text.split())
    if "魔法" in compact and "装备" in compact:
        return name, "equip", None
    match = re.search(r"(?:等级|星级)[:：]?(\d{1,2})", compact)
    if "怪兽" in compact or "ATK/" in compact:
        return name, "monster", int(match[1]) if match else None
    return name, "unknown", None
