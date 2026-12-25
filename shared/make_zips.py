"""Build downloads/<skill>.zip for people who upload skills to the Claude app."""
import pathlib
import zipfile

root = pathlib.Path(__file__).resolve().parent.parent
out = root / "downloads"
out.mkdir(exist_ok=True)
for skill in sorted((root / ".claude" / "skills").iterdir()):
    with zipfile.ZipFile(out / (skill.name + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(skill.iterdir()):
            if f.is_file():
                info = zipfile.ZipInfo("%s/%s" % (skill.name, f.name), (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, f.read_bytes())
    print("built", skill.name + ".zip")
