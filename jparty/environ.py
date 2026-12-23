import os
import sys

if getattr(sys, "frozen", False):
    root = getattr(sys, "_MEIPASS", ".")  # os.path.dirname(sys.executable)
else:
    # in development, resources (buzzer templates/static) live inside the package
    root = os.path.dirname(os.path.abspath(__file__))
