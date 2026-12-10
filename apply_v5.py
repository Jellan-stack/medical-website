# Gamitin: ilagay sa tabi ng app.py at v5_update.py, tapos:  py apply_v5.py
# Maglalagay ito ng backup (app_backup.py) at isisingit ang v5_update.py bago ang "# === RUN SERVER ==="
import shutil, sys
src = open("app.py", encoding="utf-8").read()
if "# V5 UPDATE" in src:
    sys.exit("Na-apply na ang V5 update.")
marker = "# === RUN SERVER ==="
if src.count(marker) != 1:
    sys.exit("Hindi makita ang '# === RUN SERVER ===' sa app.py")
shutil.copyfile("app.py", "app_backup.py")
patch = open("v5_update.py", encoding="utf-8").read()
open("app.py", "w", encoding="utf-8").write(src.replace(marker, patch + "\n" + marker))
print("Tapos na! Naka-backup ang luma sa app_backup.py")
