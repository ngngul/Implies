import math
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext
from typing import Any, Dict, List, Optional, Tuple

from engine import GameEngine, reroll_source_mode
from models import UPGRADE_TREE, CodeCell, GameState, Pipeline, SourceNode
from save_codec import (
    refresh_cell_from_file,
    refresh_source_from_file,
    save_game,
    sync_files_from_state,
)


class NodeButton(tk.Button):
    """tk.Button을 상속한 캔버스 노드 위젯 (내부 버튼 이벤트/command 및 hover 피드백 사용)"""

    def __init__(
        self,
        parent: tk.Misc,
        kind: str,
        node_id: str,
        on_select,
        on_drag_start,
        on_drag_move,
        on_drag_end,
        on_hover_change,
        **kwargs,
    ):
        self.kind = kind
        self.node_id = node_id
        self._on_select = on_select
        self._on_drag_start = on_drag_start
        self._on_drag_move = on_drag_move
        self._on_drag_end = on_drag_end
        self._on_hover_change = on_hover_change

        super().__init__(parent, command=self._handle_button_click, **kwargs)

        self.bind("<Enter>", self._handle_enter, add="+")
        self.bind("<Leave>", self._handle_leave, add="+")
        self.bind("<ButtonPress-1>", self._handle_press, add="+")
        self.bind("<B1-Motion>", self._handle_motion, add="+")
        self.bind("<ButtonRelease-1>", self._handle_release, add="+")

    def _handle_enter(self, _event):
        self._on_hover_change(self.kind, self.node_id, True)

    def _handle_leave(self, _event):
        self._on_hover_change(self.kind, self.node_id, False)

    def _handle_button_click(self):
        self._on_select(self.kind, self.node_id)

    def _handle_press(self, event):
        self._on_drag_start(self.kind, self.node_id, event)

    def _handle_motion(self, event):
        self._on_drag_move(self.kind, self.node_id, event)

    def _handle_release(self, event):
        self._on_drag_end(self.kind, self.node_id, event)


class GameUI:
    def __init__(self, state: GameState, engine: GameEngine):
        self.state = state
        self.engine = engine

        self.lbl_points: Optional[tk.Label] = None
        self.btn_connect: Optional[tk.Button] = None
        self.btn_add_source: Optional[tk.Button] = None
        self.lbl_status: Optional[tk.Label] = None
        self._live_source_label: Optional[tk.Label] = None
        self._live_hub_labels: List[Tuple[int, tk.Label]] = []
        self._upgrade_win: Optional[tk.Toplevel] = None
        self._settings_win: Optional[tk.Toplevel] = None

        self.root = tk.Tk()
        self.root.title("Code Pipeline Incremental")
        self.root.geometry("1280x760")
        self.root.minsize(1080, 680)
        self.root.configure(bg="#181A20")

        self._build_top_bar()

        self.body_frame = tk.Frame(self.root, bg="#181A20")
        self.body_frame.pack(fill=tk.BOTH, expand=True)

        self.canvas_frame = tk.Frame(self.body_frame, bg="#121418")
        self.canvas_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tk_canvas = tk.Canvas(self.canvas_frame, bg="#121418", highlightthickness=0)
        self.tk_canvas.pack(fill=tk.BOTH, expand=True)

        self.right_panel = tk.Frame(self.body_frame, width=360, bg="#1E212B", padx=12, pady=12)
        self.right_panel.pack(side=tk.RIGHT, fill=tk.Y)
        self.right_panel.pack_propagate(False)

        self.cam_x: float = 0.0
        self.cam_y: float = 0.0
        self.pan_step: float = 28.0
        self.panning_canvas: bool = False
        self.last_pan_screen: Tuple[int, int] = (0, 0)

        self.selected_kind: Optional[str] = "cell"
        self.selected_id: Optional[str] = "cell_1"
        self._rendered_panel_key: Optional[Tuple[Optional[str], Optional[str]]] = None
        self.active_editor: Optional[scrolledtext.ScrolledText] = None

        self.hovered_node: Optional[Tuple[str, str]] = None
        self.hovered_port: Optional[Tuple[str, str, int]] = None
        self.hovered_pipe_id: Optional[str] = None

        self.connect_mode: bool = False
        self.pending_src_port: Optional[Tuple[str, int]] = None
        self.dragging_node: Optional[Tuple[str, str]] = None
        self.drag_last_root_xy: Tuple[int, int] = (0, 0)

        self.node_buttons: Dict[Tuple[str, str], NodeButton] = {}
        self.node_windows: Dict[Tuple[str, str], int] = {}
        self.port_circles: List[Dict[str, Any]] = []
        self.pipe_segments: List[Dict[str, Any]] = []

        self._bind_events()
        self.refresh_right_panel(force=True)

    def _center_window(self, win: tk.Toplevel, width: int, height: int):
        win.withdraw()
        self.root.update_idletasks()
        win.update_idletasks()

        root_x = self.root.winfo_x()
        root_y = self.root.winfo_y()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()

        if root_w > 10 and root_h > 10:
            pos_x = root_x + (root_w - width) // 2
            pos_y = root_y + (root_h - height) // 2
        else:
            screen_w = win.winfo_screenwidth()
            screen_h = win.winfo_screenheight()
            pos_x = (screen_w - width) // 2
            pos_y = (screen_h - height) // 2

        pos_x = max(0, pos_x)
        pos_y = max(0, pos_y)
        win.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        win.deiconify()
        win.lift()

    def _set_status(self, msg: str):
        if self.lbl_status is not None and self.lbl_status.winfo_exists():
            self.lbl_status.configure(text=msg)

    def _build_top_bar(self):
        top = tk.Frame(self.root, height=46, bg="#222632", padx=10, pady=6)
        top.pack(side=tk.TOP, fill=tk.X)

        self.lbl_points = tk.Label(
            top, text="Points: 0", fg="#4ADE80", bg="#222632", font=("Consolas", 13, "bold")
        )
        self.lbl_points.pack(side=tk.LEFT, padx=(4, 14))

        self.btn_connect = tk.Button(
            top,
            text="Connect Pipeline",
            bg="#3B82F6",
            fg="white",
            activebackground="#2563EB",
            font=("Arial", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            command=self.toggle_connect_mode,
        )
        self.btn_connect.pack(side=tk.LEFT, padx=3)

        tk.Button(
            top,
            text="+ Code Cell (100P)",
            bg="#334155",
            fg="white",
            font=("Arial", 9),
            relief=tk.FLAT,
            padx=8,
            command=self.buy_code_cell,
        ).pack(side=tk.LEFT, padx=3)

        self.btn_add_source = tk.Button(
            top,
            text="+ Source Node",
            bg="#334155",
            fg="white",
            font=("Arial", 9),
            relief=tk.FLAT,
            padx=8,
            command=self.buy_source_node,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            top,
            text="Upgrade Lab",
            bg="#7C3AED",
            fg="white",
            font=("Arial", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            command=self.open_upgrades_window,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            top,
            text="Reset View",
            bg="#334155",
            fg="white",
            font=("Arial", 9),
            relief=tk.FLAT,
            padx=8,
            command=self.reset_camera,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            top,
            text="Settings / Save",
            bg="#475569",
            fg="white",
            font=("Arial", 9),
            relief=tk.FLAT,
            padx=10,
            command=self.open_settings_window,
        ).pack(side=tk.RIGHT, padx=4)

        self.lbl_status = tk.Label(
            top,
            text="WASD/Arrows or Drag BG: Pan | Click Pipe + Del: Delete Pipe",
            fg="#94A3B8",
            bg="#222632",
            font=("Arial", 8),
        )
        self.lbl_status.pack(side=tk.RIGHT, padx=10)

    def _bind_events(self):
        self.tk_canvas.bind("<Button-1>", self.on_canvas_click, add="+")
        self.tk_canvas.bind("<B1-Motion>", self.on_canvas_drag, add="+")
        self.tk_canvas.bind("<ButtonRelease-1>", self.on_canvas_release, add="+")
        self.tk_canvas.bind("<Motion>", self.on_canvas_hover, add="+")
        self.tk_canvas.bind("<Leave>", self.on_canvas_leave, add="+")

        for seq in ("<Delete>", "<BackSpace>", "<KeyPress-Delete>", "<KeyPress-BackSpace>"):
            self.root.bind_all(seq, self.on_delete_key, add="+")

        key_map = [
            ("<w>", 0.0, -1.0), ("<W>", 0.0, -1.0), ("<Up>", 0.0, -1.0),
            ("<s>", 0.0, 1.0),  ("<S>", 0.0, 1.0),  ("<Down>", 0.0, 1.0),
            ("<a>", 1.0, 0.0),  ("<A>", 1.0, 0.0),  ("<Left>", 1.0, 0.0),
            ("<d>", -1.0, 0.0), ("<D>", -1.0, 0.0), ("<Right>", -1.0, 0.0),
        ]
        for seq, dx, dy in key_map:
            self.root.bind(seq, lambda _e, mx=dx, my=dy: self._pan_by_key(mx, my), add="+")

    def _show_error_detail_dialog(self, title: str, msg: str):
        self._set_status(f"Error Detail [{title}]: {msg}")
        messagebox.showerror(f"Node Error - {title}", msg or "No error message recorded.", parent=self.root)

    def reset_camera(self):
        self.cam_x = 0.0
        self.cam_y = 0.0
        self._set_status("Camera view reset to (0, 0).")

    def _pan_by_key(self, dx: float, dy: float):
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Text, tk.Entry)):
            return
        self.cam_x += dx * self.pan_step
        self.cam_y += dy * self.pan_step

    def _world_to_canvas_px(self, wx: float, wy: float) -> Tuple[float, float]:
        w = max(1.0, float(self.tk_canvas.winfo_width()))
        h = max(1.0, float(self.tk_canvas.winfo_height()))
        sx = wx + self.cam_x
        sy = wy + self.cam_y
        px = (w * 0.5) + sx
        py = (h * 0.5) - sy
        return px, py

    def on_node_hover_change(self, kind: str, node_id: str, is_hover: bool):
        if is_hover:
            self.hovered_node = (kind, node_id)
            self.hovered_port = None
            self.hovered_pipe_id = None
        elif self.hovered_node == (kind, node_id):
            self.hovered_node = None

    def on_node_selected(self, kind: str, node_id: str):
        self.selected_kind = kind
        self.selected_id = node_id
        self.panning_canvas = False
        self._set_status(f"Selected [{kind}:{node_id}]")
        self.refresh_right_panel(force=True)

    def on_node_drag_start(self, kind: str, node_id: str, event):
        self.selected_kind = kind
        self.selected_id = node_id
        self.dragging_node = (kind, node_id)
        self.drag_last_root_xy = (event.x_root, event.y_root)
        self.panning_canvas = False

    def on_node_drag_move(self, kind: str, node_id: str, event):
        if self.dragging_node != (kind, node_id):
            return
        dx = float(event.x_root - self.drag_last_root_xy[0])
        dy = float(event.y_root - self.drag_last_root_xy[1])
        self.drag_last_root_xy = (event.x_root, event.y_root)
        self._move_node_by_delta(kind, node_id, dx, -dy)

    def on_node_drag_end(self, _kind: str, _node_id: str, _event):
        self.dragging_node = None

    def _move_node_by_delta(self, kind: str, node_id: str, dx: float, dy: float):
        if kind == "source":
            for s in self.state.sources:
                if s.id == node_id:
                    s.x += dx
                    s.y += dy
        elif kind == "cell":
            for c in self.state.cells:
                if c.id == node_id:
                    c.x += dx
                    c.y += dy
        elif kind == "hub":
            self.state.hub.x += dx
            self.state.hub.y += dy

    def _get_or_create_node_button(
        self,
        kind: str,
        node_id: str,
        text: str,
        bg: str,
        fg: str,
        border_color: str,
        is_hovered: bool,
    ) -> NodeButton:
        key = (kind, node_id)
        btn = self.node_buttons.get(key)
        if btn is None or not btn.winfo_exists():
            btn = NodeButton(
                self.tk_canvas,
                kind=kind,
                node_id=node_id,
                on_select=self.on_node_selected,
                on_drag_start=self.on_node_drag_start,
                on_drag_move=self.on_node_drag_move,
                on_drag_end=self.on_node_drag_end,
                on_hover_change=self.on_node_hover_change,
                font=("Consolas", 8, "bold"),
                relief=tk.SOLID,
                justify=tk.CENTER,
                cursor="hand2",
            )
            self.node_buttons[key] = btn

        effective_border = "#FFFFFF" if is_hovered else border_color
        btn.configure(
            text=text,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            bd=3 if is_hovered else 2,
            highlightthickness=3 if is_hovered else 2,
            highlightbackground=effective_border,
            highlightcolor=effective_border,
        )
        return btn

    def _sync_node_buttons(self, desired_items: List[Tuple[str, str, float, float, int, int, NodeButton]]):
        active_set = {(k, nid) for k, nid, _, _, _, _, _ in desired_items}

        for stale_key in list(self.node_buttons.keys()):
            if stale_key not in active_set:
                win_id = self.node_windows.pop(stale_key, None)
                if win_id is not None:
                    self.tk_canvas.delete(win_id)
                btn = self.node_buttons.pop(stale_key, None)
                if btn is not None and btn.winfo_exists():
                    btn.destroy()

        for kind, node_id, px, py, w_px, h_px, btn in desired_items:
            key = (kind, node_id)
            win_id = self.node_windows.get(key)
            if win_id is None:
                win_id = self.tk_canvas.create_window(
                    px, py, window=btn, anchor=tk.CENTER, width=w_px, height=h_px
                )
                self.node_windows[key] = win_id
            else:
                self.tk_canvas.coords(win_id, px, py)
                self.tk_canvas.itemconfigure(win_id, width=w_px, height=h_px)

    def toggle_connect_mode(self):
        self.connect_mode = not self.connect_mode
        self.pending_src_port = None
        if self.connect_mode:
            if self.btn_connect is not None and self.btn_connect.winfo_exists():
                self.btn_connect.configure(bg="#F59E0B", text="Connecting... (Click OUT)")
            self._set_status("Click an output port (blue circle) to start.")
        else:
            if self.btn_connect is not None and self.btn_connect.winfo_exists():
                self.btn_connect.configure(bg="#3B82F6", text="Connect Pipeline")
            self._set_status("Connection mode disabled.")

    def on_canvas_click(self, event):
        self.tk_canvas.focus_set()
        cx, cy = float(event.x), float(event.y)

        if self.connect_mode:
            for p in self.port_circles:
                if math.hypot(cx - p["px"], cy - p["py"]) <= p["r"] + 8:
                    if p["direction"] == "out" and self.pending_src_port is None:
                        self.pending_src_port = (p["node_id"], p["port_idx"])
                        if self.btn_connect is not None and self.btn_connect.winfo_exists():
                            self.btn_connect.configure(text="Connecting... (Click IN)")
                        self._set_status(f"From [{p['node_id']}] OUT -> Click target IN port.")
                        return
                    elif p["direction"] == "in" and self.pending_src_port is not None:
                        src_id, src_port = self.pending_src_port
                        dst_id, dst_port = p["node_id"], p["port_idx"]
                        if src_id != dst_id:
                            self._create_pipeline(src_id, src_port, dst_id, dst_port)
                        else:
                            self._set_status("Cannot connect a node to itself.")
                        self.toggle_connect_mode()
                        return
            return

        for seg in self.pipe_segments:
            if self._dist_to_segment(cx, cy, seg["px1"], seg["py1"], seg["px2"], seg["py2"]) <= 10.0:
                self.selected_kind = "pipeline"
                self.selected_id = seg["id"]
                self.dragging_node = None
                self.panning_canvas = False
                self._set_status(f"Selected pipeline [{seg['id']}] — Press Del/Backspace to delete")
                self.refresh_right_panel(force=True)
                return

        self.selected_kind = None
        self.selected_id = None
        self.dragging_node = None
        self.panning_canvas = True
        self.last_pan_screen = (event.x, event.y)
        self._set_status("Canvas background selected.")
        self.refresh_right_panel(force=True)

    def on_canvas_drag(self, event):
        if self.connect_mode:
            return

        if self.panning_canvas:
            dx = event.x - self.last_pan_screen[0]
            dy = event.y - self.last_pan_screen[1]
            self.cam_x += dx
            self.cam_y -= dy
            self.last_pan_screen = (event.x, event.y)

    def on_canvas_release(self, _event):
        self.dragging_node = None
        self.panning_canvas = False

    def on_canvas_hover(self, event):
        cx, cy = float(event.x), float(event.y)
        self.hovered_node = None
        self.hovered_port = None
        self.hovered_pipe_id = None

        for p in self.port_circles:
            if math.hypot(cx - p["px"], cy - p["py"]) <= p["r"] + 7:
                self.hovered_port = (p["node_id"], p["direction"], p["port_idx"])
                return

        for seg in self.pipe_segments:
            if self._dist_to_segment(cx, cy, seg["px1"], seg["py1"], seg["px2"], seg["py2"]) <= 10.0:
                self.hovered_pipe_id = seg["id"]
                return

    def on_canvas_leave(self, _event):
        self.hovered_node = None
        self.hovered_port = None
        self.hovered_pipe_id = None

    def on_delete_key(self, _event):
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Text, tk.Entry)):
            return None

        if self.selected_kind == "pipeline" and self.selected_id:
            before = len(self.state.pipelines)
            pid = self.selected_id
            self.state.pipelines = [p for p in self.state.pipelines if p.id != pid]
            if len(self.state.pipelines) < before:
                self._set_status(f"Deleted pipeline [{pid}].")
                self.selected_kind = None
                self.selected_id = None
                if self.hovered_pipe_id == pid:
                    self.hovered_pipe_id = None
                self.refresh_right_panel(force=True)
            return "break"

        if self.selected_kind == "cell" and self.selected_id:
            if len(self.state.cells) <= 1:
                self._set_status("At least 1 code cell must remain.")
                return "break"
            cid = self.selected_id
            self.state.cells = [c for c in self.state.cells if c.id != cid]
            self.state.pipelines = [p for p in self.state.pipelines if p.src_id != cid and p.dst_id != cid]
            self.selected_kind = None
            self.selected_id = None
            self._set_status(f"Deleted code cell [{cid}].")
            self.refresh_right_panel(force=True)
            return "break"

        if self.selected_kind == "source" and self.selected_id:
            target = next((s for s in self.state.sources if s.id == self.selected_id), None)
            if target and target.is_initial:
                self._set_status("Initial source node cannot be deleted.")
                return "break"
            if target:
                sid = target.id
                self.state.sources = [s for s in self.state.sources if s.id != sid]
                self.state.pipelines = [p for p in self.state.pipelines if p.src_id != sid and p.dst_id != sid]
                self.engine.sync_hub_requirements()
                self.selected_kind = None
                self.selected_id = None
                self._set_status(f"Deleted source node [{sid}].")
                self.refresh_right_panel(force=True)
            return "break"

        return None

    def _create_pipeline(self, src_id: str, src_port: int, dst_id: str, dst_port: int):
        replaced = [
            p for p in self.state.pipelines if p.dst_id == dst_id and p.dst_port == dst_port
        ]
        self.state.pipelines = [
            p for p in self.state.pipelines if not (p.dst_id == dst_id and p.dst_port == dst_port)
        ]
        new_id = f"pipe_{int(time.time() * 1000) % 100000}"
        new_pipe = Pipeline(new_id, src_id, src_port, dst_id, dst_port)
        self.state.pipelines.append(new_pipe)
        self.selected_kind = "pipeline"
        self.selected_id = new_id
        if replaced:
            self._set_status(f"Rewired -> {dst_id} (port {dst_port}): {src_id} -> {dst_id}")
        else:
            self._set_status(f"Connected: {src_id} -> {dst_id}")

    @staticmethod
    def _dist_to_segment(px, py, x1, y1, x2, y2) -> float:
        dx, dy = x2 - x1, y2 - y1
        if dx == 0 and dy == 0:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def buy_code_cell(self):
        if not self.state.upgrades.get("unlock_add_cell"):
            messagebox.showinfo("Locked", "Unlock 'Bonus. Unlock Add Code Cell' in Upgrade Lab first.")
            return
        if self.state.points < 100:
            messagebox.showwarning("Insufficient Points", "Adding a Code Cell costs 100 points.")
            return
        self.state.points -= 100
        idx = len(self.state.cells) + 1
        self.state.upgrades["cell_add_count"] = self.state.upgrades.get("cell_add_count", 0) + 1
        new_cell = CodeCell(
            id=f"cell_{int(time.time() * 1000) % 10000}",
            name=f"cell_{idx}",
            x=-30.0 + ((idx - 1) % 3) * 25,
            y=-110.0 * (((idx - 1) % 3) + 1),
        )
        self.state.cells.append(new_cell)
        if self.state.save_to_file:
            sync_files_from_state(self.state)
        self.selected_kind = "cell"
        self.selected_id = new_cell.id
        self.refresh_right_panel(force=True)

    def buy_source_node(self):
        if not self.state.upgrades.get("unlock_add_source"):
            messagebox.showinfo("Locked", "Unlock '3. Add Source & Reroll' in Upgrade Lab first.")
            return
        cost = self.state.get_next_source_cost()
        if self.state.points < cost:
            messagebox.showwarning("Insufficient Points", f"Adding a Source Node costs {cost} points.")
            return
        self.state.points -= cost
        idx = len(self.state.sources) + 1
        self.state.upgrades["source_add_count"] = self.state.upgrades.get("source_add_count", 0) + 1
        new_src = SourceNode(
            id=f"src_{int(time.time() * 1000) % 10000}",
            name=f"source_{idx}",
            x=-220.0,
            y=-120.0 * (idx - 1),
            interval=1.0,
            is_initial=False,
        )
        self.state.sources.append(new_src)
        self.engine.sync_hub_requirements()
        if self.state.save_to_file:
            sync_files_from_state(self.state)
        self.selected_kind = "source"
        self.selected_id = new_src.id
        self.refresh_right_panel(force=True)

    @staticmethod
    def _format_source_info(src: SourceNode) -> str:
        return (
            f"- Interval: {src.interval:.2f}s / emit (min 0.10s)\n"
            f"- Mode: {src.mode}\n"
            f"- Last Value: {repr(src.last_value)}\n"
            f"- Lock Rule: {'Initial Source (No Reroll)' if src.is_initial else 'Rerollable'}"
        )

    def _sync_live_inspector(self):
        if self.selected_kind == "source" and self._live_source_label is not None:
            if self._live_source_label.winfo_exists():
                src = next((s for s in self.state.sources if s.id == self.selected_id), None)
                if src:
                    self._live_source_label.configure(text=self._format_source_info(src))
        elif self.selected_kind == "hub" and self._live_hub_labels:
            for idx, lbl in self._live_hub_labels:
                if lbl.winfo_exists() and 0 <= idx < len(self.state.hub.requirements):
                    req = self.state.hub.requirements[idx]
                    lbl.configure(text=f"Progress: {req.current_count} / {req.target_count} (Stage {req.stage})")

    def refresh_right_panel(self, force: bool = False):
        key = (self.selected_kind, self.selected_id)
        if not force and key == self._rendered_panel_key:
            return
        self._rendered_panel_key = key
        self.active_editor = None
        self._live_source_label = None
        self._live_hub_labels = []

        for widget in self.right_panel.winfo_children():
            widget.destroy()

        if self.selected_kind == "cell":
            cell = next((c for c in self.state.cells if c.id == self.selected_id), None)
            if cell:
                self._render_cell_editor(cell)
                return

        if self.selected_kind == "source":
            src = next((s for s in self.state.sources if s.id == self.selected_id), None)
            if src:
                self._render_source_inspector(src)
                return

        if self.selected_kind == "hub":
            self._render_hub_inspector()
            return

        if self.selected_kind == "pipeline" and self.selected_id:
            self._render_pipeline_inspector(self.selected_id)
            return

        tk.Label(
            self.right_panel,
            text="Node Inspector / Code Editor",
            fg="#F8FAFC",
            bg="#1E212B",
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", pady=(0, 8))
        tk.Label(
            self.right_panel,
            text="Click a Code Cell to edit def cell(source):\nor click a Source / Hub / Pipeline to inspect.",
            fg="#94A3B8",
            bg="#1E212B",
            justify=tk.LEFT,
            font=("Arial", 9),
        ).pack(anchor="w")

    def _render_pipeline_inspector(self, pipe_id: str):
        pipe = next((p for p in self.state.pipelines if p.id == pipe_id), None)
        tk.Label(
            self.right_panel,
            text=f"Pipeline: {pipe_id}",
            fg="#F59E0B",
            bg="#1E212B",
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        if pipe is None:
            tk.Label(
                self.right_panel,
                text="Pipeline no longer exists.",
                fg="#94A3B8",
                bg="#1E212B",
                font=("Arial", 9),
            ).pack(anchor="w")
            return

        tk.Label(
            self.right_panel,
            text=f"From: {pipe.src_id} (OUT #{pipe.src_port})\nTo:   {pipe.dst_id} (IN #{pipe.dst_port})",
            fg="#E2E8F0",
            bg="#1E212B",
            justify=tk.LEFT,
            font=("Consolas", 9),
        ).pack(anchor="w", pady=(0, 12))

        def delete_selected_pipe():
            self.state.pipelines = [p for p in self.state.pipelines if p.id != pipe_id]
            self.selected_kind = None
            self.selected_id = None
            self._set_status(f"Deleted pipeline [{pipe_id}].")
            self.refresh_right_panel(force=True)

        tk.Button(
            self.right_panel,
            text="Delete Pipeline (Del)",
            bg="#DC2626",
            fg="white",
            font=("Arial", 9, "bold"),
            relief=tk.FLAT,
            pady=6,
            command=delete_selected_pipe,
        ).pack(fill=tk.X, pady=4)

        def rewire_selected_pipe():
            if not self.connect_mode:
                self.toggle_connect_mode()
            self._set_status("Select new OUT port and IN port to rewire.")

        tk.Button(
            self.right_panel,
            text="Rewire Pipeline",
            bg="#2563EB",
            fg="white",
            font=("Arial", 9, "bold"),
            relief=tk.FLAT,
            pady=6,
            command=rewire_selected_pipe,
        ).pack(fill=tk.X, pady=4)

    def _render_cell_editor(self, cell: CodeCell):
        tk.Label(
            self.right_panel,
            text=f"Code Cell: {cell.name} ({cell.id})",
            fg="#38BDF8",
            bg="#1E212B",
            font=("Arial", 11, "bold"),
        ).pack(anchor="w")

        if cell.has_error:
            err_box = tk.Frame(self.right_panel, bg="#450A0A", padx=8, pady=6)
            err_box.pack(fill=tk.X, pady=(6, 4))
            tk.Label(
                err_box,
                text=f"Error: {cell.error_msg}",
                fg="#FCA5A5",
                bg="#450A0A",
                wraplength=310,
                justify=tk.LEFT,
                font=("Consolas", 8, "bold"),
            ).pack(anchor="w")
            tk.Button(
                err_box,
                text="View Full Error",
                bg="#DC2626",
                fg="white",
                font=("Arial", 8, "bold"),
                relief=tk.FLAT,
                command=lambda: self._show_error_detail_dialog(f"CELL {cell.name}", cell.error_msg),
            ).pack(anchor="e", pady=(4, 0))

        if self.state.save_to_file:
            menu_bar = tk.Frame(self.right_panel, bg="#282C37", padx=6, pady=4)
            menu_bar.pack(fill=tk.X, pady=(6, 2))
            tk.Label(
                menu_bar,
                text=f"File: ./codes/cell/{cell.name}.py",
                fg="#A5B4FC",
                bg="#282C37",
                font=("Consolas", 8),
            ).pack(side=tk.LEFT)

            def on_refresh():
                if refresh_cell_from_file(cell):
                    editor.delete("1.0", tk.END)
                    editor.insert("1.0", cell.code)
                    self._set_status(f"Loaded {cell.name}.py into editor.")
                else:
                    messagebox.showinfo("File Not Found", f"./codes/cell/{cell.name}.py does not exist yet.")

            tk.Button(
                menu_bar,
                text="refresh | sync",
                bg="#4F46E5",
                fg="white",
                font=("Consolas", 8, "bold"),
                relief=tk.FLAT,
                command=on_refresh,
            ).pack(side=tk.RIGHT)

        editor = scrolledtext.ScrolledText(
            self.right_panel,
            height=18,
            bg="#0F1117",
            fg="#E2E8F0",
            insertbackground="white",
            font=("Consolas", 10),
            relief=tk.FLAT,
            padx=8,
            pady=8,
        )
        editor.pack(fill=tk.BOTH, expand=True, pady=8)
        editor.delete("1.0", tk.END)
        editor.insert("1.0", cell.code)
        self.active_editor = editor

        def apply_code():
            cell.code = editor.get("1.0", tk.END).rstrip() + "\n"
            cell.has_error = False
            cell.error_msg = ""
            if self.state.save_to_file:
                sync_files_from_state(self.state)
            self._set_status(f"[{cell.name}] code applied for next input.")
            self.refresh_right_panel(force=True)

        tk.Button(
            self.right_panel,
            text="Apply Code (Ctrl+S)",
            bg="#10B981",
            fg="white",
            font=("Arial", 10, "bold"),
            relief=tk.FLAT,
            pady=6,
            command=apply_code,
        ).pack(fill=tk.X, pady=(0, 6))
        editor.bind("<Control-s>", lambda _e: apply_code())

        tags = ["Base: abs, round, isinstance"]
        if self.state.upgrades.get("unlock_arithmetic"):
            tags.append("Arithmetic: +, -, *, /, //, %")
        if self.state.upgrades.get("unlock_typecast"):
            tags.append("Typecast: int(), float(), str()")
        if self.state.upgrades.get("unlock_array"):
            tags.append("Array: list(), tuple(), sum(), max(), min(), len()")
        tk.Label(
            self.right_panel,
            text="\n".join(tags),
            fg="#94A3B8",
            bg="#1E212B",
            justify=tk.LEFT,
            font=("Consolas", 8),
        ).pack(anchor="w")

    def _render_source_inspector(self, src: SourceNode):
        tk.Label(
            self.right_panel,
            text=f"Source Node: {src.name}",
            fg="#FBBF24",
            bg="#1E212B",
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        if src.has_error:
            err_box = tk.Frame(self.right_panel, bg="#450A0A", padx=8, pady=6)
            err_box.pack(fill=tk.X, pady=(0, 8))
            tk.Label(
                err_box,
                text=f"Error: {src.error_msg}",
                fg="#FCA5A5",
                bg="#450A0A",
                wraplength=310,
                justify=tk.LEFT,
                font=("Consolas", 8, "bold"),
            ).pack(anchor="w")

        lbl_info = tk.Label(
            self.right_panel,
            text=self._format_source_info(src),
            fg="#E2E8F0",
            bg="#1E212B",
            justify=tk.LEFT,
            font=("Arial", 9),
        )
        lbl_info.pack(anchor="w", pady=(0, 12))
        self._live_source_label = lbl_info

        spd_cost = src.get_speed_cost()
        is_max = src.interval <= 0.1001
        spd_text = "Speed MAX (0.10s)" if is_max else f"Upgrade Speed ({spd_cost}P)"

        def upgrade_speed():
            if is_max or self.state.points < spd_cost:
                return
            self.state.points -= spd_cost
            src.speed_level += 1
            src.interval = max(0.1, round(src.interval * 0.8, 3))
            self.refresh_right_panel(force=True)

        tk.Button(
            self.right_panel,
            text=spd_text,
            state=tk.DISABLED if is_max else tk.NORMAL,
            bg="#2563EB",
            fg="white",
            font=("Arial", 9, "bold"),
            relief=tk.FLAT,
            pady=6,
            command=upgrade_speed,
        ).pack(fill=tk.X, pady=4)

        source_custom_unlocked = bool(self.state.upgrades.get("unlock_source_custom"))
        if not source_custom_unlocked:
            reroll_cost = src.get_reroll_cost()
            can_reroll = not src.is_initial
            reroll_label = "Initial Source Locked" if src.is_initial else f"Reroll Value Mode ({reroll_cost}P)"

            def do_reroll():
                if not can_reroll or self.state.points < reroll_cost:
                    return
                self.state.points -= reroll_cost
                src.reroll_count += 1
                reroll_source_mode(src, self.state.upgrades)
                self.refresh_right_panel(force=True)

            tk.Button(
                self.right_panel,
                text=reroll_label,
                state=tk.NORMAL if can_reroll else tk.DISABLED,
                bg="#D97706" if can_reroll else "#334155",
                fg="white",
                font=("Arial", 9, "bold"),
                relief=tk.FLAT,
                pady=6,
                command=do_reroll,
            ).pack(fill=tk.X, pady=4)

        if source_custom_unlocked and not src.is_initial:
            tk.Label(
                self.right_panel,
                text="Custom Source Code (def source():)",
                fg="#A5B4FC",
                bg="#1E212B",
                font=("Arial", 9, "bold"),
            ).pack(anchor="w", pady=(10, 2))

            if self.state.save_to_file:
                def on_src_refresh():
                    if refresh_source_from_file(src):
                        src_editor.delete("1.0", tk.END)
                        src_editor.insert("1.0", src.custom_code)

                tk.Button(
                    self.right_panel,
                    text="refresh | sync",
                    bg="#4F46E5",
                    fg="white",
                    font=("Consolas", 8),
                    relief=tk.FLAT,
                    command=on_src_refresh,
                ).pack(anchor="e")

            src_editor = scrolledtext.ScrolledText(
                self.right_panel, height=10, bg="#0F1117", fg="#E2E8F0", font=("Consolas", 9), relief=tk.FLAT
            )
            src_editor.pack(fill=tk.BOTH, expand=True, pady=4)
            src_editor.delete("1.0", tk.END)
            src_editor.insert("1.0", src.custom_code)

            def apply_src_code():
                src.mode = "custom"
                src.custom_code = src_editor.get("1.0", tk.END).rstrip() + "\n"
                src.has_error = False
                src.error_msg = ""
                if self.state.save_to_file:
                    sync_files_from_state(self.state)

            tk.Button(
                self.right_panel,
                text="Apply Custom Source",
                bg="#10B981",
                fg="white",
                font=("Arial", 9, "bold"),
                relief=tk.FLAT,
                pady=5,
                command=apply_src_code,
            ).pack(fill=tk.X)

    def _render_hub_inspector(self):
        tk.Label(
            self.right_panel,
            text="Hub Node Requirements",
            fg="#34D399",
            bg="#1E212B",
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        reroll_unlocked = self.state.upgrades.get("unlock_reroll") or self.state.upgrades.get("unlock_add_source")

        for idx, req in enumerate(self.state.hub.requirements):
            card = tk.Frame(self.right_panel, bg="#282C37", padx=8, pady=8)
            card.pack(fill=tk.X, pady=4)
            tk.Label(
                card,
                text=f"[Port {idx + 1}] {req.desc}",
                fg="#F8FAFC",
                bg="#282C37",
                font=("Arial", 9, "bold"),
            ).pack(anchor="w")
            lbl_prog = tk.Label(
                card,
                text=f"Progress: {req.current_count} / {req.target_count} (Stage {req.stage})",
                fg="#94A3B8",
                bg="#282C37",
                font=("Consolas", 9),
            )
            lbl_prog.pack(anchor="w", pady=(2, 4))
            self._live_hub_labels.append((idx, lbl_prog))

            if reroll_unlocked:
                cost = req.get_reroll_cost()

                def make_reroll(i=idx, c=cost):
                    if self.state.points < c:
                        return
                    self.state.points -= c
                    self.state.hub.requirements[i].reroll_count += 1
                    self.engine.reroll_hub_requirement(i)
                    self.refresh_right_panel(force=True)

                tk.Button(
                    card,
                    text=f"Reroll ({cost}P)",
                    bg="#D97706",
                    fg="white",
                    font=("Arial", 8, "bold"),
                    relief=tk.FLAT,
                    command=make_reroll,
                ).pack(anchor="e")

    def _populate_upgrade_rows(self, container: tk.Frame):
        for widget in container.winfo_children():
            widget.destroy()

        for key, title, cost, prereq in UPGRADE_TREE:
            row = tk.Frame(container, bg="#282C37", padx=10, pady=8)
            row.pack(fill=tk.X, padx=14, pady=4)
            unlocked = bool(self.state.upgrades.get(key))
            prereq_ok = True if prereq is None else bool(self.state.upgrades.get(prereq))

            tk.Label(row, text=title, fg="#F1F5F9", bg="#282C37", font=("Arial", 9, "bold")).pack(side=tk.LEFT)

            if unlocked:
                tk.Label(row, text="UNLOCKED", fg="#4ADE80", bg="#282C37", font=("Arial", 9, "bold")).pack(side=tk.RIGHT)
            else:
                def buy(k=key, c=cost):
                    if self.state.points < c:
                        messagebox.showwarning("Insufficient Points", f"Requires {c} points.", parent=self._upgrade_win)
                        return
                    self.state.points -= c
                    self.state.upgrades[k] = True
                    if k == "unlock_add_source":
                        self.state.upgrades["unlock_reroll"] = True
                    self.refresh_right_panel(force=True)
                    if self._upgrade_win is not None and self._upgrade_win.winfo_exists():
                        self._populate_upgrade_rows(container)

                btn = tk.Button(
                    row,
                    text=f"Unlock ({cost}P)" if prereq_ok else "Prereq Required",
                    state=tk.NORMAL if prereq_ok else tk.DISABLED,
                    bg="#7C3AED" if prereq_ok else "#475569",
                    fg="white",
                    font=("Arial", 8, "bold"),
                    relief=tk.FLAT,
                    command=buy,
                )
                btn.pack(side=tk.RIGHT)

    def open_upgrades_window(self):
        if self._upgrade_win is not None and self._upgrade_win.winfo_exists():
            self._center_window(self._upgrade_win, 460, 450)
            self._upgrade_win.focus_set()
            return

        win = tk.Toplevel(self.root)
        win.withdraw()
        win.title("Upgrade Lab")
        win.configure(bg="#1E212B")
        self._upgrade_win = win

        def on_close():
            self._upgrade_win = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", on_close)

        tk.Label(
            win, text="Feature & Node Unlock Priority", fg="white", bg="#1E212B", font=("Arial", 11, "bold")
        ).pack(pady=10)

        rows_frame = tk.Frame(win, bg="#1E212B")
        rows_frame.pack(fill=tk.BOTH, expand=True)
        self._populate_upgrade_rows(rows_frame)
        self._center_window(win, 460, 450)
        win.focus_set()

    def open_settings_window(self):
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._center_window(self._settings_win, 380, 280)
            self._settings_win.focus_set()
            return

        win = tk.Toplevel(self.root)
        win.withdraw()
        win.title("Settings & Save")
        win.configure(bg="#1E212B")
        self._settings_win = win

        def on_close():
            self._settings_win = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", on_close)

        var_file = tk.BooleanVar(value=self.state.save_to_file)
        tk.Checkbutton(
            win,
            text="Save to File (./codes/cell/, ./codes/source/)",
            variable=var_file,
            fg="white",
            bg="#1E212B",
            selectcolor="#0F1117",
            font=("Arial", 9),
        ).pack(anchor="w", padx=16, pady=(16, 8))

        tk.Label(
            win, text="Autosave Interval (sec, 0 = off):", fg="#CBD5E1", bg="#1E212B", font=("Arial", 9)
        ).pack(anchor="w", padx=16, pady=(6, 2))
        entry_auto = tk.Entry(win, bg="#0F1117", fg="white", insertbackground="white")
        entry_auto.insert(0, str(self.state.autosave_interval))
        entry_auto.pack(anchor="w", padx=16, pady=(0, 12))

        def apply_and_save():
            self.state.save_to_file = var_file.get()
            try:
                self.state.autosave_interval = max(0, int(entry_auto.get()))
            except ValueError:
                self.state.autosave_interval = 30
            save_game(self.state)
            self.refresh_right_panel(force=True)
            self._set_status("Settings applied and game saved.")
            on_close()

        tk.Button(
            win,
            text="Apply & Save Now",
            bg="#10B981",
            fg="white",
            font=("Arial", 10, "bold"),
            relief=tk.FLAT,
            pady=6,
            command=apply_and_save,
        ).pack(fill=tk.X, padx=16, pady=8)

        self._center_window(win, 380, 280)
        win.focus_set()

    def render(self):
        self._sync_live_inspector()

        if self.lbl_points is not None and self.lbl_points.winfo_exists():
            self.lbl_points.configure(text=f"Points: {self.state.points:,}")
        if self.btn_add_source is not None and self.btn_add_source.winfo_exists():
            next_src_cost = self.state.get_next_source_cost()
            self.btn_add_source.configure(text=f"+ Source ({next_src_cost}P)")

        self.tk_canvas.delete("gfx")
        self.port_circles.clear()
        self.pipe_segments.clear()

        port_canvas_pos: Dict[Tuple[str, str, int], Tuple[float, float]] = {}
        desired_buttons: List[Tuple[str, str, float, float, int, int, NodeButton]] = []

        for src in self.state.sources:
            w, h = 150, 76
            selected = self.selected_kind == "source" and self.selected_id == src.id
            hovered = self.hovered_node == ("source", src.id)
            border = "#EF4444" if src.has_error else ("#FBBF24" if selected else "#64748B")
            bg = "#5C2222" if (src.has_error and hovered) else (
                "#451A1A" if src.has_error else ("#3A3A40" if hovered else "#27272A")
            )
            px, py = self._world_to_canvas_px(src.x, src.y)

            label_text = (
                f"[SRC] {src.name}\n"
                f"{src.mode} ({src.interval:.1f}s)\n"
                f"val: {self._short_repr(src.last_value)}"
            )
            btn = self._get_or_create_node_button(
                kind="source",
                node_id=src.id,
                text=label_text,
                bg=bg,
                fg="#FBBF24",
                border_color=border,
                is_hovered=hovered,
            )
            desired_buttons.append(("source", src.id, px, py, w, h, btn))

            out_px, out_py = px + w * 0.5, py
            port_canvas_pos[(src.id, "out", 0)] = (out_px, out_py)
            self.port_circles.append({
                "node_id": src.id, "direction": "out", "port_idx": 0,
                "px": out_px, "py": out_py, "r": 6
            })

        for cell in self.state.cells:
            w, h = 155, 82
            selected = self.selected_kind == "cell" and self.selected_id == cell.id
            hovered = self.hovered_node == ("cell", cell.id)
            border = "#FF4D4D" if cell.has_error else ("#38BDF8" if selected else "#475569")
            bg = "#991B1B" if (cell.has_error and hovered) else (
                "#7F1D1D" if cell.has_error else ("#28374D" if hovered else "#1E293B")
            )
            px, py = self._world_to_canvas_px(cell.x, cell.y)

            label_text = (
                f"[CELL] {cell.name}\n"
                "def cell(source):\n"
                f"out: {self._short_repr(cell.last_output)}"
            )
            btn = self._get_or_create_node_button(
                kind="cell",
                node_id=cell.id,
                text=label_text,
                bg=bg,
                fg="#FCA5A5" if cell.has_error else "#38BDF8",
                border_color=border,
                is_hovered=hovered,
            )
            desired_buttons.append(("cell", cell.id, px, py, w, h, btn))

            in_px, in_py = px - w * 0.5, py
            out_px, out_py = px + w * 0.5, py
            port_canvas_pos[(cell.id, "in", 0)] = (in_px, in_py)
            port_canvas_pos[(cell.id, "out", 0)] = (out_px, out_py)
            self.port_circles.append({
                "node_id": cell.id, "direction": "in", "port_idx": 0,
                "px": in_px, "py": in_py, "r": 6
            })
            self.port_circles.append({
                "node_id": cell.id, "direction": "out", "port_idx": 0,
                "px": out_px, "py": out_py, "r": 6
            })

        hub = self.state.hub
        req_cnt = max(1, len(hub.requirements))
        hw, hh = 210, max(96, req_cnt * 48 + 26)
        selected = self.selected_kind == "hub"
        hovered = self.hovered_node == ("hub", hub.id)
        hpx, hpy = self._world_to_canvas_px(hub.x, hub.y)

        req_lines = "\n".join(f"{r.desc}: {r.current_count}/{r.target_count}" for r in hub.requirements)
        hub_label = f"[HUB] Target Hub\n{req_lines}" if req_lines else "[HUB] Target Hub"
        btn = self._get_or_create_node_button(
            kind="hub",
            node_id=hub.id,
            text=hub_label,
            bg="#1E3B32" if hovered else "#142923",
            fg="#34D399",
            border_color="#34D399" if selected else "#059669",
            is_hovered=hovered,
        )
        desired_buttons.append(("hub", hub.id, hpx, hpy, hw, hh, btn))

        for idx, _req in enumerate(hub.requirements):
            wy = hub.y + (hh * 0.5 - 42.0) - idx * 46.0
            wx = hub.x - hw * 0.5
            p_px, p_py = self._world_to_canvas_px(wx, wy)
            port_canvas_pos[(hub.id, "in", idx)] = (p_px, p_py)
            self.port_circles.append({
                "node_id": hub.id, "direction": "in", "port_idx": idx,
                "px": p_px, "py": p_py, "r": 6
            })

        self._sync_node_buttons(desired_buttons)

        for pipe in self.state.pipelines:
            p1 = port_canvas_pos.get((pipe.src_id, "out", pipe.src_port))
            p2 = port_canvas_pos.get((pipe.dst_id, "in", pipe.dst_port))
            if not p1 or not p2:
                continue
            px1, py1 = p1
            px2, py2 = p2
            is_sel = self.selected_kind == "pipeline" and self.selected_id == pipe.id
            is_hov = self.hovered_pipe_id == pipe.id
            line_color = "#F59E0B" if is_sel else ("#38BDF8" if is_hov else "#64748B")
            line_width = 4 if (is_sel or is_hov) else 2

            self.tk_canvas.create_line(
                px1,
                py1,
                px2,
                py2,
                fill=line_color,
                width=line_width,
                tags="gfx",
            )
            self.pipe_segments.append({"id": pipe.id, "px1": px1, "py1": py1, "px2": px2, "py2": py2})

            if pipe.active_packet is not None:
                prog = min(1.0, max(0.0, pipe.active_packet["progress"]))
                vx = px1 + (px2 - px1) * prog
                vy = py1 + (py2 - py1) * prog
                self._draw_port(vx, vy, "#FACC15", radius=5, hovered=False)
                self._draw_text(vx, vy - 12, self._short_repr(pipe.active_packet["value"]), "#FEF08A", 8, "bold")

        for p in self.port_circles:
            color = "#38BDF8" if p["direction"] == "out" else "#4ADE80"
            is_hov = self.hovered_port == (p["node_id"], p["direction"], p["port_idx"])
            is_pending = (
                self.pending_src_port is not None
                and p["direction"] == "out"
                and self.pending_src_port == (p["node_id"], p["port_idx"])
            )
            self._draw_port(p["px"], p["py"], color, radius=8 if (is_hov or is_pending) else p["r"], hovered=(is_hov or is_pending))

        self.tk_canvas.tag_raise("gfx")

    def _draw_port(self, x: float, y: float, color: str, radius: int = 6, hovered: bool = False):
        if hovered:
            halo_r = radius + 4
            self.tk_canvas.create_oval(
                x - halo_r,
                y - halo_r,
                x + halo_r,
                y + halo_r,
                fill="",
                outline="#FFFFFF",
                width=2,
                tags="gfx",
            )
        self.tk_canvas.create_oval(
            x - radius,
            y - radius,
            x + radius,
            y + radius,
            fill=color,
            outline="#FFFFFF" if hovered else "#0F172A",
            width=2 if hovered else 1,
            tags="gfx",
        )

    def _draw_text(self, x: float, y: float, text: str, color: str, size: int = 9, weight: str = "normal"):
        self.tk_canvas.create_text(
            x,
            y,
            text=text,
            fill=color,
            font=("Consolas", size, weight),
            tags="gfx",
        )

    @staticmethod
    def _short_repr(val: Any) -> str:
        s = repr(val)
        return s if len(s) <= 14 else s[:12] + ".."
