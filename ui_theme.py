"""Local wallpaper preferences; image data never leaves the computer."""
import json
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps


BG = '#090f1d'
CARD = '#121e32'
FIELD = '#0b1425'
EDGE = '#253955'
TEXT = '#edf5ff'
MUTED = '#9cafd0'
CYAN = '#57e3fa'
GOLD = '#ffcf78'
FONT = 'Microsoft YaHei UI'


def scale_for(root):
    # Tk reports physical pixels once the game capture backend enables per-monitor DPI.
    return max(1.0,min(1.5,float(root.tk.call('tk','scaling'))*.75,
                       (root.winfo_screenwidth()-44)/1000,(root.winfo_screenheight()-105)/795))


def px(widget,value):
    return round(value*getattr(widget._root(),'ui_scale',1.0))


def panel(parent, icon, title, tint=CYAN):
    u=lambda n:px(parent,n)
    frame = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=EDGE, highlightcolor=EDGE)
    head = tk.Frame(frame, bg=CARD)
    head.pack(fill='x', padx=u(16), pady=(u(12),u(10)))
    if icon=='':
        cards=tk.Canvas(head,width=u(21),height=u(22),bg=CARD,highlightthickness=0)
        cards.pack(side='left')
        for x,y in ((2,6),(5,4),(8,2)):
            cards.create_rectangle(u(x),u(y),u(x+11),u(y+14),fill=CARD,outline=tint,width=u(1))
        cards.create_polygon(u(13),u(5),u(16),u(9),u(13),u(13),u(10),u(9),fill=tint)
    else:
        tk.Label(head, text=icon, font=('Segoe MDL2 Assets',-u(18)), bg=CARD,fg=tint).pack(side='left')
    tk.Label(head, text=title, font=(FONT,-u(16),'bold'), bg=CARD,fg=TEXT).pack(side='left',padx=(7,10))
    return frame, head


def rule(parent, pad=0):
    tk.Frame(parent,bg=EDGE,height=1).pack(fill='x',pady=pad)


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
            self.original = Image.new('RGB', (2, 2), BG)
            return
        path = self.custom if self.use_custom and self.custom.is_file() else self.default
        try:
            with Image.open(path) as source:
                self.original = ImageOps.exif_transpose(source).convert('RGB')
        except (OSError, ValueError):
            self.original = None

    def draw(self, event=None):
        # A single cropped banner, cached across moves and status updates.
        canvas = self.canvas
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 50 or h < 20:
            return
        canvas.delete('all')
        if not hasattr(self, '_art'):
            try:
                with Image.open(self.directory / 'assets' / 'blue_eyes.png') as art:
                    self._art = art.convert('RGB')
            except (OSError, ValueError):
                self._art = Image.new('RGB', (2, 2), BG)
        custom = self.background_mode == 'image' and self.original is not None
        source = self.original if custom else self._art
        # Leave a dark full-height title area on ultrawide windows.
        aw = min(w, round(h*8.6))
        picture = ImageOps.fit(source, (aw,h), method=Image.Resampling.BILINEAR,
                               centering=(.5,.53) if custom else (.5,.54))
        if custom:
            picture = Image.blend(picture, Image.new('RGB',(aw,h),BG), self.opacity)
        self.banner = ImageTk.PhotoImage(picture, master=canvas)
        canvas.create_image(w-aw, 0, image=self.banner, anchor='nw')
        u=lambda n:px(canvas,n)
        x = u(32)
        for offset in (0, 6, 12):
            canvas.create_polygon(x+offset, h*.21+5, x+offset+4, h*.21-5,
                                  x+offset+7, h*.21-5, x+offset+3, h*.21+5,fill=CYAN)
        canvas.create_text(x+u(28), h*.21, anchor='w',text='D U E L   L I N K S',
                           fill=CYAN, font=('Bahnschrift',-u(13),'bold'))
        canvas.create_text(x-2, h*.49, anchor='w',text='决斗链接助手',
                           fill='#f5faff',font=(FONT,-min(u(36),h//4),'bold'))
        # Eight Level stars for the banner monster.
        from math import sin, cos, pi
        for i in range(8):
            cx, cy = x+u(8+i*21), round(h*.78)
            canvas.create_oval(cx-u(8),cy-u(8),cx+u(8),cy+u(8),fill='#c04919',outline='#ffac42')
            points = []
            for j in range(10):
                r = u(7) if j%2==0 else u(3.3)
                points.extend([cx+r*sin(j*pi/5),cy-r*cos(j*pi/5)])
            canvas.create_polygon(points,fill='#ffec80')
        canvas.create_line(0,h-1,w,h-1,fill='#387594')
        canvas.create_polygon(0,h-4,u(228),h-4,u(224),h,0,h,fill=CYAN)
        for i in range(3):
            x=u(233)+8*i
            canvas.create_polygon(x,h-4,x+5,h-4,x+1,h,x-4,h,fill=CYAN)

    def save(self):
        temporary = self.settings.with_suffix('.tmp')
        temporary.write_text(json.dumps({'custom_background': self.use_custom, 'opacity':self.opacity, 'background_mode':self.background_mode}), encoding='utf-8')
        temporary.replace(self.settings)
        self.load()
        if self.background is not None:self.schedule_render()
        else:self.draw()

    def install_background(self, viewport):
        self.background = viewport
        self._last_view = None
        self._render_job = None
        self.canvas.bind('<Configure>', self.schedule_render)
        self.root.after_idle(self.draw_background)

    def set_opacity(self, value):
        self.opacity = max(.55, min(1.0,value))
        self.root.attributes('-alpha', 1.0)
        if self.background_mode == 'image':
            self.schedule_render()

    def on_root_configure(self, event):
        if event.widget is not self.root:
            return
        size = self.root.winfo_width(), self.root.winfo_height()
        if size != self._last_view:
            self.schedule_render()

    def schedule_render(self, event=None):
        if self.background is None:
            return
        if self._render_job is not None:
            self.root.after_cancel(self._render_job)
        self._render_job = self.root.after(70,self.draw_background)

    def draw_background(self):
        self._render_job = None
        self._last_view = self.root.winfo_width(), self.root.winfo_height()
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
        for key, color in ((34, 0x493224), (35, 0x20140B), (36, 0xFFF5EC)):
            write(key, color)
    def mapped(event):
        if isinstance(event.widget, (tk.Tk, tk.Toplevel)):
            apply(event.widget)
    root.bind_all('<Map>', mapped, add='+')
    root.after_idle(lambda: apply(root))


def apply_theme(style):
    style.theme_use('clam')
    root = style.master
    u=lambda n:px(root,n)
    root.option_add('*Toplevel.background', BG)
    root.option_add('*TCombobox*Listbox.background', CARD)
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', '#21517b')
    root.option_add('*TCombobox*Listbox.font', (FONT,-u(14)))
    style.configure('.',background=BG,foreground=TEXT,font=(FONT,-u(14)),borderwidth=0,
                    troughcolor=FIELD, lightcolor=EDGE,darkcolor=EDGE,bordercolor=EDGE,
                    selectbackground='#21517b',selectforeground=TEXT,focuscolor=CYAN)
    style.configure('Card.TFrame',background=CARD)
    style.configure('TLabel',font=(FONT,-u(14)))
    for name,bg,fg,pad,size in [('Card',CARD,TEXT,0,14),('Note',CARD,MUTED,0,13),
                               ('Muted',BG,MUTED,0,13),('Status',BG,CYAN,0,14),
                               ('Number',CARD,GOLD,0,14)]:
        style.configure(name+'.TLabel',background=bg,foreground=fg,font=(FONT,-u(size)),padding=pad)
    style.configure('Section.TLabel',font=(FONT,-u(17),'bold'),foreground=CYAN)
    for name,bg,fg,active,pad,size in [
            ('TButton','#213450',TEXT,'#304c70',(12,7),14),
            ('Accent.TButton',CYAN,BG,'#95f5ff',(15,8),14),
            ('Run.TButton',CYAN,BG,'#98f7ff',(24,12),16),
            ('Small.TButton','#203651','#c9e5ff','#2f5077',(10,5),13),
            ('Add.TButton','#193e55',CYAN,'#275670',(12,5),13),
            ('Link.TButton',CARD,'#b2cae8','#233957',(8,5),13),
            ('Remove.TButton',CARD,'#ffa9b6','#392a41',(8,5),13),
            ('Control.TButton','#1e304b',TEXT,'#2b466a',(18,12),15)]:
        weight='bold' if name in ('Run.TButton','Accent.TButton','Add.TButton') else 'normal'
        style.configure(name,background=bg,foreground=fg,font=(FONT,-u(size),weight),
                        relief='flat',padding=tuple(map(u,pad)),width=0,borderwidth=0,anchor='center')
        style.map(name,background=[('disabled', '#172338'),('pressed','#4586ad'),('active',active)],
                  foreground=[('disabled','#7c90ad')])
    for style_name in ('TSpinbox','TEntry','TCombobox'):
        style.configure(style_name,fieldbackground=FIELD,background=FIELD,insertcolor=TEXT,
                        padding=(u(8),u(6)),arrowcolor=MUTED,bordercolor='#304663',arrowsize=u(13))
        style.map(style_name,fieldbackground=[('disabled','#152239'),('readonly',FIELD)],
                  foreground=[('disabled','#8596ae'),('readonly',TEXT)],
                  background=[('active','#203757'),('readonly',FIELD)],
                  selectbackground=[('readonly',FIELD)],selectforeground=[('readonly',TEXT)],
                  bordercolor=[('focus',CYAN),('active','#4f7aa3')])
    style.configure('Vertical.TScrollbar',arrowsize=11,width=9,background='#32496c',
                    troughcolor=FIELD,arrowcolor=MUTED,bordercolor=FIELD)
    style.map('Vertical.TScrollbar',background=[('active','#456087')])
    style.configure('Horizontal.TScale',background='#3c769c',troughcolor=FIELD)
    style.configure('Horizontal.TProgressbar',background=CYAN,troughcolor=FIELD,
                    bordercolor=FIELD,lightcolor=CYAN,darkcolor=CYAN,thickness=u(7))
    style.configure('TCheckbutton',indicatorbackground=FIELD,indicatorforeground=BG)
    for name,bg in [('TCheckbutton',BG),('Card.TCheckbutton',CARD)]:
        style.configure(name,background=bg,padding=0)
        style.map(name,background=[('active',bg)],foreground=[('active',CYAN)],
                  indicatorbackground=[('selected',CYAN),('!selected',FIELD)])
    # Keep the native keyboard and accessibility behavior of ttk.Checkbutton.
    def track(selected):
        img = tk.PhotoImage(master=root,width=u(42),height=u(20))
        color=CYAN if selected else '#3b4e69'
        for y in range(u(18)):
            dx=round(((u(18)/2)**2-(y+.5-u(18)/2)**2)**.5)
            img.put(color,to=(max(0,u(9)-dx),y+1,u(25)+dx,y+2))
        for y in range(u(12)):
            dx=round(((u(12)/2)**2-(y+.5-u(12)/2)**2)**.5)
            cx=u(25 if selected else 9)
            img.put(BG if selected else '#c7d5ea',to=(cx-dx,y+u(4),cx+dx,y+u(4)+1))
        return img
    root._toggle_images=(track(False),track(True))
    if 'Duel.indicator' not in style.element_names():
        style.element_create('Duel.indicator','image',root._toggle_images[0],
                             ('selected',root._toggle_images[1]),sticky='w')
    style.layout('Card.TCheckbutton',[('Checkbutton.padding',{'sticky':'nswe','children':[
        ('Duel.indicator',{'side':'left'}),('Checkbutton.focus',{'side':'left','children':[
            ('Checkbutton.label',{'sticky':'nswe'})]})]})])
    style.configure('Treeview',background=CARD,fieldbackground=CARD,rowheight=u(37),
                    borderwidth=0,relief='flat',font=(FONT,-u(14)))
    style.configure('Treeview.Heading',background='#192941',foreground='#a9bfdc',
                    padding=(2,u(7)),relief='flat',font=(FONT,-u(13)))
    style.map('Treeview.Heading',background=[('active','#223752')])
    style.map('Treeview',background=[('selected','#1a405e')],foreground=[('selected','#adf2ff')])
    style.layout('TCheckbutton',style.layout('Card.TCheckbutton'))
    style.layout('TNotebook.Tab',[('Notebook.tab',{'sticky':'nswe','children':[
        ('Notebook.padding',{'sticky':'nswe','children':[('Notebook.label',{'sticky':'nswe'})]})]})])
    style.configure('TNotebook',background=BG,borderwidth=0)
    style.configure('TNotebook.Tab',padding=(u(17),u(9)),background=BG,foreground=MUTED,bordercolor=BG,lightcolor=BG,darkcolor=BG)
    style.map('TNotebook.Tab',padding=[('selected',(u(17),u(9)))],expand=[('selected',(0,0,0,0))],lightcolor=[('selected',CYAN)],background=[('selected','#1b3851'),('active',CARD)],
              foreground=[('selected',CYAN)])
    style.configure('TLabelframe',bordercolor=EDGE,relief='solid',borderwidth=1)
    style.configure('TLabelframe.Label',foreground=CYAN)
    style.configure('TSeparator',background=EDGE)


def configure_dialog(window, parent, width=560, height=480, minimum=(440, 360)):
    """Consistent opaque dialogs, constrained to the available screen."""
    window.configure(background=BG)
    window.transient(parent)
    sw, sh = window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(px(parent,width), sw-60), min(px(parent,height), sh-100)
    minimum=tuple(px(parent,n) for n in minimum)
    x = max(0, min(sw-width, parent.winfo_rootx()+(parent.winfo_width()-width)//2))
    y = max(0, min(sh-height-50, parent.winfo_rooty()+(parent.winfo_height()-height)//2))
    window.geometry(f'{width}x{height}+{x}+{y}')
    window.minsize(min(minimum[0], width), min(minimum[1], height))
