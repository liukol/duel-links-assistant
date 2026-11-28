from pathlib import Path
import tkinter
import numpy, cv2, PIL, win32gui, win32ui, rapidocr_onnxruntime
from duel_assist import load_config, validate_config, OCRReader
from task_queue import KINDS, load_plan
import character_roster, window_layout, display_check, gui
root=Path(__file__).resolve().parent
config=load_config(root/'config.json')
validate_config(config)
load_plan(root/'task_plan.json')
assert KINDS['boss']=='活动boss'
assert config['window']['auto_resize']
assert OCRReader().engine is not None
assert all((root/path).is_file() for path in ('gui.py','window_layout.py','character_roster.py','README.md'))
print('环境、配置和默认任务列表检查通过。运行 python gui.py 打开助手。')
