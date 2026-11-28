@echo off
cd /d "%~dp0"
python -c "import pydivert, psutil, PIL" 2>NUL || python -m pip install -r requirements.txt
start "" pythonw mimaslimitter.py
