import sys
sys.dont_write_bytecode=True
from desk import home,gui
home.mkdir(parents=True,exist_ok=True)
gui()