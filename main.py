import os
import time
import tkinter as tk
from tkinter import messagebox
from typing import Dict, Optional

from engine import GameEngine
from models import SAVE_FILE_PATH, GameState, create_initial_state, ensure_default_nodes
from save_codec import load_game, save_game
from ui_turtle import GameUI


def _center_window(win: tk.Tk, width: int, height: int) -> None:
    win.update_idletasks()
    screen_w = win.winfo_screenwidth()
    screen_h = win.winfo_screenheight()
    pos_x = max(0, (screen_w - width) // 2)
    pos_y = max(0, (screen_h - height) // 2)
    win.geometry(f"{width}x{height}+{pos_x}+{pos_y}")


def choose_start_mode() -> Optional[GameState]:
    choice: Dict[str, Optional[GameState]] = {"state": None}
    launcher = tk.Tk()
    launcher.title("Code Pipeline Incremental - Launcher")
    _center_window(launcher, 380, 220)
    launcher.configure(bg="#181A20")

    tk.Label(
        launcher,
        text="Code Pipeline Incremental",
        fg="#38BDF8",
        bg="#181A20",
        font=("Consolas", 14, "bold"),
    ).pack(pady=(24, 6))

    tk.Label(
        launcher,
        text="Automate data pipelines with Python functions.",
        fg="#94A3B8",
        bg="#181A20",
        font=("Arial", 9),
    ).pack(pady=(0, 18))

    def start_new():
        choice["state"] = create_initial_state()
        launcher.destroy()

    def start_load():
        loaded = load_game(SAVE_FILE_PATH)
        if loaded is None:
            messagebox.showwarning("Load Failed", "No valid save file (savegame.cpi) found.", parent=launcher)
            return
        choice["state"] = ensure_default_nodes(loaded)
        launcher.destroy()

    tk.Button(
        launcher,
        text="New Game",
        width=22,
        bg="#10B981",
        fg="white",
        font=("Arial", 10, "bold"),
        relief=tk.FLAT,
        pady=6,
        command=start_new,
    ).pack(pady=4)

    has_save = os.path.exists(SAVE_FILE_PATH)
    tk.Button(
        launcher,
        text="Load Game" if has_save else "Load Game (No Save)",
        width=22,
        state=tk.NORMAL if has_save else tk.DISABLED,
        bg="#3B82F6" if has_save else "#334155",
        fg="white",
        font=("Arial", 10, "bold"),
        relief=tk.FLAT,
        pady=6,
        command=start_load,
    ).pack(pady=4)

    launcher.mainloop()
    return choice["state"]


def main():
    state = choose_start_mode()
    if state is None:
        return

    ensure_default_nodes(state)
    engine = GameEngine(state)
    ui = GameUI(state, engine)
    _center_window(ui.root, 1280, 760)

    last_time = time.perf_counter()
    last_autosave = time.perf_counter()

    def game_loop():
        nonlocal last_time, last_autosave
        now = time.perf_counter()
        dt = min(0.1, now - last_time)
        last_time = now

        engine.step(dt)
        ui.render()

        if state.autosave_interval > 0 and (now - last_autosave) >= state.autosave_interval:
            save_game(state)
            last_autosave = now

        ui.root.after(25, game_loop)

    ui.root.after(25, game_loop)
    ui.root.mainloop()


if __name__ == "__main__":
    main()
