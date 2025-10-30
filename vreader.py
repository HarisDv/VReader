# vreader_combined.py
import io
import os
import json
import sqlite3
import zipfile
import random
from kivy.animation import Animation
from kivy.uix.relativelayout import RelativeLayout
from kivy.uix.stencilview import StencilView
import requests
from pathlib import Path
from PIL import Image as PILImage
from kivy.graphics import Color, Rectangle
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.button import Button
from kivy.uix.image import Image as KivyImage
from kivy.uix.image import Image, AsyncImage
from kivy.uix.label import Label
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.slider import Slider
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.core.image import Image as CoreImage
from kivy.uix.behaviors import ButtonBehavior
from kivy.core.window import Window
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label

class ComicCard(ButtonBehavior, BoxLayout):
    def __init__(self, title, filepath, thumb=None, details="No details", genres_str="No genres", cover_url=None, **kwargs):
        super().__init__(orientation="vertical", size_hint=(None, None),
                         size=(dp(150), dp(250)), spacing=dp(5), padding=dp(5), **kwargs)

        # --- Background ---
        with self.canvas.before:
            Color(0.2, 0.2, 0.2, 1)
            self.rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=lambda inst, val: setattr(self.rect, "size", val))
        self.bind(pos=lambda inst, val: setattr(self.rect, "pos", val))

        # --- Cover ---
        if cover_url:
            self.img = AsyncImage(source=cover_url, size_hint_y=0.8, allow_stretch=True, keep_ratio=True)
        elif thumb and os.path.exists(thumb):
            self.img = Image(source=thumb, size_hint_y=0.8, allow_stretch=True, keep_ratio=True)
        else:
            self.img = Label(text="No cover", size_hint_y=0.8)

        # --- Title ---
        self.lbl = Label(text=title, size_hint_y=0.2, halign="center", valign="middle")
        self.lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        # --- Details & Genres (marquee) ---
        self.details_view = StencilView(size_hint_y=1, opacity=0)
        self.marquee_box = BoxLayout(orientation="vertical", size_hint=(None, None), spacing=dp(5))

        # Description label
        self.details_lbl = Label(
            text=details or "No details",
            size_hint=(None, None),
            halign="left",
            valign="middle"
        )
        self.details_lbl.bind(texture_size=lambda inst, val: setattr(inst, "size", val))
        self.details_lbl.texture_update()

        # Genre label
        self.genre_lbl = Label(
            text=genres_str or "No genres",
            size_hint=(None, None),
            halign="left",
            valign="middle"
        )
        self.genre_lbl.bind(texture_size=lambda inst, val: setattr(inst, "size", val))
        self.genre_lbl.texture_update()

        # Add to marquee box
        self.marquee_box.add_widget(self.genre_lbl)
        self.marquee_box.add_widget(self.details_lbl)
        self.marquee_box.width = max(self.details_lbl.width, self.genre_lbl.width) + dp(10)
        self.marquee_box.height = self.details_lbl.height + self.genre_lbl.height + dp(5)

        self.details_view.add_widget(self.marquee_box)

        # Add widgets to card
        self.add_widget(self.img)
        self.add_widget(self.lbl)
        self.add_widget(self.details_view)

        # Hover detection
        Window.bind(mouse_pos=self.on_mouse_pos)

    # --- Scroll ---
    def start_scroll(self):
        self.stop_scroll()
        self.marquee_box.x = self.details_view.width
        total_width = max(self.details_lbl.width, self.genre_lbl.width) + dp(20)
        speed = 120  # pixels per second
        duration = total_width / speed
        anim = Animation(x=-total_width, duration=duration)
        anim.bind(on_complete=lambda *a: self.start_scroll())
        anim.start(self.marquee_box)

    def stop_scroll(self):
        Animation.cancel_all(self.marquee_box)
        self.marquee_box.x = 0

    # --- Hover ---
    def on_mouse_pos(self, window, pos):
        if self.collide_point(*self.to_widget(*pos)):
            self.details_view.opacity = 1
            self.img.opacity = 0.2
            self.start_scroll()
        else:
            self.details_view.opacity = 0
            self.img.opacity = 1
            self.stop_scroll()


# ------------------------------------------------
# Config
# ------------------------------------------------
DB_PATH = "library.db"
LIBRARY_FOLDER = "library"  # folder relative to where script is run

# ------------------------------------------------
# MangaDex API Integration
# ------------------------------------------------
def fetch_metadata(query):
    """Fetch metadata from MangaDex API"""
    try:
        resp = requests.get("https://api.mangadex.org/manga", params={"title": query})
        data = resp.json()
        if not data["data"]:
            return None

        manga = data["data"][0]
        manga_id = manga["id"]

        # --- title / desc ---
        title = manga["attributes"]["title"].get("en", query)
        desc = manga["attributes"].get("description", {}).get("en", "No description")

        # --- genres ---
        genres = []
        for tag in manga["attributes"].get("tags", []):
            name = tag["attributes"]["name"].get("en")
            if name:
                genres.append(name)
        genres_str = ", ".join(genres) if genres else "No genres"

        # --- cover ---
        cover_rel = None
        rel_resp = requests.get("https://api.mangadex.org/cover", params={"manga[]": manga_id})
        rel_data = rel_resp.json()
        if rel_data["data"]:
            cover_rel = rel_data["data"][0]["attributes"]["fileName"]

        cover_url = f"https://uploads.mangadex.org/covers/{manga_id}/{cover_rel}" if cover_rel else None

        return {
            "id": manga_id,
            "title": title,
            "description": desc,
            "genre": genres_str,
            "cover_url": cover_url,
        }
    except Exception as e:
        print("Metadata fetch failed:", e)
        return None

# ------------------------------------------------
# DB & Scanner
# ------------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Base table
    c.execute("""
        CREATE TABLE IF NOT EXISTS library (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filepath TEXT UNIQUE,
            title TEXT,
            cover_thumb TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS history (
            filepath TEXT PRIMARY KEY,
            page INTEGER
        )
    """)

    # Ensure extra columns exist
    def ensure_column(name, coldef):
        try:
            c.execute(f"ALTER TABLE library ADD COLUMN {name} {coldef}")
            print(f"Added column {name}")
        except sqlite3.OperationalError:
            pass  # already exists

    ensure_column("cover_url", "TEXT")
    ensure_column("description", "TEXT")
    ensure_column("genre", "TEXT")
    ensure_column("manga_id", "TEXT")

    conn.commit()
    conn.close()


def scan_library(folder):
    """Walk library folder for .cbz files, create thumbnails, fetch metadata, and create DB entries."""
    folder = Path(folder)
    if not folder.exists():
        print(f"Library folder '{folder}' does not exist. Please create it and add your comics.")
        return
        
    thumbs_dir = folder / "thumbnails"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    for cbz_file in folder.rglob("*.cbz"):
        parent_folder = cbz_file.parent.name if cbz_file.parent != folder else cbz_file.stem
        title = cbz_file.stem
        thumb_path, cover_url, description, genre, manga_id = None, None, "No details", "No genres", None

        # --- thumbnail ---
        try:
            with zipfile.ZipFile(cbz_file, "r") as zf:
                images = [f for f in zf.namelist() if f.lower().endswith((".png", ".jpg", ".jpeg"))]
                if images:
                    images.sort()
                    first_img = images[0]
                    data = zf.read(first_img)
                    thumb_path = thumbs_dir / (cbz_file.stem + ".jpg")
                    if not thumb_path.exists():
                        pil = PILImage.open(io.BytesIO(data))
                        pil.thumbnail((240, 360))
                        pil.convert("RGB").save(thumb_path, "JPEG")
        except Exception as e:
            print("Thumbnail creation error", cbz_file, e)

        # --- metadata ---
        try:
            metadata = fetch_metadata(parent_folder)
            if metadata:
                manga_id = metadata["id"]
                cover_url = metadata["cover_url"]
                description = metadata["description"]
                genre = metadata["genre"]
            if not cover_url and thumb_path:
                cover_url = str(thumb_path)
        except Exception as e:
            print("Metadata fetch error for", parent_folder, e)

        # --- save to DB ---
        c.execute("""
            INSERT OR REPLACE INTO library 
            (filepath, title, cover_thumb, cover_url, description, genre, manga_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (str(cbz_file), title, str(thumb_path) if thumb_path else None,
              cover_url, description, genre, manga_id))

    conn.commit()
    conn.close()
    print(f"Library scan complete. Found comics in {folder}")


# ------------------------------------------------
# CBZ extractor (used by the reader)
# ------------------------------------------------
def extract_cbz(filepath):
    pages = []
    with zipfile.ZipFile(filepath, 'r') as cbz:
        files = [f for f in cbz.namelist() if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
        files.sort()
        for f in files:
            data = cbz.read(f)
            pages.append((f, data))
    return pages

# ------------------------------------------------
# Library Screen (grid of thumbnails)
class LibraryScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Clock.schedule_once(lambda dt: self.populate_library(), 0.1)

    def populate_library(self):
        self.clear_widgets()
        self.main_layout = BoxLayout(orientation="vertical")

        refresh_btn = Button(
            text="Scan Library",
            size_hint_y=None,
            height=dp(40)
        )
        refresh_btn.bind(on_release=lambda x: self.refresh_db())
        self.main_layout.add_widget(refresh_btn)

        self.scroll = ScrollView(
            size_hint=(1, 1),
            do_scroll_x=False,
            do_scroll_y=True
        )
        self.container = GridLayout(
            cols=3,
            spacing=dp(20),
            padding=[dp(20)] * 4,
            size_hint_y=None,
            size_hint_x=1,
            row_default_height=dp(250),
            row_force_default=True
        )
        self.container.bind(minimum_height=self.container.setter("height"))
        self.scroll.add_widget(self.container)
        self.main_layout.add_widget(self.scroll)
        self.add_widget(self.main_layout)

    def refresh_db(self):
        self.container.clear_widgets()
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT title, filepath, cover_thumb, cover_url, description, genre FROM library ORDER BY title")
        rows = c.fetchall()
        conn.close()

        for title, filepath, thumb, cover_url, description, genre in rows:
            display_title = title if len(title) <= 20 else title[:17] + "..."
            card = ComicCard(
                title=display_title,
                filepath=filepath,
                thumb=thumb,
                cover_url=cover_url,
                details=description,
                genres_str=genre
            )
             
            card.bind(on_release=lambda inst, f=filepath: self.open_reader(f))
            self.container.add_widget(card)

    def open_reader(self, filepath):
        app = App.get_running_app()
        # lazy-create reader screen
        if not hasattr(app, "reader_screen") or app.reader_screen is None:
            app.reader_screen = ReaderScreen(name="reader")
            app.sm.add_widget(app.reader_screen)
        app.reader_screen.open_cbz(filepath)
        app.sm.current = "reader"

# ------------------------------------------------
# Reader Screen - ported from your vreader.py logic
# ------------------------------------------------
class ReaderScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # state
        self.pagelist = []
        self.current_page = 0
        self.current_file = None
        self.doubleview = False
        self.direction = False  # False = LTR, True = RTL

        # UI root
        self.layout = BoxLayout(orientation="vertical")
        self.add_widget(self.layout)

        # build UI
        self.build_ui()

    def build_ui(self):
        # --- Top bar ---
        topbar = BoxLayout(size_hint_y=0.1)
        self.direction_btn = ToggleButton(text="→", size_hint_x=None, width=80)
        self.direction_btn.bind(on_press=self.toggle_direction)
        toggle = ToggleButton(text="Double View", size_hint_x=None, width=120)
        toggle.bind(on_press=self.toggle_double_view)
        back_btn = Button(text="Library", size_hint_x=None, width=80)
        back_btn.bind(on_press=lambda x: self.go_library())
        topbar.add_widget(self.direction_btn)
        topbar.add_widget(toggle)
        topbar.add_widget(back_btn)
        self.layout.add_widget(topbar)

        # --- Page container (centered block) ---
        self.page_box = AnchorLayout(anchor_x="center", anchor_y="center")
        self.pages_container = BoxLayout(spacing=3)  # gap controlled by slider
        self.img1 = Image(allow_stretch=True, keep_ratio=True)
        self.img2 = Image(allow_stretch=True, keep_ratio=True)
        self.pages_container.add_widget(self.img1)
        self.pages_container.add_widget(self.img2)
        self.page_box.add_widget(self.pages_container)
        self.layout.add_widget(self.page_box)

        # --- Bottom controls ---
        bottom_box = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(40))
        self.gap_label = Label(text=f"Gap:0", size_hint_x=None, width=80)
        self.gap_slider = Slider(min=0, max=200, value=0)
        self.gap_slider.bind(value=self.on_gap_change)
        bottom_box.add_widget(self.gap_label)
        bottom_box.add_widget(self.gap_slider)

        self.page_label = Label(text=f"0/0", size_hint_x=None, width=120)
        self.page_slider = Slider(min=1, max=1, value=1)
        self.page_slider.bind(value=self.on_page_slider_change)
        bottom_box.add_widget(self.page_label)
        bottom_box.add_widget(self.page_slider)
        self.layout.add_widget(bottom_box)

        # --- Navigation buttons ---
        nav_bar = BoxLayout(size_hint_y=0.1)
        btn_back = Button(text="-")
        btn_back.bind(on_press=self.back_page)
        btn_next = Button(text="+")
        btn_next.bind(on_press=self.next_page)
        nav_bar.add_widget(btn_back)
        nav_bar.add_widget(btn_next)
        self.layout.add_widget(nav_bar)

        # bind keys and resize
        Window.bind(on_key_down=self.on_key_down)
        Window.bind(on_resize=lambda *a: self.adjust_doubleview_sizes())

    # -------------- UI helpers --------------
    def go_library(self):
        app = App.get_running_app()
        app.sm.current = "library"

    def open_cbz(self, filepath):
        # convenience for external callers
        self.open_file(filepath)

    def open_file(self, filepath):
        self.current_file = filepath
        self.pagelist = extract_cbz(filepath)
        last_page = self.load_last_page(filepath)
        self.current_page = max(0, min(last_page, len(self.pagelist) - 1))
        self.page_slider.max = max(1, len(self.pagelist))
        self.load_page(self.current_page)

    def on_key_down(self, window, key, scancode, codepoint, modifier):
        if key == 276:  # left
            self.back_page(None)
        elif key == 275:  # right
            self.next_page(None)

    def toggle_double_view(self, btn):
        self.doubleview = not self.doubleview
        self.load_page(self.current_page)

    def toggle_direction(self, btn):
        self.direction = not self.direction
        self.direction_btn.text = "←" if self.direction else "→"
        self.load_page(self.current_page)

    def on_page_slider_change(self, slider, value):
        if not self.pagelist:
            return
        if self.direction:
            page_index = len(self.pagelist) - int(value)
        else:
            page_index = int(value) - 1
        page_index = max(0, min(page_index, len(self.pagelist) - 1))
        if page_index != self.current_page:
            self.load_page(page_index)

    def on_gap_change(self, slider, value):
        value = int(value)
        self.pages_container.spacing = value
        self.gap_label.text = f"Gap:{value}"
        self.adjust_doubleview_sizes()

    def adjust_doubleview_sizes(self):
        width, height = Window.width, Window.height
        gap = int(self.pages_container.spacing)
        if self.doubleview and self.img1.texture and self.img2.texture:
            self.img1.size_hint_x = None
            self.img2.size_hint_x = None
            # split the available width minus gap between two images
            self.img1.width = max(10, (width - gap) // 2)
            self.img2.width = max(10, (width - gap) // 2)
        else:
            self.img1.size_hint_x = None
            self.img1.width = width
            self.img2.width = 0

    # -------------- Page handling --------------
    def _get_texture_from_bytes(self, filename, data):
        buffer = io.BytesIO(data)
        ext = filename.split(".")[-1].lower()
        cim = CoreImage(buffer, ext=ext)
        return cim.texture

    def load_page(self, index):
        if not self.pagelist:
            return
        index = max(0, min(index, len(self.pagelist) - 1))
        self.current_page = index

        def _get_texture(idx):
            if idx < 0 or idx >= len(self.pagelist):
                return None
            filename, data = self.pagelist[idx]
            return self._get_texture_from_bytes(filename, data)

        if self.doubleview:
            if self.direction:  # RTL
                right_idx = self.current_page
                left_idx = self.current_page - 1 if self.current_page > 0 else -1
            else:  # LTR
                left_idx = self.current_page
                right_idx = self.current_page + 1 if (self.current_page + 1) < len(self.pagelist) else -1

            self.img1.texture = _get_texture(left_idx)
            self.img2.texture = _get_texture(right_idx)

            if self.direction:
                if left_idx >= 0:
                    self.page_label.text = f"{right_idx+1}-{left_idx+1}/{len(self.pagelist)}"
                else:
                    self.page_label.text = f"{right_idx+1}/{len(self.pagelist)}"
            else:
                if right_idx >= 0 and right_idx < len(self.pagelist):
                    self.page_label.text = f"{left_idx+1}-{right_idx+1}/{len(self.pagelist)}"
                else:
                    self.page_label.text = f"{left_idx+1}/{len(self.pagelist)}"
        else:
            self.img1.texture = _get_texture(self.current_page)
            self.img2.texture = None
            self.page_label.text = f"{self.current_page+1}/{len(self.pagelist)}"

        # slider and sizing
        self.page_slider.max = max(1, len(self.pagelist))
        if self.direction:
            self.page_slider.value = max(1, len(self.pagelist) - self.current_page)
        else:
            self.page_slider.value = self.current_page + 1

        # persist last page to history (debounced would be better but keep simple)
        self.save_last_page(self.current_file, self.current_page)
        self.adjust_doubleview_sizes()

    def next_page(self, instance):
        if not self.pagelist:
            return
        step = 2 if self.doubleview else 1
        if self.direction:
            new = max(self.current_page - step, 0)
        else:
            new = min(self.current_page + step, len(self.pagelist) - 1)
        self.load_page(new)

    def back_page(self, instance):
        if not self.pagelist:
            return
        step = 2 if self.doubleview else 1
        if self.direction:
            new = min(self.current_page + step, len(self.pagelist) - 1)
        else:
            new = max(self.current_page - step, 0)
        self.load_page(new)

    # -------------- DB history --------------
    def save_last_page(self, filepath, page):
        if not filepath:
            return
        conn = sqlite3.connect(DB_PATH)
        try:
            c = conn.cursor()
            c.execute("INSERT OR REPLACE INTO history (filepath, page) VALUES (?, ?)", 
                     (filepath, int(page)))
            conn.commit()
        finally:
            conn.close()

    def load_last_page(self, filepath):
        if not filepath:
            return 0
        conn = sqlite3.connect(DB_PATH)
        try:
            c = conn.cursor()
            c.execute("SELECT page FROM history WHERE filepath = ?", (filepath,))
            row = c.fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

# ------------------------------------------------
# App: puts everything together
# ------------------------------------------------
class VReaderApp(App):
    def build(self):
        init_db()
        # scan library (blocking) - fast enough for modest collections
        scan_library(LIBRARY_FOLDER)

        self.sm = ScreenManager()
        self.library_screen = LibraryScreen(name="library")
        self.sm.add_widget(self.library_screen)

        # reader_screen created lazily on first open
        self.reader_screen = None
        self.sm.current = "library"

        return self.sm

if __name__ == "__main__":
    VReaderApp().run()