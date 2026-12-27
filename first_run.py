"""Set up StyleRank step by step. On Windows, double-click start_here.bat instead of running this directly.

It is safe to run again: finished steps are skipped or repeated without harm, and existing data is never erased,
except with --real, which asks first. Everything is also written to setup-log.txt. No passwords are printed.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "setup-log.txt"
WINDOWS = os.name == "nt"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")

RAW_FILES = ("articles.csv", "customers.csv", "transactions_train.csv")

DATABASE_STATE = """
from stylerank.database import connect, has_tables
with connect() as conn:
    print("missing" if not has_tables(conn) else
          "filled" if conn.execute("SELECT EXISTS (SELECT 1 FROM orders)").fetchone()[0] else "empty")
"""


def say(text: str = "") -> None:
    print(text, flush=True)
    with LOG.open("a", encoding="utf-8") as log:
        log.write(text + "\n")


def stop(problem: str, help_text: str) -> None:
    say(f"\nSTOPPED: {problem}\n{help_text}\nThe full log is in {LOG.name}.")
    sys.exit(1)


def run(title: str, *command, help_text: str = "", folder: Path = ROOT) -> str:
    say(f"\n=== {title}")
    began = time.monotonic()
    lines = []
    try:
        process = subprocess.Popen([str(part) for part in command], cwd=folder, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                   env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "NO_COLOR": "1"})
    except OSError as error:
        stop(title, f"The program could not start: {error}")
    for line in process.stdout:
        lines.append(line.rstrip())
        say("    " + line.rstrip())
    if process.wait() != 0:
        stop(title, help_text or "Send setup-log.txt, or the last lines above, to Claude.")
    say(f"    done in {time.monotonic() - began:.0f} seconds")
    return "\n".join(lines)


def program(name: str, advice: str) -> str:
    found = shutil.which(name)
    if not found:
        stop(f"{name} was not found", advice)
    return found


def check_programs() -> tuple[str, str]:
    say(f"StyleRank setup, {time.strftime('%Y-%m-%d %H:%M')}, {platform.platform()}, Python {platform.python_version()}")
    if sys.version_info < (3, 11):
        stop("Python is too old", "Install Python 3.11 or newer from python.org, then try again.")
    node = program("node", "Install Node.js 22.22 or newer from nodejs.org, then try again.")
    npm = program("npm", "Reinstall Node.js from nodejs.org. It includes npm.")
    docker = program("docker", "Install Docker Desktop, then try again.")
    version = run("Node.js version", node, "--version").strip()
    numbers = tuple(int(part) for part in version.lstrip("v").split(".")[:2])
    if numbers < (22, 22):
        stop(f"Node.js {version} is too old", "Install Node.js 22.22 or newer from nodejs.org, then try again.")
    run("Docker is running", docker, "info", "--format", "Docker {{.ServerVersion}}",
        help_text="Open Docker Desktop, wait until it says it is running, then try again.")
    return docker, npm


def stylerank(title: str, *words, **more) -> str:
    return run(title, PYTHON, "-m", "stylerank", *words, **more)


def unzip_raw_files() -> None:
    """Kaggle may send each file as a .zip. Unpack those, one file at a time, and keep the originals."""
    raw = ROOT / "data" / "raw"
    for name in RAW_FILES:
        target = raw / name
        # A browser may shorten or number the name, such as "articles.csv (1).zip".
        packed = [path for path in sorted(raw.glob("*.zip")) if path.name.startswith(Path(name).stem)]
        if target.exists() or not packed:
            continue
        say(f"Unzipping {packed[-1].name} ...")
        try:
            with zipfile.ZipFile(packed[-1]) as archive:
                size = archive.getinfo(name).file_size
                if shutil.disk_usage(raw).free < size + 3 * 1024**3:
                    stop("Not enough free disk space", f"{name} needs {size / 1024**3:.1f} GB, plus about 3 GB to work in.")
                unfinished = raw / f"{name}.unfinished"
                with archive.open(name) as source, unfinished.open("wb") as copy:
                    shutil.copyfileobj(source, copy, 1024 * 1024)
                unfinished.replace(target)
        except (KeyError, zipfile.BadZipFile) as error:
            stop(f"{packed[-1].name} is not complete or not the right file", f"Download it again. ({error})")


def make_vectors() -> None:
    """The trained fashion model if better_matching.bat has run before, otherwise the simple version."""
    if list((ROOT / "data" / "vectors" / "marqo-fashionSigLIP").glob("*.npz")):
        stylerank("Find articles by meaning (trained model)", "embed")
    else:
        stylerank("Find similar articles (simple version)", "embed", "--quick")


def start_database(docker: str) -> None:
    stylerank("Create settings with random passwords", "init")
    run("Start PostgreSQL (the first time downloads it)", docker, "compose", "--progress", "quiet", "up", "-d", "--wait",
        help_text="If a port is already in use, change DB_PORT in the .env file, then try again.")


def ignore_clicks() -> None:
    """On Windows, a click inside the black window freezes the program until a key is pressed. Switch that off."""
    if not WINDOWS:
        return
    try:
        import ctypes
        windows = ctypes.windll.kernel32
        windows.GetStdHandle.restype = ctypes.c_void_p
        window, mode = ctypes.c_void_p(windows.GetStdHandle(-10)), ctypes.c_uint32()
        if windows.GetConsoleMode(window, ctypes.byref(mode)):
            windows.SetConsoleMode(window, (mode.value & ~0x0040) | 0x0080)  # quick edit off, extended flags on
    except (OSError, AttributeError):
        pass  # only a convenience


def main() -> None:
    ignore_clicks()
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="switch from the made-up data to the real H&M data")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--experiments", action="store_true", help="only run the database experiments on the loaded shop")
    options = parser.parse_args()
    if options.experiments:
        global LOG
        LOG = ROOT / "database-tests-log.txt"
    LOG.write_text("", encoding="utf-8")
    sys.stdout.reconfigure(errors="replace")  # a character the window cannot show must not stop the setup

    if options.experiments:
        say(f"StyleRank database tests, {time.strftime('%Y-%m-%d %H:%M')}")
        start_database(program("docker", "Install Docker Desktop, then try again."))
        stylerank("Time the design choices, and let 200 shoppers buy at once", "experiments")
        say("\nALL DONE. The results are in docs/DATABASE_EXPERIMENTS.md.")
        return

    if options.real:
        unzip_raw_files()
        missing = [name for name in RAW_FILES if not (ROOT / "data" / "raw" / name).exists()]
        if missing:
            stop("The H&M files are not there yet", f"Put these in data/raw: {', '.join(missing)}")
        say("This ERASES everything in the StyleRank database, including accounts and orders, and loads the H&M data.")
        if input("Type YES to go on: ").strip() != "YES":
            stop("Nothing was changed", "You did not type YES.")

    docker, npm = check_programs()
    if not PYTHON.exists():
        run("Create a private Python folder (.venv)", sys.executable, "-m", "venv", ROOT / ".venv")
    run("Install Python packages", PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "requirements.txt")
    start_database(docker)

    if options.real:
        stylerank("Sample and clean the H&M data", "prepare")
        stylerank("Create fresh tables", "setup", "--reset")
        stylerank("Load the H&M data", "load")
        make_vectors()
        stylerank("Train the ranking model (this takes a few minutes)", "train")
        stylerank("Score the recommenders on the tuning week", "evaluate")
        stylerank("Check the assistant with 100 scripted chats", "chats")
    else:
        state = run("Look at the database", PYTHON, "-c", DATABASE_STATE).split()[-1]
        if state == "filled":
            say("    It already has data, so loading is skipped.")
        else:
            stylerank("Write made-up data", "demo")
            stylerank("Prepare it", "prepare", "--demo")
            if state == "missing":
                stylerank("Create the tables", "setup")
            stylerank("Load it", "load")
            make_vectors()
            stylerank("Train the ranking model", "train")
            stylerank("Score the recommenders", "evaluate")
            stylerank("Check the assistant with 100 scripted chats", "chats")
    stylerank("What is in the database", "check")

    run("Install website packages", npm, "ci", "--no-fund", "--no-audit", folder=ROOT / "frontend")
    run("Build the website", npm, "run", "build", folder=ROOT / "frontend")
    if not options.skip_tests:
        run("Run the automated tests", PYTHON, "-m", "pytest", "-q")
    say("\nALL DONE. Double-click run_shop.bat to open the shop.")


if __name__ == "__main__":
    main()
