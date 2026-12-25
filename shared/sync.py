"""Copy shared/nse_rules.py into each skill, so every skill folder works on its own."""
import pathlib
import shutil

root = pathlib.Path(__file__).resolve().parent.parent
for skill in sorted((root / ".claude" / "skills").iterdir()):
    shutil.copyfile(root / "shared" / "nse_rules.py", skill / "nse_rules.py")
    print("updated", skill.name)
