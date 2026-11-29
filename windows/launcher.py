import sys
from pathlib import Path
from privatelm_worker.__main__ import main

if __name__ == "__main__":
    desktop = len(sys.argv) == 1
    if desktop:
        sys.argv.append("master")
    if sys.argv[1] == "master" and not any(a.split("=")[0] == "--llama-server" for a in sys.argv):
        sys.argv.extend(["--llama-server", str(Path(sys._MEIPASS) / "rpc" / "llama-server.exe")])
    if sys.argv[1] in ("list", "run") and not any(a == "--rpc-server" or a.startswith("--rpc-server=") for a in sys.argv):
        sys.argv.extend(["--rpc-server", str(Path(sys._MEIPASS) / "rpc" / "ggml-rpc-server.exe")])
    try:
        sys.exit(main())
    except SystemExit as exc:
        if desktop and exc.code:
            input("Press Enter to close.")
        raise
