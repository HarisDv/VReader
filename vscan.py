import os, zipfile, io, sqlite3
from pathlib import Path
from PIL import Image

from kivy.app import App
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image as KivyImage
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label

# -------------------------------
# DB + SCANNER
# -------------------------------

DB_PATH = "library.db"
LIBRARY_FOLDER = r"C:\Users\burni\Documents\VReaderG"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS library (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filepath TEXT UNIQUE,
            title TEXT,
            cover_thumb TEXT
        )
    """)
    conn.commit()
    conn.close()

def scan_library(folder):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    for file in Path(folder).rglob("*.cbz"):
        title = file.stem
        thumb_path = None

        try:
            with zipfile.ZipFile(file, "r") as cbz:
                images = [f for f in cbz.namelist() if f.lower().endswith(("jpg","jpeg","png"))]
                if images:
                    first_img = sorted(images)[0]
                    data = cbz.read(first_img)
                    thumb_path = Path(folder) / "thumbnails" / (file.stem + ".jpg")
                    thumb_path.parent.mkdir(exist_ok=True)
                    img = Image.open(io.BytesIO(data))
                    img.thumbnail((200, 300))
                    img.save(thumb_path, "JPEG")
        except Exception as e:
            print("Error scanning", file, e)

        c.execute("""
            INSERT OR REPLACE INTO library (filepath, title, cover_thumb)
            VALUES (?, ?, ?)
        """, (str(file), title, str(thumb_path) if thumb_path else None))

    conn.commit()
    conn.close()

# -------------------------------
# SCREENS
# -------------------------------

class LibraryScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.refresh()

    def refresh(self):
        self.clear_widgets()
        scroll = ScrollView()
        layout = GridLayout(cols=3, spacing=10, padding=10, size_hint_y=None)
        layout.bind(minimum_height=layout.setter('height'))

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        for filepath, title, thumb in c.execute("SELECT filepath, title, cover_thumb FROM library"):
            btn = Button(size_hint_y=None, height=320, orientation="vertical")
            box = BoxLayout(orientation="vertical")
            if thumb and os.path.exists(thumb):
                img = KivyImage(source=thumb, size_hint_y=None, height=280)
                box.add_widget(img)
            lbl = Label(text=title, size_hint_y=None, height=40)
            box.add_widget(lbl)
            btn.add_widget(box)
            btn.bind(on_press=lambda instance, f=filepath: self.open_reader(f))
            layout.add_widget(btn)
        conn.close()

        scroll.add_widget(layout)
        self.add_widget(scroll)

    def open_reader(self, filepath):
        app = App.get_running_app()
        app.reader_screen.load_cbz(filepath)
        app.sm.current = "reader"

class ReaderScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.box = BoxLayout(orientation="vertical")
        self.add_widget(self.box)

    def load_cbz(self, filepath):
        self.box.clear_widgets()
        try:
            with zipfile.ZipFile(filepath, "r") as cbz:
                images = sorted([f for f in cbz.namelist() if f.lower().endswith(("jpg","jpeg","png"))])
                for imgfile in images:
                    data = cbz.read(imgfile)
                    tmp_path = f"_tmp_{os.path.basename(imgfile)}"
                    with open(tmp_path, "wb") as f:
                        f.write(data)
                    self.box.add_widget(KivyImage(source=tmp_path))
        except Exception as e:
            self.box.add_widget(Label(text=f"Error loading {filepath}: {e}"))

# -------------------------------
# APP
# -------------------------------

class VReaderApp(App):
    def build(self):
        init_db()
        scan_library(LIBRARY_FOLDER)

        self.sm = ScreenManager()
        self.library_screen = LibraryScreen(name="library")
        self.reader_screen = ReaderScreen(name="reader")

        self.sm.add_widget(self.library_screen)
        self.sm.add_widget(self.reader_screen)

        self.sm.current = "library"
        return self.sm

if __name__ == "__main__":
    VReaderApp().run()
