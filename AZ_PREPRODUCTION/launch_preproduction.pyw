import sys
import tkinter as tk
from pathlib import Path

app_dir = Path(__file__).resolve().parent
repo = app_dir.parent
sys.path.insert(0, str(app_dir))

from az_preproduction import open_window

root = tk.Tk()
root.withdraw()
window = open_window(root, str(repo), "STORY06")
window.protocol("WM_DELETE_WINDOW", root.destroy)
root.mainloop()