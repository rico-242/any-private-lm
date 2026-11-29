"""Build the verified upstream server in a local build directory."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

TAG = "b11157"
COMMIT = "53ed051ce5e8193652e449f43216ca3859454f49"


def build():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=["metal"] if sys.platform == "darwin" else ["cpu", "cuda", "vulkan"])
    args = parser.parse_args()
    root = Path("build").resolve()
    source = root / TAG
    binary = root / args.backend
    root.mkdir(exist_ok=True)
    if not source.exists():
        subprocess.run(["git", "clone", "--depth", "1", "--branch", TAG,
                        "https://github.com/ggml-org/llama.cpp.git", source], check=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", source, *args], text=True).strip()

    if git("rev-parse", "HEAD") != COMMIT or git("rev-parse", f"refs/tags/{TAG}^{{commit}}") != COMMIT or git("status", "--porcelain"):
        raise SystemExit(f"Expected a clean {TAG} checkout at {COMMIT}.")
    header = (source / "ggml/include/ggml-rpc.h").read_text()
    for part, number in zip(("MAJOR", "MINOR", "PATCH"), (7, 0, 0)):
        if not re.search(rf"^#define\s+RPC_PROTO_{part}_VERSION\s+{number}\s*$", header, re.M):
            raise SystemExit("RPC protocol mismatch. Expected 7.0.0.")
    flags = [f"-DGGML_{b.upper()}={'ON' if args.backend == b else 'OFF'}" for b in ("metal", "cuda", "vulkan")]
    subprocess.run(["cmake", "-S", source, "-B", binary, "-DGGML_RPC=ON",
                    "-DLLAMA_BUILD_SERVER=OFF", "-DLLAMA_BUILD_TESTS=OFF",
                    "-DLLAMA_BUILD_EXAMPLES=OFF", "-DCMAKE_BUILD_TYPE=Release", *flags], check=True)
    subprocess.run(["cmake", "--build", binary, "--config", "Release",
                    "--target", "ggml-rpc-server", "--parallel"], check=True)
    name = "ggml-rpc-server.exe" if sys.platform == "win32" else "ggml-rpc-server"
    print(next(binary.rglob(name)))


if __name__ == "__main__":
    build()
