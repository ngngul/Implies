import random
from typing import Any, Dict, List, Tuple
from models import CodeCell, GameState, HubRequirement, SourceNode


def get_safe_builtins(upgrades: Dict[str, Any]) -> Dict[str, Any]:
    allowed: Dict[str, Any] = {
        "abs": abs,
        "round": round,
        "bool": bool,
        "isinstance": isinstance,
        "type": type,
        "True": True,
        "False": False,
        "None": None,
    }
    if upgrades.get("unlock_typecast"):
        allowed.update({"int": int, "float": float, "str": str})
    if upgrades.get("unlock_array"):
        allowed.update({
            "list": list,
            "tuple": tuple,
            "dict": dict,
            "len": len,
            "sum": sum,
            "max": max,
            "min": min,
            "range": range,
            "sorted": sorted,
        })
    return allowed


def execute_cell_code(cell: CodeCell, input_value: Any, upgrades: Dict[str, Any]) -> Tuple[bool, Any]:
    env: Dict[str, Any] = {"__builtins__": get_safe_builtins(upgrades)}
    try:
        exec(cell.code, env)
        fn = env.get("cell")
        if not callable(fn):
            raise ValueError("def cell(source): is not defined.")
        result = fn(input_value)
        cell.has_error = False
        cell.error_msg = ""
        cell.last_output = result
        return True, result
    except Exception as e:
        cell.has_error = True
        cell.error_msg = f"{type(e).__name__}: {e}"
        return False, None


def generate_source_value(src: SourceNode, upgrades: Dict[str, Any]) -> Tuple[bool, Any]:
    if src.mode == "custom" and upgrades.get("unlock_source_custom"):
        env: Dict[str, Any] = {"__builtins__": get_safe_builtins(upgrades), "random": random}
        try:
            exec(src.custom_code, env)
            fn = env.get("source")
            if not callable(fn):
                raise ValueError("def source(): is not defined.")
            val = fn()
            src.has_error = False
            src.error_msg = ""
            src.last_value = val
            return True, val
        except Exception as e:
            src.has_error = True
            src.error_msg = f"{type(e).__name__}: {e}"
            return False, None

    src.has_error = False
    src.error_msg = ""
    if src.mode == "randint_0_10":
        val = random.randint(0, 10)
    elif src.mode == "randint_neg_pos":
        val = random.randint(-20, 20)
    elif src.mode == "float_0_10":
        val = round(random.uniform(0.0, 10.0), 2)
    elif src.mode == "str_word":
        val = random.choice(["alpha", "beta", "code", "pipe", "node", "42"])
    elif src.mode == "list_int":
        val = [random.randint(1, 9) for _ in range(3)]
    else:
        val = random.randint(0, 10)

    src.last_value = val
    return True, val


def reroll_source_mode(src: SourceNode, upgrades: Dict[str, Any]) -> bool:
    if src.is_initial:
        return False
    modes = ["randint_0_10", "randint_neg_pos"]
    if upgrades.get("unlock_typecast"):
        modes.extend(["float_0_10", "str_word"])
    if upgrades.get("unlock_array"):
        modes.append("list_int")
    candidates = [m for m in modes if m != src.mode]
    if not candidates:
        candidates = modes
    src.mode = random.choice(candidates)
    return True


def generate_hub_requirement(
    req_id: str, stage: int, upgrades: Dict[str, Any], existing_descs: List[str]
) -> HubRequirement:
    pool: List[Tuple[str, str, Any]] = [
        ("Type == int", "type_check", "int"),
        ("Even int (x % 2 == 0)", "even_int", None),
        ("Int >= 5", "range_val", (5, 999999)),
    ]
    if upgrades.get("unlock_arithmetic"):
        pool.extend([
            ("Number in [10..50]", "range_val", (10, 50)),
            ("Number >= 100", "range_val", (100, 99999999)),
            ("Negative (< 0)", "range_val", (-99999999, -0.0001)),
        ])
    if upgrades.get("unlock_typecast"):
        pool.extend([
            ("Type == float", "type_check", "float"),
            ("Type == str", "type_check", "str"),
            ("String len >= 3", "min_len", 3),
        ])
    if upgrades.get("unlock_array"):
        pool.extend([
            ("Type == list", "type_check", "list"),
            ("Type == tuple", "type_check", "tuple"),
            ("Sequence len >= 3", "min_len", 3),
        ])

    available = [item for item in pool if item[0] not in existing_descs]
    if not available:
        target_num = random.randint(12, 99)
        desc = f"Exact == {target_num}"
        rule_type, param = "exact_val", target_num
    else:
        desc, rule_type, param = random.choice(available)

    if stage <= 1:
        target_count = 10
    else:
        mult = 2.0 + (stage - 2) * 0.1
        target_count = max(10, int(round(10 * mult)))

    return HubRequirement(
        req_id=req_id,
        desc=desc,
        rule_type=rule_type,
        param=param,
        target_count=target_count,
        current_count=0,
        stage=stage,
    )


def check_requirement(req: HubRequirement, value: Any) -> bool:
    try:
        if req.rule_type == "type_check":
            return type(value).__name__ == req.param
        if req.rule_type == "even_int":
            return isinstance(value, int) and not isinstance(value, bool) and (value % 2 == 0)
        if req.rule_type == "exact_val":
            return value == req.param
        if req.rule_type == "range_val":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                low, high = req.param
                return low <= value <= high
            return False
        if req.rule_type == "min_len":
            if hasattr(value, "__len__"):
                return len(value) >= req.param
            return False
    except Exception:
        return False
    return False


class GameEngine:
    def __init__(self, state: GameState):
        self.state = state
        self.packet_travel_time = 0.075

    def sync_hub_requirements(self):
        needed = len(self.state.sources)
        reqs = self.state.hub.requirements
        while len(reqs) < needed:
            idx = len(reqs)
            existing = [r.desc for r in reqs]
            reqs.append(generate_hub_requirement(f"req_{idx}", 1, self.state.upgrades, existing))
        while len(reqs) > needed:
            reqs.pop()

    def reroll_hub_requirement(self, idx: int) -> bool:
        if idx < 0 or idx >= len(self.state.hub.requirements):
            return False
        req = self.state.hub.requirements[idx]
        existing = [r.desc for i, r in enumerate(self.state.hub.requirements) if i != idx]
        new_req = generate_hub_requirement(req.req_id, req.stage, self.state.upgrades, existing)
        new_req.reroll_count = req.reroll_count
        self.state.hub.requirements[idx] = new_req
        return True

    def step(self, dt: float):
        self.sync_hub_requirements()
        overclock = float(self.state.upgrades.get("hidden_overclock", 1.0))

        for src in self.state.sources:
            effective_interval = max(0.1, src.interval) / max(0.1, overclock)
            src.timer += dt
            if src.timer >= effective_interval:
                src.timer %= effective_interval
                ok, val = generate_source_value(src, self.state.upgrades)
                if ok:
                    self._emit_from_node(src.id, val)

        for pipe in self.state.pipelines:
            if pipe.active_packet is not None:
                pipe.active_packet["progress"] += dt / self.packet_travel_time
                if pipe.active_packet["progress"] >= 1.0:
                    delivered_val = pipe.active_packet["value"]
                    pipe.active_packet = None
                    self._deliver_to_target(pipe.dst_id, pipe.dst_port, delivered_val)

    def _emit_from_node(self, node_id: str, value: Any):
        for pipe in self.state.pipelines:
            if pipe.src_id == node_id and pipe.active_packet is None:
                pipe.active_packet = {"value": value, "progress": 0.0}

    def _deliver_to_target(self, dst_id: str, dst_port: int, value: Any):
        if dst_id == self.state.hub.id:
            if 0 <= dst_port < len(self.state.hub.requirements):
                req = self.state.hub.requirements[dst_port]
                if check_requirement(req, value):
                    self.state.points += 1
                    req.current_count += 1
                    if req.current_count >= req.target_count:
                        self.state.points += req.stage * 5
                        existing = [r.desc for r in self.state.hub.requirements if r.req_id != req.req_id]
                        next_req = generate_hub_requirement(
                            req.req_id, req.stage + 1, self.state.upgrades, existing
                        )
                        next_req.reroll_count = req.reroll_count
                        self.state.hub.requirements[dst_port] = next_req
            return

        for cell in self.state.cells:
            if cell.id == dst_id:
                ok, out_val = execute_cell_code(cell, value, self.state.upgrades)
                if ok:
                    self._emit_from_node(cell.id, out_val)
                return