from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SAVE_FILE_PATH = "savegame.cpi"
CELL_CODE_DIR = "codes/cell"
SOURCE_CODE_DIR = "codes/source"

UPGRADE_TREE = [
    ("unlock_arithmetic", "1. Arithmetic (+ - * / %)", 120, None),
    ("unlock_typecast", "2. Typecast (int/float/str)", 250, "unlock_arithmetic"),
    ("unlock_add_source", "3. Add Source & Reroll", 500, "unlock_typecast"),
    ("unlock_array", "4. Array (list/tuple/sum)", 1200, "unlock_add_source"),
    ("unlock_source_custom", "5. Custom Source Code", 3000, "unlock_array"),
    ("unlock_add_cell", "Bonus. Unlock Add Code Cell", 50, None),
]


@dataclass
class SourceNode:
    id: str
    name: str
    x: float
    y: float
    interval: float = 1.0
    speed_level: int = 0
    reroll_count: int = 0
    mode: str = "randint_0_10"
    custom_code: str = "def source():\n    import random\n    return random.randint(0, 10)\n"
    is_initial: bool = False
    timer: float = 0.0
    last_value: Any = None
    has_error: bool = False
    error_msg: str = ""

    def get_speed_cost(self) -> int:
        cost = 25.0
        for i in range(self.speed_level):
            cost *= (2.0 + i * 0.1)
        return int(round(cost))

    def get_reroll_cost(self) -> int:
        cost = 40.0
        for i in range(self.reroll_count):
            cost *= (2.0 + i * 0.1)
        return int(round(cost))


@dataclass
class CodeCell:
    id: str
    name: str
    x: float
    y: float
    code: str = "def cell(source):\n    return source\n"
    has_error: bool = False
    error_msg: str = ""
    last_output: Any = None


@dataclass
class HubRequirement:
    req_id: str
    desc: str
    rule_type: str
    param: Any
    target_count: int = 10
    current_count: int = 0
    stage: int = 1
    reroll_count: int = 0

    def get_reroll_cost(self) -> int:
        cost = 40.0
        for i in range(self.reroll_count):
            cost *= (2.0 + i * 0.1)
        return int(round(cost))


@dataclass
class HubNode:
    id: str = "hub_1"
    x: float = 220.0
    y: float = 0.0
    requirements: List[HubRequirement] = field(default_factory=list)


@dataclass
class Pipeline:
    id: str
    src_id: str
    src_port: int
    dst_id: str
    dst_port: int
    active_packet: Optional[Dict[str, Any]] = None


@dataclass
class GameState:
    points: int = 0
    sources: List[SourceNode] = field(default_factory=list)
    cells: List[CodeCell] = field(default_factory=list)
    hub: HubNode = field(default_factory=HubNode)
    pipelines: List[Pipeline] = field(default_factory=list)
    upgrades: Dict[str, Any] = field(default_factory=lambda: {
        "unlock_add_cell": False,
        "unlock_arithmetic": False,
        "unlock_typecast": False,
        "unlock_add_source": False,
        "unlock_array": False,
        "unlock_source_custom": False,
        "unlock_reroll": False,
        "source_add_count": 0,
        "cell_add_count": 0,
        "hidden_overclock": 1.0,
    })
    save_to_file: bool = False
    autosave_interval: int = 30

    def get_next_source_cost(self) -> int:
        base_table = [1000, 1500, 3000, 7500]
        cnt = self.upgrades.get("source_add_count", 0)
        if cnt < len(base_table):
            return base_table[cnt]
        return int(base_table[-1] * (2.5 ** (cnt - len(base_table) + 1)))


def ensure_default_nodes(state: GameState) -> GameState:
    if not state.sources:
        state.sources.append(
            SourceNode(
                id="src_1",
                name="source_1",
                x=-220.0,
                y=0.0,
                interval=1.0,
                mode="randint_0_10",
                is_initial=True,
            )
        )
    if not state.cells:
        state.cells.append(
            CodeCell(
                id="cell_1",
                name="cell_1",
                x=0.0,
                y=0.0,
                code="def cell(source):\n    return source\n",
            )
        )
    state.hub.x = 220.0
    state.hub.y = 0.0
    if not state.hub.requirements:
        state.hub.requirements.append(
            HubRequirement(
                req_id="req_0",
                desc="Type == int",
                rule_type="type_check",
                param="int",
                target_count=10,
                current_count=0,
                stage=1,
            )
        )
    if not state.pipelines:
        first_src = state.sources[0].id
        first_cell = state.cells[0].id
        state.pipelines.append(
            Pipeline(id="pipe_1", src_id=first_src, src_port=0, dst_id=first_cell, dst_port=0)
        )
        state.pipelines.append(
            Pipeline(id="pipe_2", src_id=first_cell, src_port=0, dst_id=state.hub.id, dst_port=0)
        )
    return state


def create_initial_state() -> GameState:
    state = GameState(points=0)
    return ensure_default_nodes(state)
