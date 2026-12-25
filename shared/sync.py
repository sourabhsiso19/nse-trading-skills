"""Copy the shared files into each skill, so every skill folder works on its own."""
import pathlib
import shutil

NO_MARKET_DATA = ("nse-exit", "nse-budget", "nse-risk")

root = pathlib.Path(__file__).resolve().parent.parent


def shared_files(skill):
    return ["nse_rules.py"] + ([] if skill in NO_MARKET_DATA else ["nse_market.py"])


if __name__ == "__main__":
    for folder in sorted((root / ".claude" / "skills").iterdir()):
        for name in shared_files(folder.name):
            shutil.copyfile(root / "shared" / name, folder / name)
        print("updated", folder.name)
