"""
Workspace Root Entry Point – Bulk Application Processing & Communication Accelerator.

This file is a convenience shim. The real Streamlit entry point is:
    Recruitment_Accelerator/app.py

Run the application with:
    streamlit run Recruitment_Accelerator/app.py

Or, from inside the Recruitment_Accelerator directory:
    streamlit run app.py

This shim uses runpy so it never imports 'app' as a Python module,
which avoids a circular-import when test runners add both directories
to sys.path simultaneously.
"""

import sys
import runpy
from pathlib import Path

ACCELERATOR_DIR = Path(__file__).resolve().parent / "Recruitment_Accelerator"
if str(ACCELERATOR_DIR) not in sys.path:
    sys.path.insert(0, str(ACCELERATOR_DIR))

if __name__ == "__main__":
    runpy.run_path(str(ACCELERATOR_DIR / "app.py"), run_name="__main__")
