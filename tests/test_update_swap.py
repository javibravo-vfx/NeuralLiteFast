"""Runs the real update swap script with cmd.exe (Windows only; CI runs it).

A dummy 'old app' process holds the PID the script waits for; afterwards the
new files must be in place, engine/ and settings.json untouched, and the log
must say RESULT ok."""
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nlf import updater  # noqa: E402

if sys.platform != "win32":
    print("Update swap: skipped (Windows only)")
    sys.exit(0)

exe_src = Path(r"C:\Windows\System32\whoami.exe")
with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp) / "Neural Lite Fast app"          # spaces on purpose
    (app / "_internal").mkdir(parents=True)
    shutil.copy(exe_src, app / updater.EXE)
    (app / "_internal" / "old.txt").write_text("old")
    (app / "engine" / "dlss5").mkdir(parents=True)
    (app / "engine" / "dlss5" / "nvngx_dlssnr.dll").write_text("mine")
    (app / "settings.json").write_text('{"keep": true}')

    new = app / "_update" / updater.APP_FOLDER
    (new / "_internal").mkdir(parents=True)
    shutil.copy(exe_src, new / updater.EXE)
    (new / "_internal" / "new.txt").write_text("new")
    (new / "engine").mkdir()
    (new / "engine" / "README.txt").write_text("from zip")
    (new / "settings.json").write_text("{}")

    # The "old app" keeps a file open inside _internal for 3 s, like the real app does.
    hold = app / "_internal" / "old.txt"
    old = subprocess.Popen([sys.executable, "-c",
                            f"import time; f = open(r'{hold}'); time.sleep(3)"])
    script = Path(tmp) / "swap.cmd"
    script.write_text(updater._SCRIPT.format(app=str(app), new=str(new), pid=old.pid,
                                             exe=updater.EXE, ver="9.9.9"), encoding="mbcs")
    t0 = time.time()
    # Same launch as the app: detached, no console, no window.
    subprocess.Popen(["cmd.exe", "/c", str(script)], creationflags=0x00000008 | 0x00000200 | 0x08000000,
                     close_fds=True, cwd=tmp, env=updater.clean_env())
    log_path = app / "update.log"
    while time.time() - t0 < 120:
        time.sleep(0.5)
        if log_path.is_file() and "Started" in log_path.read_text(encoding="mbcs", errors="replace"):
            break
    else:
        raise AssertionError("swap script never finished:\n" + (log_path.read_text(errors="replace") if log_path.is_file() else "no log"))
    assert time.time() - t0 > 2.5, "script didn't wait for the old process"
    old.wait()
    time.sleep(1)

    log = (app / "update.log").read_text(encoding="mbcs", errors="replace")
    print(log)
    assert "RESULT ok" in log, log
    assert (app / "_internal" / "new.txt").is_file()
    assert not (app / "_internal" / "old.txt").exists()
    assert not (app / "_internal.old").exists() and not (app / f"{updater.EXE}.old").exists()
    assert (app / "engine" / "dlss5" / "nvngx_dlssnr.dll").read_text() == "mine"
    assert not (app / "engine" / "README.txt").exists()
    assert (app / "settings.json").read_text() == '{"keep": true}'
    assert not (app / "_update").exists()
    time.sleep(1)  # let the relaunched dummy exe finish

print("Update swap: waits for the app, swaps files, keeps engine/ and settings, logs RESULT ok")
