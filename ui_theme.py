"""Local wallpaper preferences; image data never leaves the computer."""
import json
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps


class Wallpaper:
    def __init__(self, root, directory):
        self.root, self.directory = root, Path(directory)
        self.settings = self.directory / 'ui_settings.json'
        self.default = self.directory / 'assets' / 'background_anime.png'
        self.custom = self.directory / 'assets' / 'background_custom.png'
        self.opacity = .76
        self.background = None
        self.background_mode = "solid"
        try:
            settings = json.loads(self.settings.read_text(encoding='utf-8'))
            self.use_custom = settings.get('custom_background', False)
            self.background_mode = settings.get('background_mode', 'solid')
            self.opacity = max(.55,min(1.0,float(settings.get('opacity', .76))))
        except (OSError, ValueError, AttributeError):
            self.use_custom = False
        self.original = None
        self.load()

    def load(self):
        if self.background_mode == 'solid':
            self.original = Image.new('RGB', (2, 2), '#191b2e')
            return
        path = self.custom if self.use_custom and self.custom.is_file() else self.default
        try:
            with Image.open(path) as source:
                self.original = ImageOps.exif_transpose(source).convert('RGB')
        except (OSError, ValueError):
            self.original = None

    def draw(self, event=None):
        canvas = self.canvas
        width = max(canvas.winfo_width(), 700)
        canvas.delete('all')
        if hasattr(self, '_scene'):
            x=canvas.winfo_rootx()-self.root.winfo_rootx()
            y=canvas.winfo_rooty()-self.root.winfo_rooty()
            picture=self._scene.crop((x,y,x+width,y+105))
            self.photo=ImageTk.PhotoImage(picture,master=self.root)
            canvas.create_image(0,0,image=self.photo,anchor='nw')
        canvas.create_text(20, 26, text='决斗链接助手', anchor='w', fill='#ffffff', font=('Microsoft YaHei UI', 18, 'bold'))
        canvas.create_text(20, 63, text='任务队列  /  自动战斗  /  角色训练', anchor='w', fill='#b3b8d3', font=('Microsoft YaHei UI', 10))
        canvas.create_text(20, 86, text=getattr(self,'shortcut_text','Tab 开始 / 暂停    ·    F9 停止'), anchor='w', fill='#bcccec', font=('Microsoft YaHei UI', 9))

    def save(self):
        temporary = self.settings.with_suffix('.tmp')
        temporary.write_text(json.dumps({'custom_background': self.use_custom, 'opacity':self.opacity, 'background_mode':self.background_mode}), encoding='utf-8')
        temporary.replace(self.settings)
        self.load()
        if self.background is not None:self.schedule_render()
        else:self.draw()

    def install_background(self, viewport):
        # One native, opaque window. Background slices simulate translucent
        # panels without moving a second window or fading the title bar.
        self.root.attributes('-alpha', 1.0)
        self.background = viewport
        self.style = ttk.Style(self.root)
        self._render_job = None
        self._last_view = None
        self._slices = {}
        self._background_item = viewport.create_image(0, 0, anchor='nw')
        viewport.tag_lower(self._background_item)
        self.root.bind('<Configure>', self.on_root_configure, add='+')
        viewport.bind('<Configure>', self.schedule_render, add='+')
        self.root.after_idle(self.schedule_render)

    def set_opacity(self, value):
        self.opacity = max(.55, min(1.0,value))
        self.root.attributes('-alpha', 1.0)
        self.schedule_render()

    def on_root_configure(self, event):
        if event.widget is not self.root:return
        size=(self.root.winfo_width(),self.root.winfo_height())
        # Moving the window leaves every client-relative pixel unchanged.
        if size != self._last_view:self.schedule_render()

    def schedule_render(self, event=None):
        if self.background is None:return
        if self._render_job is not None:self.root.after_cancel(self._render_job)
        self._render_job=self.root.after(90,self.draw_background)

    def draw_background(self):
        self._render_job = None
        if self.original is None or self.background is None:return
        size=(max(1,self.root.winfo_width()),max(1,self.root.winfo_height()))
        self._last_view=size
        canvas=self.background
        if self.background_mode == 'solid':
            # Native colors need no image allocation, PNG encoding or widget traversal.
            canvas.configure(background='#191b2e')
            canvas.itemconfigure(self._background_item,image='')
            if hasattr(self,'_scene'):del self._scene
            self.canvas.configure(background='#191b2e')
            self.draw()
            return
        picture=ImageOps.fit(self.original,size,centering=(.60,.5))
        self._scene=Image.blend(picture,Image.new('RGB',size,'#191b2e'),self.opacity)
        x=canvas.winfo_rootx()-self.root.winfo_rootx()
        y=canvas.winfo_rooty()-self.root.winfo_rooty()
        tile=self._scene.crop((x,y,x+canvas.winfo_width(),y+canvas.winfo_height()))
        self.background_photo=ImageTk.PhotoImage(tile,master=self.root)
        canvas.itemconfigure(self._background_item,image=self.background_photo)
        canvas.coords(self._background_item,canvas.canvasx(0),canvas.canvasy(0))
        # Panels stay opaque: changing ttk image elements triggers geometry work
        # across the entire application, including newly created dialogs.
        self.draw()

    def choose(self):
        path = filedialog.askopenfilename(parent=self.root, title='导入背景图片', filetypes=[('背景图片', '*.png *.jpg *.jpeg *.webp *.bmp'), ('所有文件', '*.*')])
        if not path:
            return
        try:
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert('RGB')
                image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
                self.custom.parent.mkdir(exist_ok=True)
                temporary = self.custom.with_suffix('.tmp')
                image.save(temporary, format='PNG')
                temporary.replace(self.custom)
            self.use_custom = True
            self.background_mode = 'image'
            self.save()
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            messagebox.showerror('背景导入失败', str(error), parent=self.root)

    def restore(self):
        self.background_mode = 'solid'
        self.use_custom = False
        self.save()


def apply_theme(style):
    style.theme_use('clam')
    style.configure('.', background='#191b2e', foreground='#e9eaf6', font=('Microsoft YaHei UI', 9))
    style.configure('TButton', padding=(12, 7), background='#303451', borderwidth=0, relief='flat')
    style.map('TButton', background=[('active', '#484d76'), ('disabled', '#25283e')], foreground=[('disabled', '#8493ad')])
    style.configure('Accent.TButton', background='#7463c9', foreground='#ffffff', padding=(16,9))
    style.map('Accent.TButton', background=[('disabled','#353348'),('pressed','#5c4ba8'),('active','#8978df')], foreground=[('disabled','#9190a3')])
    style.configure('TSpinbox', fieldbackground='#262a43', arrowcolor='#b5c9ee', padding=5)
    style.configure('TEntry', fieldbackground='#262a43', insertcolor='white', padding=5, borderwidth=0)
    style.configure('TCombobox', fieldbackground='#262a43', arrowcolor='#b5c9ee')
    style.map('TCombobox', fieldbackground=[('readonly', '#262a43'), ('disabled', '#22253a')], foreground=[('readonly', '#e9eaf6'), ('disabled', '#8190aa')])
    style.configure('Treeview', background='#202339', fieldbackground='#202339', rowheight=32, borderwidth=0)
    style.configure('Treeview.Heading', background='#292d46', padding=(8, 9), relief='flat', font=('Microsoft YaHei UI', 9, 'bold'))
    style.map('Treeview', background=[('selected', '#50537d')], foreground=[('selected', '#ffffff')])
    style.configure('TNotebook', background='#191b2e', borderwidth=0)
    style.configure('TNotebook.Tab', borderwidth=0, padding=(16, 8), background='#262a43')
    style.map('TNotebook.Tab', background=[('selected', '#464569')], foreground=[('selected', '#ffffff')])
    style.configure('Muted.TLabel', foreground='#a6b7cf')
    style.configure('TLabelframe', bordercolor='#30344d', relief='solid', borderwidth=1)
    style.configure('TSeparator', background='#393e5c')
    style.configure('TLabel', background='#191b2e')
    style.configure('TFrame', background='#191b2e')
    style.configure('TCheckbutton', background='#191b2e')
    style.map('TCheckbutton', background=[('active', '#191b2e')])
    style.configure('TLabelframe', background='#191b2e')
    style.configure('TLabelframe.Label', background='#191b2e', foreground='#c4b5fd')


def configure_dialog(window, parent, width=560, height=480, minimum=(440, 360)):
    """Consistent opaque dialogs, constrained to the available screen."""
    window.configure(background='#191b2e')
    window.transient(parent)
    sw, sh = window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(width, sw-60), min(height, sh-100)
    x = max(0, min(sw-width, parent.winfo_rootx()+(parent.winfo_width()-width)//2))
    y = max(0, min(sh-height-50, parent.winfo_rooty()+(parent.winfo_height()-height)//2))
    window.geometry(f'{width}x{height}+{x}+{y}')
    window.minsize(min(minimum[0], width), min(minimum[1], height))

