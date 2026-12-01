"""Windows notification area icon, dispatched on the Tk message thread."""
import os
import win32api
import win32con
import win32gui


class TrayIcon:
    callback = win32con.WM_APP + 18

    def __init__(self, root, icon_path, restore, exit_app):
        self.root, self.restore, self.exit_app = root, restore, exit_app
        self.visible = False
        self.pending = None
        self.poll_job = None
        self.icon = None
        self.restart_message = win32gui.RegisterWindowMessage('TaskbarCreated')
        cls = win32gui.WNDCLASS()
        self.instance = cls.hInstance = win32api.GetModuleHandle(None)
        self.name = cls.lpszClassName = f'DLAssistantTray{os.getpid()}_{id(self)}'
        cls.lpfnWndProc = self._dispatch
        atom = win32gui.RegisterClass(cls)
        self.hwnd = win32gui.CreateWindow(atom, self.name, 0, 0, 0, 0, 0,
                                         0, 0, self.instance, None)
        try:
            self.icon = win32gui.LoadImage(0, str(icon_path), win32con.IMAGE_ICON,
                                           0, 0, win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
        except win32gui.error:
            self.icon = None

    def _add(self):
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        icon = self.icon or win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD,(self.hwnd,1,flags,self.callback,icon,'决斗链接助手 · 点击恢复'))
        self.visible = True

    def show(self):
        if not self.visible:
            self._add()
        if self.poll_job is None:
            self.poll_job = self.root.after(100,self._poll)

    def _poll(self):
        self.poll_job = None
        action, self.pending = self.pending, None
        if action:
            action()
        elif self.visible:
            self.poll_job = self.root.after(100,self._poll)

    def hide(self):
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        self.pending = None
        if self.visible:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE,(self.hwnd,1))
            self.visible = False

    def _dispatch(self, hwnd, msg, wp, lp):
        if msg == self.restart_message and self.visible:
            try:
                self._add()
            except win32gui.error:
                self.visible = False
                self.pending = self.restore
            return 0
        if msg == self.callback:
            if lp == win32con.WM_LBUTTONUP:
                self.pending = self.restore
            elif lp == win32con.WM_RBUTTONUP:
                menu = win32gui.CreatePopupMenu()
                try:
                    win32gui.AppendMenu(menu,0,1,'打开助手')
                    win32gui.AppendMenu(menu,0,2,'退出助手')
                    win32gui.SetForegroundWindow(hwnd)
                    x,y = win32gui.GetCursorPos()
                    choice = win32gui.TrackPopupMenu(menu,win32con.TPM_RETURNCMD | win32con.TPM_RIGHTBUTTON,x,y,0,hwnd,None)
                    if choice in (1,2):
                        self.pending = self.restore if choice == 1 else self.exit_app
                finally:
                    win32gui.DestroyMenu(menu)
            return 0
        return win32gui.DefWindowProc(hwnd,msg,wp,lp)

    def close(self):
        self.hide()
        win32gui.DestroyWindow(self.hwnd)
        win32gui.UnregisterClass(self.name,self.instance)
        if self.icon:
            win32gui.DestroyIcon(self.icon)
