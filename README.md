# 决斗链接助手

Windows 上运行的《游戏王 决斗链接》助手。支持按世界和角色选择蓝门对手、配置蓝门和红门的 10／20／30／40 级挑战、管理 PvE 任务，以及调整游戏窗口尺寸和全屏状态。

## v0.5.32 · 青眼白龙主题

全新青眼白龙主题。双击队列任务即可编辑，战斗辅助和角色训练常驻右侧。运行记录分项显示场次、切换次数和耗时，设置中可导入自定义横幅。

## 从源码启动

使用 Windows 和 64 位 Python 3.12。在仓库目录运行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe check_package.py
.\.venv\Scripts\python.exe gui.py
```

优先读取本机的 `config.live.json`，缺省时使用 `config.json`。可复制为 `config.local.json`，用 `gui.py --config config.local.json` 加载个人设置。使用 `display_check.py --config config.local.json` 可检查游戏窗口和显示适配情况。

页面识别使用本地游戏截图模板。请在开始任务前根据游戏界面校准配置中的识别区域，并在 `assets/` 中补齐配置引用的模板，文件名须与配置一致。窗口检查和配置检查可以单独运行。

源码发布包含角色名称和识别映射。打包版的启动器、虚拟显示驱动、在线更新服务配置和游戏截图模板需另行准备。

## 许可

仓库中的项目源码采用 MIT 许可证。使用者需自行安装游戏和 Python 依赖。
