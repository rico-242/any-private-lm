# Any Private LM

The desktop launcher opens a GGUF from your computer and runs the inference server. Phone and computer workers receive the weights for their assigned layers over the trusted LAN. You only need the model file on the computer.

## Run the desktop master

1. Put the phone and desktop on the same trusted LAN. In Android PrivateLM choose **Settings → Phone cluster → Worker**. Leave the worker running.
2. Launch **Any Private LM** on the desktop. Enter the local path to your GGUF. Enter worker numbers or LAN IPv4 addresses separated by commas, such as 192.168.1.20:50052,192.168.1.21:50052.
3. After the terminal reports that the model loaded, open **http://127.0.0.1:8080** on the computer to chat. Keep the terminal open during inference. Ctrl+C stops the master.

The default reads the GGUF layer count and shares layers according to current free memory on the master and each worker. It reserves 30% of master RAM and 25% of worker RAM, with a 10% model-size overhead estimate. To change the total offloaded layers on Linux run `any-private-lm master --model "/path/model.gguf" --worker 192.168.1.20:50052 --layers 4`. The Windows executable takes the same arguments. More layers require more worker RAM and can increase network latency. The local API listens on loopback. A dropped worker connection may require restarting the load.

From a source installation use `privatelm_worker master --llama-server /path/to/b11157/llama-server`. Use an RPC-enabled b11157 build. The Windows and Linux desktop packages bundle it. The sections below describe the optional reverse configuration, where an Android master uses a desktop worker.

## Install

Run these commands from the extracted desktop directory. Use Python 3.10 or newer. The environment and build outputs stay local to this directory.

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install .
.\.venv\Scripts\python build_rpc.py cpu
```

**Linux or macOS**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python build_rpc.py cpu     # Linux CPU
# On macOS use: python build_rpc.py metal
```

The build needs Git, CMake and a C++17 compiler. On Windows use an x64 Visual Studio C++ developer shell with the Windows SDK. On Linux use GCC or Clang, and on macOS use Xcode with a working Metal toolchain. For a Windows or Linux GPU, replace cpu with cuda (CUDA Toolkit, nvcc, compatible driver) or vulkan (Vulkan development headers, loader, glslc and compatible driver). The script checks the pinned upstream commit, tag and RPC header before configuring CMake. The last output line is the executable path. Keep its adjacent backend libraries together.

You can skip compilation if you already have a matching executable, including an extracted [official b11157 release](https://github.com/ggml-org/llama.cpp/releases/tag/b11157). Pass its path with --rpc-server. The upstream executable is named ggml-rpc-server (.exe on Windows). Startup checks the child's 7.0.0 banner before advertising. Use the pinned release for wire compatibility.

## Select and serve

On Windows use .\.venv\Scripts\privatelm_worker.exe or activate the environment first. The examples below assume an active environment. Substitute the path printed by the build and the exact keys from list.

```sh
privatelm_worker list --rpc-server "/path/to/ggml-rpc-server"
privatelm_worker run --rpc-server "/path/to/ggml-rpc-server" --device CPU
privatelm_worker scan
```

Omit --device for interactive selection. To serve two devices, repeat the option. For example, if list shows CUDA0 and CPU and you have measured the GPU's sustainable speed:

```sh
privatelm_worker run --rpc-server "/path/to/ggml-rpc-server" --device CUDA0 --device CPU --bw CUDA0=320.0 --ram CUDA0=8192
```

Ports follow selection order, starting at 50052. Use --port to change the first port. Each device has an ID in the user's PrivateLM-worker configuration database and a separate RPC tensor cache in the user's cache directory. The ID follows the backend key and description across IP and port changes. Keep selection order stable for saved Android endpoints. Remove and re-pair saved workers after changing the device assigned to an existing endpoint or updating its metrics.

The startup log labels the speed source. CPU uses available system MiB and a timed 64 MiB RAM copy. GPU memory comes from the backend's own device listing. The worker tries a CUDA driver clock/bus-width peak estimate for matching discrete cards, and uses host copy speed as an estimate for Metal. Other unknown GPU speeds get the Android default of 4.0 GB/s. Override optimistic peak estimates or conservative fallbacks with --bw DEVICE=GB/s. Set --ram DEVICE=MiB when a backend cannot report free memory. For multiple devices sharing one physical memory pool, divide the usable budget among them with --ram to avoid counting the pool twice.

The default IPv4 follows the local routing table and supports Ethernet and Wi-Fi. If a VPN or virtual adapter wins, pass --bind with the IP on the phone's LAN, also on scan if needed. An exited child loses its advertisement and gets restarted. A connected master may need to reload the model. Ctrl+C withdraws services and stops children. Optional --keep-awake requests a temporary sleep inhibitor for the duration of the run (Windows execution state, macOS caffeinate, Linux systemd-inhibit).

## Firewall

**ggml RPC has no authentication. Use only a trusted LAN.** Each run prints firewall commands scoped to the detected subnet and selected ports. Review them and run them yourself only if needed. TCP goes to the server ports. DNS-SD uses UDP 5353 and multicast 224.0.0.251. The phone and PC need a route to each other, with client isolation disabled.

* Windows commands use New-NetFirewallRule with the Private profile. Use an elevated PowerShell on the intended private network.
* Linux commands use ufw. On other firewall managers apply the same inbound source CIDR, destination and ports in the active LAN zone.
* macOS prints a command to load two pass rules into the PF filter anchor privatelm. If you manage PF, its active main ruleset must reference `anchor "privatelm"` in the filter section, before any applicable quick block. Review your existing rules before enabling or reloading PF. Loading a detached anchor alone has no effect. If the macOS application firewall prompts, allow incoming connections for the worker environment and RPC executable.

## Test with an Android phone

1. Connect the phone to the same trusted LAN. The PC can be wired. Start one worker and leave the terminal open. Note its advertised model name, free MiB, speed and IP:port. A second terminal running privatelm_worker scan should list the endpoint and all five TXT fields.
2. Open **Settings → Phone cluster → Master** in PrivateLM. Tap **Find nearby**, then **Add** on the PC row. Alternatively tap **Scan a worker's QR code** and point the camera at the entire terminal code, or use **Enter IP**, type the printed IP:port, and tap **Add**. Widen the terminal or reduce its font size if the code wraps. To test a different pairing route, remove the saved endpoint first.
3. Check the saved endpoint. Discovery and QR should also display the supplied name, memory and bandwidth. Manual entry saves the endpoint alone and the planner uses its fallback estimates.
4. Load a small, supported multi-layer quantized GGUF that fits on the phone. Unload and reload if it is already open. When asked whether to keep it on the phone, tap **Share with 1 worker**. Use a model with enough layers to give each side a nonzero share.
5. Send a short prompt and verify it generates an answer. Open **Phone cluster → Loaded model**. Confirm both the phone and the desktop endpoint have allocated memory in the split card. A saved-worker row or a successful TCP probe only verifies pairing. If one side rounds to zero layers, use a model with more layers or check the two reported speeds and memory budgets.
6. Stop with Ctrl+C. Run scan again and confirm the desktop instance disappears. Restart and verify its id stays the same.

Run unit tests from desktop with `python -m unittest discover -s tests -v`. The discovery module exposes service, connection and scan. The planner module exposes plan, returning master-first assigned MiB in caller order.

## Connect multiple computers and phones

On each Windows computer, open Any Private LM and choose **2. Worker**. It prints the LAN IP and port to enter on the master. On Linux, the applications-menu launcher offers the same choice. Computers use the packaged b11157 RPC CPU server. The default port is 50052.

On the master computer, choose **1. Master**, select the GGUF, then enter the workers as a comma-separated list. Worker computers only need the app. The master reads the GGUF and transfers the assigned tensors.

For example on Windows:

```powershell
.\AnyPrivateLM.exe master --worker 192.168.1.20:50052 --worker 192.168.1.21:50052 --layers 8
```

You can also pass both endpoints in one --worker argument, separated by commas. --layers is the **total** offloaded transformer-layer count across all selected remote devices. The remaining layers run on the master CPU. Remote devices receive split weights proportional to their currently available memory. Use --worker-share 80 to request 80% of transformer layers on workers, subject to estimated memory budgets. Use --layers for a manual total that bypasses the estimated capacity check. Small layer counts or models can leave some workers with no transformer layers after rounding. Inspect the server output to confirm actual allocations.

A phone uses PrivateLM Worker mode. All workers must be reachable over the trusted LAN and use RPC 7.0.0 / llama.cpp b11157. Allow the worker TCP port through its firewall using the subnet-scoped command printed by the worker. The chat interface is on the master at http://127.0.0.1:8080. Stop the master with Ctrl+C before stopping workers.
## Memory-based sharing

Launch the master without --layers for automatic sharing. The terminal reports the model layer count, total remote layers, free memory on each device, and estimated remote model-weight allocation. Changing free memory takes effect on the next load.

To request more work on the workers:

```powershell
.\AnyPrivateLM.exe master --worker 192.168.1.20:50052,192.168.1.21:50052 --worker-share 80
```

On Linux use any-private-lm with the same arguments. --worker-share and --layers are mutually exclusive. Increasing the share redistributes the fixed model weights. Actual memory varies with context buffers, architecture, and whole-layer rounding. The allocation is an estimate and can fail when an individual layer or a shared tensor is too large.

Each endpoint should represent an independent memory pool. Two CPU workers on the same computer, or integrated GPUs sharing host RAM, can report the same physical memory twice. Select one such worker per pool. Containers must also have enough assigned memory for their share.