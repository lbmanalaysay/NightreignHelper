"""Draft of the map overlay window (Tk). Zoom with the mouse wheel or +/-, drag to pan, double click to fit the map."""

from tkinter import Toplevel, Canvas, Frame, Button, Label, StringVar, BooleanVar, Checkbutton, OptionMenu, Scale, HORIZONTAL, LEFT, TOP, BOTH, X
from os import path
from PIL import Image, ImageTk
from lib.map_view import ViewTransform, load_map_data, ZOOM_STEP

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


class MapOverlay:
    def __init__(self, root, maps_path: str, width: int = 900, height: int = 640):
        self.maps_path = maps_path
        self.maps, self.seeds = load_map_data(maps_path)
        self.view = ViewTransform()
        self.window = Toplevel(root)
        self.window.title("Map Overlay")
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.9)
        self.window.geometry(f"{width}x{height}+40+40")
        self.window.protocol("WM_DELETE_WINDOW", self.hide)

        bar = Frame(self.window)
        bar.pack(side=TOP, fill=X)
        self.lords = ["All"] + sorted({s.get("nightlord", "?") for s in self.seeds})
        self.lord_var = StringVar(value="All")
        OptionMenu(bar, self.lord_var, *self.lords, command=lambda _: self.update_seed_menu()).pack(side=LEFT, padx=(4, 0))
        self.seed_var = StringVar()
        self.seed_bar = Frame(bar)
        self.seed_bar.pack(side=LEFT)
        self.seed_menu = None
        Button(bar, text="+", width=3, command=lambda: self.zoom_center(ZOOM_STEP)).pack(side=LEFT)
        Button(bar, text="-", width=3, command=lambda: self.zoom_center(1 / ZOOM_STEP)).pack(side=LEFT)
        Button(bar, text="Fit", command=self.fit).pack(side=LEFT, padx=4)
        Label(bar, text="Opacity").pack(side=LEFT, padx=(12, 2))
        opacity = Scale(bar, from_=30, to=100, orient=HORIZONTAL, length=110, command=lambda v: self.window.attributes("-alpha", int(v) / 100))
        opacity.set(90)
        opacity.pack(side=LEFT)

        filter_bar = Frame(self.window)
        filter_bar.pack(side=TOP, fill=X)
        self.category_vars = {}
        for cid, (label, color) in CATEGORIES.items():
            var = BooleanVar(value=True)
            self.category_vars[cid] = var
            Checkbutton(filter_bar, text=label, variable=var, fg=color, selectcolor="#222", command=self.redraw).pack(side=LEFT, padx=2)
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

        self._drag_last = (0, 0)
        self._image: Image.Image | None = None
        self._photo = None
        self.map_size = (1000, 1000)
        self.pois: list[dict] = []
        self.visible_seeds: list[dict] = []
        self.update_seed_menu()

    @staticmethod
    def _seed_name(seed: dict) -> str:
        return f"{seed['id']}  {seed.get('nightlord', '')}  ({seed['map']})"

    def update_seed_menu(self) -> None:
        """Rebuilds the seed list for the selected Nightlord."""
        lord = self.lord_var.get()
        self.visible_seeds = [s for s in self.seeds if lord == "All" or s.get("nightlord") == lord]
        names = [self._seed_name(s) for s in self.visible_seeds] or ["(no map data)"]
        if self.seed_menu is not None:
            self.seed_menu.destroy()
        self.seed_var.set(names[0])
        self.seed_menu = OptionMenu(self.seed_bar, self.seed_var, *names, command=lambda _: self.load_seed())
        self.seed_menu.pack(side=LEFT)
        self.load_seed()

    def load_seed(self) -> None:
        names = [self._seed_name(s) for s in self.visible_seeds]
        if self.seed_var.get() not in names:
            self._image, self.pois = None, []
            self.info_var.set("No map data found. Run tools/build_map_data.py to create resources/maps.")
            return self.redraw()
        seed = self.visible_seeds[names.index(self.seed_var.get())]
        self.info_var.set(
            f"{seed.get('nightlord', '')} | Event: {seed.get('event') or 'none'}\n"
            f"Night 1: {seed['night1']['boss']} (circle: {seed['night1']['circle']})   "
            f"Night 2: {seed['night2']['boss']} (circle: {seed['night2']['circle']})"
            if "night1" in seed
            else ""
        )
        map_info = next(m for m in self.maps if m["id"] == seed["map"])
        self.map_size = tuple(map_info["size"])
        self.pois = seed.get("pois", [])
        self._image = None
        image_file = map_info.get("image")
        if image_file and path.isfile(path.join(self.maps_path, image_file)):
            self._image = Image.open(path.join(self.maps_path, image_file)).convert("RGB")
        self.fit()

    def show(self) -> None:
        self.window.deiconify()

    def hide(self) -> None:
        self.window.withdraw()

    def fit(self) -> None:
        self.view.fit(*self.map_size, max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height()))
        self.redraw()

    def zoom_center(self, factor: float) -> None:
        self.zoom_at(self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2, factor)

    def zoom_at(self, sx: float, sy: float, factor: float) -> None:
        self.view.zoom_at(sx, sy, factor)
        self.redraw()

    def _start_drag(self, event) -> None:
        self._drag_last = (event.x, event.y)

    def _drag(self, event) -> None:
        self.view.pan(event.x - self._drag_last[0], event.y - self._drag_last[1])
        self._drag_last = (event.x, event.y)
        self.redraw()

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
            for i in range(1, 10):  # plain grid when there is no map image
                gx, gy = v.to_screen(map_w * i / 10, map_h * i / 10)
                c.create_line(gx, y0, gx, y1, fill="#232c35")
                c.create_line(x0, gy, x1, gy, fill="#232c35")
        radius = max(3, min(10, 5 * v.scale))
        for poi in self.pois:
            category = poi.get("category", "other") if poi.get("category") in CATEGORIES else "other"
            if not self.category_vars[category].get():
                continue
            px, py = v.to_screen(poi["x"], poi["y"])
            if -20 <= px <= w + 20 and -20 <= py <= h + 20:
                color = CATEGORIES[category][1]
                c.create_oval(px - radius, py - radius, px + radius, py + radius, fill=color, outline="black")
                if v.scale >= 0.9 and poi.get("label"):
                    c.create_text(px + radius + 3, py, text=poi["label"], anchor="w", fill="white", font=("Arial", 9))
        c.create_text(8, h - 8, text=f"zoom {v.scale:.2f}x", anchor="sw", fill="#8899aa", font=("Consolas", 9))
