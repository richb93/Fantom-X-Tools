# Fantom-X-Tools

[Download releases](https://github.com/richb93/Fantom-X-Tools/releases) · [View builds](https://github.com/richb93/Fantom-X-Tools/actions)

**Only the Apple silicon macOS build has been manually tested so far.** Intel macOS, Windows and Linux builds have passed automated self-tests and remain experimental. Automated checks do not exercise real MIDI hardware or the graphical interface. Back up your sounds before writing to your instrument.

Each download includes the Editor, Librarian and Sample Converter. Choose macOS (ARM64 or Intel x64), Windows (x64 or ARM64) or Linux (x64). Extract the archive first. Python is included.

These Python applications run offline. Connect MIDI input and output only for communication with the instrument. Mac builds use an ad hoc signature. In Apple menu → About This Mac, check the chip or processor to choose the correct download.

| Mac processor | Download |
| --- | --- |
| Apple silicon (M1 or newer) | `Fantom-X-Tools-macOS-arm64.zip` |
| Intel | `Fantom-X-Tools-macOS-x64.zip` |

The inspected Mac binaries target macOS 11 Big Sur on Apple silicon and macOS 10.13 High Sierra on Intel. A deployment target does not guarantee compatibility with every OS version.

## Test the interfaces

The Editor opens in Performance mode. Its 790 × 560 surface uses the supplied Roland artwork and panel coordinates. Use Patch to switch from the mixer to patch controls. Use the Window menu for detail panels or the parameter list. Under Setup, select MIDI input and output. Read retrieves the current buffer. With an output selected, editing a mapped control sends its value to the instrument. File > Open, Save and Save As support native Fantom-X 1.01 .fax documents. The original initialized document supplies the starting buffers. For an offline test, open examples/demo.syx using File > Open and edit the patch name.

The Sample Converter uses the original conversion dialog layout. Choose Open image in the drive selector and open examples/demo.img. Select Sample to export WAV audio, or Patch to create IMPORT.SVD and its numbered audio file. Convert processes the selected rows, or all rows when the selection is empty. The Auto and Patch settings both produce a patch in this build. Input comes from a disc image.

In Librarian, open examples/demo.fxl using File > Open. Duplicate the document and save a copy using File > Save As. The Library tools menu includes edit-buffer MIDI transfers, SysEx and merge operations. The Main window reads or writes selected slots or the whole displayed bank. Writing replaces instrument user memory. File > Export SMF produces user-addressed MIDI files. Transfer packet construction has been checked offline for all seven banks. Hardware verification is pending.

## Librarian SVD patch banks

Open a Fantom-X user bank with File → Open. Any filename ending in `.svd` or `.SVD` works. The Librarian displays the 256 user patches. Copy patches from another window and use Replace to keep the slot count fixed. Sorting the display leaves the slot order unchanged. Use Save As to make a copy before changing the original.

To export from an FXL library or Main, choose Library tools → Save patches as SVD…. Choose a new output filename, then select an existing Fantom-X SVD as the template. For a 1,024-patch library, choose bank 1 (1–256), 2 (257–512), 3 (513–768) or 4 (769–1,024). Repeat with different filenames to export all four.

Only the patch bank is edited. Other data, including performance, rhythm and system settings, comes from the template. Keep the FXL to retain memos. For a partial bank, replace individual patches in a copy of an existing SVD. File operations do not send MIDI. Keep a backup before transferring files to the instrument.

## Build from source

Build on the target operating system using Python 3.11 or later with Tk support. The automated builds use Python 3.12 except on Windows ARM64, which uses Python 3.13. Install Git and clone the repository, or download the source archive and open a terminal in the extracted folder.

```sh
git clone https://github.com/richb93/Fantom-X-Tools.git
cd Fantom-X-Tools
```

### macOS

Install Python with Tk from [python.org](https://www.python.org/downloads/macos/). In Terminal run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python test_suite.py
python build.py
```

Open the three application bundles in `dist/`. Use a native Python interpreter for your Mac. Run `python -c "import platform; print(platform.machine())"` to check. Apple silicon should report `arm64` and Intel should report `x86_64`. Run `python package_apps.py` to verify signatures and architecture, run the packaged self-tests and create the corresponding ZIP in `packages/`.

### Windows

Install [64-bit Python](https://www.python.org/downloads/windows/) with the Python launcher and Tcl/Tk. In Command Prompt run

```bat
py -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python test_suite.py
python build.py
```

The three standalone executables are in `dist`. For Windows 11 on ARM, install the ARM64 edition of Python 3.13 and use its interpreter to create a fresh virtual environment. Run the same build commands above. Check the active interpreter with `python -c "import sysconfig; print(sysconfig.get_platform())"`. Expect `win-arm64` for ARM64 or `win-amd64` for x64. If pip needs to compile python-rtmidi, install Visual Studio Build Tools with C++ ARM64 tools and the Windows SDK. Open an ARM64 Native Tools Command Prompt and run `set CC=cl` and `set CXX=cl` before installing the dependencies. Hardware MIDI requires a compatible Windows driver.

### Linux

On Ubuntu 24.04 or a compatible Debian system run

```sh
sudo apt update
sudo apt install python3 python3-venv python3-tk python3-dev libasound2-dev libjack-jackd2-dev build-essential
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python test_suite.py
python build.py
```

Run the executables from `dist/`, for example `./dist/"Fantom-X Editor"`. Local WAV preview requires paplay or aplay.

### Subsequent builds

Reactivate the environment with the activation command above and run `python build.py`. Repeat the dependency installation if requirements change. To run directly from source use `python Editor.py`, `python Librarian.py` or `python "Sample Converter.py"`. Each built application supports `--self-test`.

## Automated builds and releases

Pushes to main, pull requests and manual runs under Actions → Build and release build five native packages. Each job runs offline tests, builds all three apps with PyInstaller and runs each packaged app with `--self-test`. Download the archives from the Actions run.

To publish a release from a tested commit, push a new version tag. For example

```sh
git tag v0.1.0-beta.6
git push origin v0.1.0-beta.6
```

After all five builds succeed, GitHub Actions publishes the archives and SHA256SUMS.txt under Releases. Tags containing a hyphen produce prereleases. Use a tag like `v0.1.0` for a stable release. The included artwork and manuals belong to their respective owners. Review redistribution rights before making the repository public.

## Editor sample testing

Choose Samples → Load WAV to load 16-bit PCM mono or stereo audio. The USER and CARD buttons switch between local lists. Shift-click to select a range. Click or drag a waveform marker to adjust it. Modify operations create local copies unless Overwrite is selected. Use Samples → Export selected WAV for each result you want to keep. The WAV contains an FXED metadata chunk for the Editor. Other software may discard this chunk. Closing the app discards unexported audio. The sample list reports loaded audio size, not device RAM.

In Multisample Edit select a sample, click a key and Shift-click the last key, then assign. Save the .fax to keep zone assignments. Sample audio is separate. The multisample panels do not write to the hardware. Read Sample Names requests the current device sample only. Bulk name lists and hardware waveform transfer are incomplete. Local DSP and the LFO and bias displays are approximations. Fantom-S import is an experimental same-size compatibility check and has not been verified with a real .fas file.

Synchronize replaces the temporary settings on the device, then reads USER sound names. Save unsaved edits first. Initialize can send changes to the temporary area if an output is selected. Offline tests use simulated MIDI and GUI callbacks. They do not verify physical devices or pixel fidelity.
