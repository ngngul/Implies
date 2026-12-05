import json
from pathlib import Path
from typing import Any, Dict

from models import UPGRADE_TREE, CodeCell, GameState, HubRequirement, Pipeline, SourceNode

SAVE_PATH = Path("savegame.json")

UPGRADE_CATALOG: Dict[str, Dict[str, Any]] = {
    "unlock_arithmetic": {
        "name": "사칙연산",
        "description": "더하기 빼기 곱하기 나누기 그리고 나머지",
        "unlocks": ["+", "-", "*", "/", "%"],
    },
    "unlock_typecast": {
        "name": "타입 캐스팅",
        "description": "정수 실수 문자열 변환 함수 해금",
        "unlocks": ["int()", "float()", "str()"],
    },
    "unlock_array": {
        "name": "배열 및 집계",
        "description": "리스트 튜플 생성 및 집계 함수 해금",
        "unlocks": ["list()", "tuple()", "sum()", "max()", "min()", "len()"],
    },
    "unlock_add_source": {
        "name": "소스 노드 추가",
        "description": "새로운 소스 노드 생성 및 리롤 기능 해금",
        "unlocks": ["+ Source", "Reroll"],
    },
    "unlock_reroll": {
        "name": "허브 리롤",
        "description": "허브 요구사항 리롤 기능 해금",
        "unlocks": ["Hub Reroll"],
    },
    "unlock_source_custom": {
        "name": "소스 커스텀 코드",
        "description": "소스 노드 def source() 직접 작성 기능 해금",
        "unlocks": ["def source()"],
    },
    "unlock_add_cell": {
        "name": "코드 셀 추가",
        "description": "새로운 코드 셀 노드 추가 기능 해금",
        "unlocks": ["+ Code Cell"],
    },
}


def serialize_upgrades_for_save(upgrades: Dict[str, Any]) -> Dict[str, Any]:
    serialized: Dict[str, Any] = {}
    all_keys = set(upgrades.keys()) | {item[0] for item in UPGRADE_TREE}

    for key in all_keys:
        val = upgrades.get(key, False)
        if isinstance(val, dict):
            unlocked = bool(val.get("unlocked", True))
            if not unlocked:
                continue
            base = UPGRADE_CATALOG.get(
                key,
                {
                    "name": val.get("name", key),
                    "description": val.get("description", ""),
                    "unlocks": val.get("unlocks", []),
                },
            )
            serialized[key] = {
                "name": base["name"],
                "description": base["description"],
                "unlocks": list(base["unlocks"]),
            }
        elif bool(val):
            base = UPGRADE_CATALOG.get(
                key,
                {
                    "name": key,
                    "description": "",
                    "unlocks": [],
                },
            )
            serialized[key] = {
                "name": base["name"],
                "description": base["description"],
                "unlocks": list(base["unlocks"]),
            }
    return serialized


def restore_upgrades_from_save(raw_upgrades: Any, default_upgrades: Dict[str, Any]) -> Dict[str, Any]:
    restored = dict(default_upgrades)
    if not isinstance(raw_upgrades, dict):
        return restored

    for key, val in raw_upgrades.items():
        if isinstance(val, dict):
            restored[key] = bool(val.get("unlocked", True))
        else:
            restored[key] = bool(val)
    return restored


def refresh_cell_from_file(cell: CodeCell) -> bool:
    path = Path("./codes/cell") / f"{cell.name}.py"
    if not path.exists():
        return False
    cell.code = path.read_text(encoding="utf-8")
    cell.has_error = False
    cell.error_msg = ""
    return True


def refresh_source_from_file(src: SourceNode) -> bool:
    path = Path("./codes/source") / f"{src.name}.py"
    if not path.exists():
        return False
    src.custom_code = path.read_text(encoding="utf-8")
    src.mode = "custom"
    src.has_error = False
    src.error_msg = ""
    return True


def sync_files_from_state(state: GameState):
    cell_dir = Path("./codes/cell")
    src_dir = Path("./codes/source")
    cell_dir.mkdir(parents=True, exist_ok=True)
    src_dir.mkdir(parents=True, exist_ok=True)

    for cell in state.cells:
        (cell_dir / f"{cell.name}.py").write_text(cell.code, encoding="utf-8")
    for src in state.sources:
        if src.mode == "custom" or src.custom_code:
            (src_dir / f"{src.name}.py").write_text(src.custom_code, encoding="utf-8")


def save_game(state: GameState, path: Path = SAVE_PATH):
    if state.save_to_file:
        sync_files_from_state(state)

    payload = {
        "points": state.points,
        "save_to_file": state.save_to_file,
        "autosave_interval": state.autosave_interval,
        "upgrades": serialize_upgrades_for_save(state.upgrades),
        "sources": [
            {
                "id": s.id,
                "name": s.name,
                "x": s.x,
                "y": s.y,
                "interval": s.interval,
                "mode": s.mode,
                "last_value": s.last_value,
                "is_initial": s.is_initial,
                "speed_level": s.speed_level,
                "reroll_count": s.reroll_count,
                "custom_code": s.custom_code,
                "has_error": s.has_error,
                "error_msg": s.error_msg,
            }
            for s in state.sources
        ],
        "cells": [
            {
                "id": c.id,
                "name": c.name,
                "x": c.x,
                "y": c.y,
                "code": c.code,
                "last_output": c.last_output,
                "has_error": c.has_error,
                "error_msg": c.error_msg,
            }
            for c in state.cells
        ],
        "pipelines": [
            {
                "id": p.id,
                "src_id": p.src_id,
                "src_port": p.src_port,
                "dst_id": p.dst_id,
                "dst_port": p.dst_port,
            }
            for p in state.pipelines
        ],
        "hub": {
            "id": state.hub.id,
            "x": state.hub.x,
            "y": state.hub.y,
            "requirements": [
                {
                    "req_id": r.req_id,
                    "desc": r.desc,
                    "rule_type": r.rule_type,
                    "param": r.param,
                    "target_count": r.target_count,
                    "current_count": r.current_count,
                    "stage": r.stage,
                    "reroll_count": r.reroll_count,
                }
                for r in state.hub.requirements
            ],
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_game(state: GameState, path: Path = SAVE_PATH) -> bool:
    if not path.exists():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    state.points = data.get("points", state.points)
    state.save_to_file = data.get("save_to_file", state.save_to_file)
    state.autosave_interval = data.get("autosave_interval", state.autosave_interval)
    state.upgrades = restore_upgrades_from_save(data.get("upgrades"), state.upgrades)

    if "sources" in data:
        state.sources = [
            SourceNode(
                id=s["id"],
                name=s["name"],
                x=s.get("x", -220.0),
                y=s.get("y", 0.0),
                interval=s.get("interval", 1.0),
                mode=s.get("mode", "int"),
                last_value=s.get("last_value", 0),
                is_initial=s.get("is_initial", False),
                speed_level=s.get("speed_level", 0),
                reroll_count=s.get("reroll_count", 0),
                custom_code=s.get("custom_code", "def source():\n    return 1\n"),
                has_error=s.get("has_error", False),
                error_msg=s.get("error_msg", ""),
            )
            for s in data["sources"]
        ]

    if "cells" in data:
        state.cells = [
            CodeCell(
                id=c["id"],
                name=c["name"],
                x=c.get("x", 0.0),
                y=c.get("y", 0.0),
                code=c.get("code", "def cell(source):\n    return source\n"),
                last_output=c.get("last_output", None),
                has_error=c.get("has_error", False),
                error_msg=c.get("error_msg", ""),
            )
            for c in data["cells"]
        ]

    if "pipelines" in data:
        state.pipelines = [
            Pipeline(
                id=p["id"],
                src_id=p["src_id"],
                src_port=p.get("src_port", 0),
                dst_id=p["dst_id"],
                dst_port=p.get("dst_port", 0),
            )
            for p in data["pipelines"]
        ]

    if "hub" in data:
        hub_data = data["hub"]
        state.hub.id = hub_data.get("id", state.hub.id)
        state.hub.x = hub_data.get("x", state.hub.x)
        state.hub.y = hub_data.get("y", state.hub.y)

        state.hub.requirements = [
            HubRequirement(
                req_id=r.get("req_id", f"req_{idx}"),
                desc=r.get("desc", "Type == int"),
                rule_type=r.get("rule_type", r.get("req_type", "type_check")),
                param=r.get("param", "int"),
                target_count=r.get("target_count", 10),
                current_count=r.get("current_count", 0),
                stage=r.get("stage", 1),
                reroll_count=r.get("reroll_count", 0),
            )
            for idx, r in enumerate(hub_data.get("requirements", []))
        ]

    return True
