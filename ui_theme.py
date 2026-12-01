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
            self.original = Image.new('RGB', (2, 2), '#201f1d')
            return
        path = self.custom if self.use_custom and self.custom.is_file() else self.default
        try:
            with Image.open(path) as source:
                self.original = ImageOps.exif_transpose(source).convert('RGB')
        except (OSError, ValueError):
            self.original = None

    def draw(self, event=None):
        canvas = self.canvas
        w = canvas.winfo_width()
        h = 112
        canvas.configure(background='#181816')
        canvas.delete('all')
        # Faceted foil edge and engraved sun disc share the same diagonal.
        canvas.create_polygon(0,0,w*.58+42,0,w*.58-40,h,0,h,fill='#eddfbd',outline='')
        canvas.create_polygon(0,0,11,0,11,h,0,h,fill='#aa8650',outline='')
        for offset in (0,6,16):
            canvas.create_line(w*.58+52+offset,0,w*.58-30+offset,h,fill='#94734d')
        canvas.create_text(28,37,text='决斗链接助手',anchor='w',fill='#28251e',font=('Microsoft YaHei UI',24,'bold'))
        canvas.create_text(30,84,text=getattr(self,'shortcut_text','Tab 开始 / 暂停    ·    F9 停止'),
                           anchor='w',fill='#504939',font=('Microsoft YaHei UI',10))
        if w < 580:return
        x = round(w*.81)
        # Relief is drawn back to front: recessed body, protruding blocks, eye.
        def face(points, fill, edge='#48341b'):
            canvas.create_polygon(*[v+x if i%2==0 else v for i,v in enumerate(points)],
                                  fill=fill,outline=edge)
        def ring(cx,cy,rx,ry,fill,outline):
            canvas.create_oval(x+cx-rx,cy-ry,x+cx+rx,cy+ry,fill=fill,outline=outline)
        face((-65,39,58,29,4,109),'#735321')
        face((4,109,-11,88,19,85),'#3f311c')
        face((4,107,13,87,17,86),'#e2bc5f')
        face((-65,39,-50,31,40,21,58,29),'#d2a44b')
        face((-64,39,-46,37,-45,42,-54,44,-49,49,-54,52),'#f1d483')
        face((-44,37,-14,34,-18,40,-38,43,-40,47,-31,57,-37,61,-51,47,-47,44),'#775521')
        face((-31,56,-17,38,-11,36,-8,43,8,41,10,33,38,30,36,38,45,37,36,52,39,55,25,63,-25,78,-30,75,-28,69,-37,65),'#d8ad55')
        face((-25,60,-10,43,1,42,-13,54),'#f7e09b','#f7e09b')
        face((6,50,27,39,36,38,32,44,18,53),'#f7e09b','#f7e09b')
        face((-13,33,3,31,4,38,-11,40),'#ffdf87')
        face((-11,40,4,38,3,42,-10,44),'#795b26')
        face((39,30,58,29,48,45,44,43,49,35,39,36),'#f5d27c')
        ring(-4,15,18,17,'#997638','#48341b')
        ring(-3,13,16,15,'#e3bd63','#634b24')
        ring(-4,13,10,10,'#181816','#705524')
        canvas.create_line(x-26,31,x-22,19,x-12,13,x-7,18,fill='#272c36',width=5)
        canvas.create_line(x-24,26,x-21,19,x-13,15,fill='#99a1a8',width=1)
        face((-28,58,-17,56,-9,50,-2,49,6,50,11,54,24,53,25,56,10,59,4,64,-3,65,-12,63,-17,61,-27,62),'#8a652d')
        face((-28,57,-15,54,-8,49,0,48,8,51,12,53,24,52,24,54,10,56,5,53,-3,52,-11,55,-16,58,-28,60),'#f4cf79')
        ring(-2,58,7,6,'#d6a951','#493318')
        ring(-2,58,4,3,'#564019','#493318')
        for side in (-1,1):
            coords=(x+side*7,67,x+side*10,65,x+side*6,76,x+side*8,80,x+side*12,76)
            canvas.create_line(*coords,fill='#47361c',width=4,smooth=True)
            canvas.create_line(*coords,fill='#e2bb61',width=2,smooth=True)
        canvas.create_line(0,h-1,w,h-1,fill='#b58b54')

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
            canvas.configure(background='#201f1d')
            canvas.itemconfigure(self._background_item,image='')
            if hasattr(self,'_scene'):del self._scene
            self.canvas.configure(background='#201f1d')
            self.draw()
            return
        picture=ImageOps.fit(self.original,size,centering=(.60,.5))
        self._scene=Image.blend(picture,Image.new('RGB',size,'#201f1d'),self.opacity)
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


def style_title_bars(root):
    """Match native Windows captions whenever a Tk top-level is mapped."""
    import ctypes
    from ctypes import wintypes
    import sys
    if sys.platform != 'win32':
        return
    ancestor = ctypes.windll.user32.GetAncestor
    ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
    ancestor.restype = wintypes.HWND
    set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
    set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    def apply(window):
        if not window.winfo_exists() or window.overrideredirect():
            return
        hwnd = ancestor(window.winfo_id(), 2)
        def write(key, value):
            data = wintypes.DWORD(value)
            return set_attr(hwnd, key, ctypes.byref(data), ctypes.sizeof(data))
        if write(20, 1) != 0:
            write(19, 1)
        # DWM colors are COLORREF (BGR), in border/caption/text order.
        for key, color in ((34, 0x384348), (35, 0x1D1F20), (36, 0xD9EAF3)):
            write(key, color)
    def mapped(event):
        if isinstance(event.widget, (tk.Tk, tk.Toplevel)):
            apply(event.widget)
    root.bind_all('<Map>', mapped, add='+')
    root.after_idle(lambda: apply(root))


def apply_theme(style):
    style.theme_use('clam')
    style.configure('.', background='#201f1d', foreground='#f3ead9', font=('Microsoft YaHei UI', 9))
    style.configure('TButton', padding=(12, 7), background='#38352f', borderwidth=0, relief='flat')
    style.map('TButton', background=[('active', '#4c463a'), ('disabled', '#302e2a')], foreground=[('disabled', '#aba598')])
    style.configure('Accent.TButton', background='#e3c48b', foreground='#28251e', padding=(16,9))
    style.map('Accent.TButton', background=[('disabled','#302e2a'),('pressed','#d2ae76'),('active','#ffe5b6')], foreground=[('disabled','#aba598')])
    style.configure('TSpinbox', fieldbackground='#38352f', arrowcolor='#d6cbb7', padding=5)
    style.configure('TEntry', fieldbackground='#38352f', insertcolor='white', padding=5, borderwidth=0)
    style.configure('TCombobox', fieldbackground='#38352f', arrowcolor='#d6cbb7')
    style.map('TCombobox', fieldbackground=[('readonly', '#38352f'), ('disabled', '#302e2a')], foreground=[('readonly', '#f3ead9'), ('disabled', '#aba598')])
    style.configure('Vertical.TScrollbar', troughcolor='#201f1d', background='#484338', arrowcolor='#d6cbb7', bordercolor='#302e29')
    style.configure('TCheckbutton', indicatorbackground='#38352f', indicatorforeground='#e3c48b')
    style.map('TCheckbutton', indicatorbackground=[('selected','#655337'),('!selected','#38352f')])
    style.map('TNotebook.Tab', lightcolor=[('selected','#e3c48b')])
    style.configure('Treeview', background='#302e29', fieldbackground='#302e29', rowheight=32, borderwidth=0)
    style.configure('Treeview.Heading', background='#302e29', foreground='#d6cbb7', padding=(8, 9), relief='flat', font=('Microsoft YaHei UI', 9, 'bold'))
    style.map('Treeview', background=[('selected', '#655337')], foreground=[('selected', '#f3ead9')])
    style.configure('TNotebook', background='#201f1d', borderwidth=0)
    style.configure('TNotebook.Tab', borderwidth=0, padding=(16, 8), background='#38352f')
    style.map('TNotebook.Tab', background=[('selected', '#655337')], foreground=[('selected', '#f3ead9')])
    for surface in ('Treeview','Treeview.Heading','TEntry','TCombobox','TNotebook','TNotebook.Tab'):
        style.configure(surface, bordercolor='#4c463a', lightcolor='#4c463a', darkcolor='#302e29')
    style.configure('Section.TLabel', font=('Microsoft YaHei UI', 12, 'bold'), foreground='#e3c48b')
    style.configure('Footer.TFrame', background='#302e29')
    style.configure('Muted.TLabel', foreground='#d6cbb7')
    style.configure('TLabelframe', bordercolor='#4c463a', relief='solid', borderwidth=1)
    style.configure('TSeparator', background='#4c463a')
    style.configure('TLabel', background='#201f1d')
    style.configure('TFrame', background='#201f1d')
    style.configure('TCheckbutton', background='#201f1d')
    style.map('TCheckbutton', background=[('active', '#201f1d')])
    style.configure('TLabelframe', background='#201f1d')
    style.configure('TLabelframe.Label', background='#201f1d', foreground='#e3c48b')


def configure_dialog(window, parent, width=560, height=480, minimum=(440, 360)):
    """Consistent opaque dialogs, constrained to the available screen."""
    window.configure(background='#201f1d')
    window.transient(parent)
    sw, sh = window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(width, sw-60), min(height, sh-100)
    x = max(0, min(sw-width, parent.winfo_rootx()+(parent.winfo_width()-width)//2))
    y = max(0, min(sh-height-50, parent.winfo_rooty()+(parent.winfo_height()-height)//2))
    window.geometry(f'{width}x{height}+{x}+{y}')
    window.minsize(min(minimum[0], width), min(minimum[1], height))

