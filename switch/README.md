# reG2 Nintendo Switch single-player build

This build configuration downloads the **original upstream reG2 source** in GitHub Actions, applies a small private overlay, and attempts to produce `reG2.nro` using devkitPro in a cloud container. It does not install a Switch toolchain on your Windows PC.

## What the overlay changes

- Disables the modern ENet multiplayer engine, client/server sessions, lobby UI, and network tests. Legacy `-N` / `--server` / `--connect` launch options are rejected.
- Adds **Infinite Health** and **Infinite Ammo** toggles under the game's pause-menu **Settings → Game → Cheats** group. Both default to OFF and are ignored during network games.
- Uses a Switch setup stub: the NRO expects the user's own GTA2 game files beside it. Copyrighted game data is not included in the build.

## Upload and build

1. Add `.github/workflows/build-switch.yml`, `switch/patch.py`, and this README to your private `reG2-Switch` repository. Keep the repository private; do not add a license file for upstream code you do not own.
2. Open the repository's **Actions** tab.
3. Select **Build reG2 Nintendo Switch NRO**, then click **Run workflow**.
4. When the job succeeds, open its run and download the `reG2-switch-nro` artifact. It contains `reG2.nro`.

The workflow is manual-only, so uploading the files will not start a build until you click **Run workflow**.

## SD card layout

Create `/switch/reG2/` on the Switch SD card. Put `reG2.nro` there and copy the relevant files from your own GTA2 installation beside it, preserving the original folder structure. At minimum the `data/` folder must contain `fstyle.sty` (or `FSTYLE.STY`). The NRO does not contain GTA2 data.

Launch `reG2.nro` from the Homebrew Menu. The first real-device run is still required to verify graphics, audio, controller input, and game-data compatibility.

## Build inputs

- Upstream reG2 commit: `3c13efc` (`reG2-project/reG2`).
- SDL3 Switch backend commit: `07ea26a3` (`nx-mod/sdl3-nx`, branch `switch-sdl3-deko3d`).
- devkitPro container: `devkitpro/devkita64`.

The SDL3 Switch backend is a community fork, not an official Nintendo or devkitPro SDL3 release. The workflow may need follow-up fixes if the first cross-compile exposes platform-specific issues.
