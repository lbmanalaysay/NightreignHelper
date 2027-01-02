"""
Map overlay window (Tk). Zoom with the mouse wheel, drag to pan, double click to fit the map. "Find pattern" narrows the 320 patterns down
using what is visible in the game. Settings (window, opacity, filters, last pattern) are saved between runs.
"""

from tkinter import Toplevel, Canvas, Frame, Button, Label, StringVar, BooleanVar, Checkbutton, OptionMenu, Scale, HORIZONTAL, LEFT, TOP, BOTH, X
from os import path
from PIL import Image, ImageTk
from lib.map_view import (
    ViewTransform, load_map_data, load_settings, save_settings, filter_seeds, options_for, seed_value, SEED_FIELDS, ANY, ZOOM_STEP,
)

CATEGORIES = {  # id: (label, color)
    "spawn": ("Spawn", "#4caf50"),
    "castle": ("Castle", "#ff9800"),
    "major_base": ("Major bases", "#42a5f5"),
    "minor_base": ("Minor bases", "#90caf9"),
    "evergaol": ("Evergaols", "#ba68c8"),
    "boss": ("Arena bosses", "#e53935"),
    "field_boss": ("Field bosses", "#ef9a9a"),
    "rotted_woods": ("Rotted woods", "#a1887f"),
    "other": ("Other", "#ffffff"),
}
PAN_STEP = 80


class MapOverlay:
    def __init__(self, root, maps_path: str, settings_path: str | None = None):
        self.maps_path = maps_path
        self.settings_path = settings_path
        self.settings = load_settings(settings_path) if settings_path else load_settings("")
        self.maps, self.seeds = load_map_data(maps_path)
        self.view = ViewTransform()
        self.window = Toplevel(root)
        self.window.title("Map Overlay")
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", self.settings["opacity"] / 100)
        try:
            self.window.geometry(self.settings["geometry"])
        except Exception:
            self.window.geometry("900x700+40+40")
        self.window.protocol("WM_DELETE_WINDOW", self.hide)
        self._save_job = None
        self._loading = True

        bar = Frame(self.window)
        bar.pack(side=TOP, fill=X)
        self.find_button = Button(bar, text="Find pattern \u25be", command=self.toggle_finder)
        self.find_button.pack(side=LEFT, padx=4)
        self.seed_var = StringVar()
        self.seed_bar = Frame(bar)
        self.seed_bar.pack(side=LEFT)
        self.seed_menu = OptionMenu(self.seed_bar, self.seed_var, "")
        self.seed_menu.pack(side=LEFT)
        Button(bar, text="\u25c0", width=2, command=lambda: self.step_pattern(-1)).pack(side=LEFT)
        Button(bar, text="\u25b6", width=2, command=lambda: self.step_pattern(1)).pack(side=LEFT)
        Button(bar, text="+", width=3, command=lambda: self.zoom_center(ZOOM_STEP)).pack(side=LEFT, padx=(8, 0))
        Button(bar, text="-", width=3, command=lambda: self.zoom_center(1 / ZOOM_STEP)).pack(side=LEFT)
        Button(bar, text="Fit", command=self.fit).pack(side=LEFT, padx=4)
        Label(bar, text="Opacity").pack(side=LEFT, padx=(8, 2))
        self.opacity = Scale(bar, from_=30, to=100, orient=HORIZONTAL, length=100, command=self._on_opacity)
        self.opacity.set(self.settings["opacity"])
        self.opacity.pack(side=LEFT)

        # "Find pattern" panel: one dropdown per fact that can be seen in the game. It is hidden until the button is pressed.
        self.finder = Frame(self.window)
        self.finder_visible = False
        self.criteria_vars: dict[str, StringVar] = {}
        self.criteria_menus: dict[str, OptionMenu] = {}
        saved_criteria = self.settings["criteria"]
        for index, (field, label) in enumerate(SEED_FIELDS):
            cell = Frame(self.finder)
            cell.grid(row=index // 4, column=index % 4, padx=4, pady=2, sticky="w")
            Label(cell, text=label, font=("Arial", 8)).pack(anchor="w")
            var = StringVar(value=saved_criteria.get(field, ANY))
            self.criteria_vars[field] = var
            menu = OptionMenu(cell, var, ANY)
            menu.config(width=17, anchor="w")
            menu.pack(anchor="w")
            self.criteria_menus[field] = menu
        Button(self.finder, text="Reset", command=self.reset_criteria).grid(row=0, column=4, padx=6)
        self.count_var = StringVar()
        Label(self.finder, textvariable=self.count_var, font=("Arial", 9, "bold")).grid(row=1, column=4, padx=6)

        filter_bar = Frame(self.window)
        filter_bar.pack(side=TOP, fill=X)
        self.category_vars: dict[str, BooleanVar] = {}
        for cid, (label, color) in CATEGORIES.items():
            var = BooleanVar(value=self.settings["categories"].get(cid, True))
            self.category_vars[cid] = var
            Checkbutton(filter_bar, text=label, variable=var, fg=color, selectcolor="#222", command=self._on_category).pack(side=LEFT, padx=2)
        self.info_var = StringVar()
        Label(self.window, textvariable=self.info_var, anchor="w", justify=LEFT, font=("Arial", 9)).pack(side=TOP, fill=X, padx=6)

        self.canvas = Canvas(self.window, bg="#101418", highlightthickness=0)
        self.canvas.pack(side=TOP, fill=BOTH, expand=True)
        self.canvas.bind("<MouseWheel>", lambda e: self.zoom_at(e.x, e.y, ZOOM_STEP if e.delta > 0 else 1 / ZOOM_STEP))
        self.canvas.bind("<Button-4>", lambda e: self.zoom_at(e.x, e.y, ZOOM_STEP))  # Linux
        self.canvas.bind("<Button-5>", lambda e: self.zoom_at(e.x, e.y, 1 / ZOOM_STEP))
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<Double-Button-1>", lambda e: self.fit())
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.window.bind("<Configure>", lambda e: self._schedule_save() if e.widget is self.window else None)

        self._drag_last = (0, 0)
        self._image: Image.Image | None = None
        self._photo = None
        self._image_map_id = ""
        self.map_size = (1000, 1000)
        self.pois: list[dict] = []
        self.visible_seeds: list[dict] = []
        self.current_seed: dict | None = None
        self.refresh_filters(initial_seed=self.settings["seed"])
        self._loading = False

    # ---- Window ---------------------------------------------------------------------------------------------------------------------

    def show(self) -> None:
        self.window.deiconify()
        self.window.lift()

    def hide(self) -> None:
        self._save_now()
        self.window.withdraw()

    def is_visible(self) -> bool:
        return self.window.state() == "normal"

    def toggle(self) -> None:
        if self.window.state() == "withdrawn":
            self.show()
        else:
            self.hide()

    def toggle_finder(self) -> None:
        self.finder_visible = not self.finder_visible
        if self.finder_visible:
            self.finder.pack(side=TOP, fill=X, after=self.window.winfo_children()[0])
        else:
            self.finder.pack_forget()
        self.find_button.config(text="Find pattern \u25b4" if self.finder_visible else "Find pattern \u25be")

    def _on_opacity(self, value) -> None:
        self.window.attributes("-alpha", int(float(value)) / 100)
        self._schedule_save()

    def _on_category(self) -> None:
        self.redraw()
        self._schedule_save()

    # ---- Patterns -------------------------------------------------------------------------------------------------------------------

    @staticmethod
    def _seed_name(seed: dict) -> str:
        return f"{seed['id']}{'-DLC' if seed.get('dlc') else ''}  {seed.get('nightlord', '')}  ({seed['map']})"

    def criteria(self) -> dict[str, str]:
        return {field: var.get() for field, var in self.criteria_vars.items() if var.get() != ANY}

    def reset_criteria(self) -> None:
        for var in self.criteria_vars.values():
            var.set(ANY)
        self.refresh_filters()

    def refresh_filters(self, initial_seed: str = "", changed_field: str = "") -> None:
        """Updates the options of every dropdown and the list of matching patterns after a criterion changed."""
        # A choice stays valid only if some pattern still matches it together with the other choices. When it does not, the OTHER choices
        # that conflict with the one the user just made are reset, so the user's latest choice always wins.
        for _ in range(len(SEED_FIELDS)):
            changed = False
            for field, var in self.criteria_vars.items():
                if field != changed_field and var.get() != ANY and var.get() not in options_for(self.seeds, self.criteria(), field):
                    var.set(ANY)
                    changed = True
            if not changed:
                break
        criteria = self.criteria()
        for field, menu in self.criteria_menus.items():
            self._fill_menu(menu, self.criteria_vars[field], [ANY] + options_for(self.seeds, criteria, field), lambda f=field: self.refresh_filters(changed_field=f))
        self.visible_seeds = filter_seeds(self.seeds, criteria)
        count = len(self.visible_seeds)
        self.count_var.set(f"{count} pattern{'s' if count != 1 else ''} match" if count != 1 else "1 pattern matches")
        names = [self._seed_name(s) for s in self.visible_seeds]
        previous = self.current_seed["id"] if self.current_seed else initial_seed
        wanted = next((n for n, s in zip(names, self.visible_seeds) if s["id"] == previous), names[0] if names else "(no map data)")
        self._fill_menu(self.seed_menu, self.seed_var, names or ["(no map data)"], self.load_seed)
        self.seed_var.set(wanted)
        self.load_seed()

    @staticmethod
    def _fill_menu(menu_widget: OptionMenu, var: StringVar, values: list[str], command) -> None:
        menu = menu_widget["menu"]
        menu.delete(0, "end")
        for value in values:
            menu.add_command(label=value, command=lambda v=value: (var.set(v), command()))

    def step_pattern(self, delta: int) -> None:
        names = [self._seed_name(s) for s in self.visible_seeds]
        if names and self.seed_var.get() in names:
            self.seed_var.set(names[(names.index(self.seed_var.get()) + delta) % len(names)])
            self.load_seed()

    def load_seed(self) -> None:
        names = [self._seed_name(s) for s in self.visible_seeds]
        if self.seed_var.get() not in names:
            self.current_seed, self._image, self.pois = None, None, []
            self.info_var.set("No map data found. Run tools/build_map_data.py to create resources/maps." if not self.seeds else "No pattern matches.")
            return self.redraw()
        seed = self.visible_seeds[names.index(self.seed_var.get())]
        self.current_seed = seed
        self.info_var.set(
            f"Spawn: {seed_value(seed, 'spawn')} | Event: {seed_value(seed, 'event')}\n"
            f"Night 1: {seed_value(seed, 'night1.boss')} (circle: {seed_value(seed, 'night1.circle')})   "
            f"Night 2: {seed_value(seed, 'night2.boss')} (circle: {seed_value(seed, 'night2.circle')})"
        )
        map_info = next(m for m in self.maps if m["id"] == seed["map"])
        self.map_size = tuple(map_info["size"])
        self.pois = seed.get("pois", [])
        if self._image_map_id != map_info["id"]:  # the image is only loaded again when the map changes
            self._image = None
            image_file = map_info.get("image")
            if image_file and path.isfile(path.join(self.maps_path, image_file)):
                self._image = Image.open(path.join(self.maps_path, image_file)).convert("RGB")
            self._image_map_id = map_info["id"]
            self.fit()
        else:
            self.redraw()
        self._schedule_save()

    # ---- View -----------------------------------------------------------------------------------------------------------------------

    def fit(self) -> None:
        self.view.fit(*self.map_size, max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height()))
        self.redraw()

    def zoom_center(self, factor: float) -> None:
        self.zoom_at(self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2, factor)

    def zoom_at(self, sx: float, sy: float, factor: float) -> None:
        self.view.zoom_at(sx, sy, factor)
        self.redraw()

    def pan_by(self, dx: float, dy: float) -> None:
        self.view.pan(dx, dy)
        self.redraw()

    def _start_drag(self, event) -> None:
        self._drag_last = (event.x, event.y)

    def _drag(self, event) -> None:
        self.pan_by(event.x - self._drag_last[0], event.y - self._drag_last[1])
        self._drag_last = (event.x, event.y)

    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        w, h = max(1, c.winfo_width()), max(1, c.winfo_height())
        map_w, map_h = self.map_size
        v = self.view
        if self._image is not None:
            # Only the visible part of the image is cropped and resized, so zooming stays fast on large maps.
            left, top, right, bottom = v.visible_map_rect(w, h)
            cl, ct, cr, cb = max(0, int(left)), max(0, int(top)), min(map_w, int(right) + 1), min(map_h, int(bottom) + 1)
            if cr > cl and cb > ct:
                size = (max(1, int((cr - cl) * v.scale)), max(1, int((cb - ct) * v.scale)))
                self._photo = ImageTk.PhotoImage(self._image.crop((cl, ct, cr, cb)).resize(size, Image.BILINEAR))
                sx, sy = v.to_screen(cl, ct)
                c.create_image(sx, sy, image=self._photo, anchor="nw")
        else:
            x0, y0 = v.to_screen(0, 0)
            x1, y1 = v.to_screen(map_w, map_h)
            c.create_rectangle(x0, y0, x1, y1, outline="#3a4654", fill="#161c22")
        radius = max(3, min(10, 5 * v.scale))
        for poi in self.pois:
            category = poi.get("category", "other") if poi.get("category") in CATEGORIES else "other"
            if not self.category_vars[category].get():
                continue
            px, py = v.to_screen(poi["x"], poi["y"])
            if -20 <= px <= w + 20 and -20 <= py <= h + 20:
                c.create_oval(px - radius, py - radius, px + radius, py + radius, fill=CATEGORIES[category][1], outline="black")
                if v.scale >= 0.9 and poi.get("label"):
                    c.create_text(px + radius + 3, py, text=poi["label"], anchor="w", fill="white", font=("Arial", 9))
        c.create_text(8, h - 8, text=f"zoom {v.scale:.2f}x", anchor="sw", fill="#8899aa", font=("Consolas", 9))

    # ---- Settings -------------------------------------------------------------------------------------------------------------------

    def _schedule_save(self) -> None:
        if self._loading or not self.settings_path:
            return
        if self._save_job is not None:
            self.window.after_cancel(self._save_job)
        self._save_job = self.window.after(800, self._save_now)  # several changes in a row (e.g. dragging the window) are saved once

    def _save_now(self) -> None:
        self._save_job = None
        if not self.settings_path:
            return
        try:
            if self.window.state() == "normal":  # the geometry of a hidden or minimized window is not worth keeping
                self.settings["geometry"] = self.window.geometry()
        except Exception:
            pass
        self.settings["opacity"] = int(self.opacity.get())
        self.settings["categories"] = {cid: var.get() for cid, var in self.category_vars.items()}
        self.settings["criteria"] = self.criteria()
        self.settings["seed"] = self.current_seed["id"] if self.current_seed else ""
        save_settings(self.settings_path, self.settings)
