"""Compatibility entry point for the local Electron workstation."""
from pathlib import Path
import subprocess, os, sys

def launch():
    root=Path(__file__).resolve().parent
    exe=root/'dist'/'LungStation-Offline-1.8.0-x64'/'LungStation.exe'
    station=root/'LungStation'
    args=[str(exe)] if exe.is_file() else [str(station/'node_modules'/'electron'/'dist'/'electron.exe'),'.']
    env=dict(os.environ)
    env.pop('ELECTRON_RUN_AS_NODE',None)
    return subprocess.Popen([*args,*sys.argv[1:]],cwd=station,env=env)

if __name__=='__main__':launch()
