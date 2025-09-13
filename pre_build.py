import os
from SCons.Script import Import

Import("env")

print("[INFO] Running frontend build...")
os.system("cd bus-pirate-ui && bun run build")
os.system("python3 bundler.py")
