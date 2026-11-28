# wsaver

An OLED-safe screensaver and idle daemon for Ubuntu GNOME (Wayland and X11), written in pure Python using `python3-gi` (GTK 3, Cairo, GLib, Gio) with zero external dependencies.

![alt text](image.png)

## License and disclaimer

Free to download, use, copy, modify, fork, for personal and commercial use, send it to Mars on Elon's ship... Do whatever you wish.

No guarantees, no liability, use at your own risk.
This is just for fun (and for lack of an integrated screen saver).

## Quick Start (Run from Repo)

Launch the starfield screensaver immediately:

```bash
./bin/wsaver
```

Launch a specific mode or pick one at random:

```bash
./bin/wsaver -m starfield
./bin/wsaver -m matrix
./bin/wsaver -m particles
./bin/wsaver -m particles --particles-style swarm --particles-palette cyber
./bin/wsaver -m pictures --pictures-dir ~/Pictures   # remembers folder for future runs
./bin/wsaver -m pictures                             # reuses remembered folder
./bin/wsaver -m label
./bin/wsaver -m random
./bin/wsaver --list-modes
```

Run the idle watcher daemon using your Ubuntu **Settings → Power → Screen Blank** timeout:

```bash
./bin/wsaver --daemon
```

Run the idle watcher with a custom timeout (e.g. 10 seconds for testing):

```bash
./bin/wsaver -t 10
```

---

## Features

- **OLED-Safe Visual Modes (`--mode`):**
  - `starfield` *(default)*: 3D perspective starfield moving slowly forward through space on a pure black background, with distant slowly-drifting galaxies and nebulae, gently twinkling stars, occasional glowing comets, and random spaceships (Simpsons Rigellian UFO, TIE Fighter, X-Wing, Millennium Falcon, Star Destroyer) flying across the screen.
  - `matrix`: Classic green Matrix digital rain (Katakana, digits, and symbols) with glowing white-green leading glyphs and fading phosphor trails.
  - `particles`: Glowing OLED-safe particle simulation spanning all monitors with three styles (`constellation` plexus mesh, `swarm` wandering gravity/flow-field ribbons, and `fireflies` drifting/pulsing motes, plus `random`), five color palettes (`aurora`, `ember`, `ocean`, `cyber`, `mono`, plus `random`), configurable count/speed/brightness/link-distance/trails, and persistent settings in `~/.config/wsaver/config.json`.
  - `pictures`: Photo slideshow from a chosen folder with 8 randomized Cairo transitions (`crossfade`, `fade_black`, `slide`, `push_cover`, `wipe`, `iris`, `blinds`, `tiles`), subtle Ken Burns pan & zoom motion, EXIF auto-orientation, background async preloading, OLED brightness cap (default `0.85`), bag-shuffle (no repeats per cycle), and multi-monitor support (independent per monitor or mirrored). Settings passed via CLI are remembered in `~/.config/wsaver/config.json`.
  - `label`: Pure black fullscreen window with a subtle drifting status label.
  - `blank`: Pure black screen with no graphics or text.
  - `random`: Picks a random visual mode each time the screensaver activates (automatically includes `pictures` when a folder with images is configured).
- **Custom Images Support:** Drop any `.svg`, `.png`, `.webp`, or `.gif` images into `wsaver/assets/deep_space/` or `wsaver/assets/ships/` (or `~/.local/share/wsaver/deep_space/` and `~/.local/share/wsaver/ships/`) and they will automatically be loaded into the starfield rotation.
- **Safe D-Bus Session Inhibition:** Uses `Gtk.Application.inhibit()` (`IDLE | SUSPEND`) over D-Bus to prevent GNOME from dimming, blanking, locking the screen, or suspending the system while active — without mutating your persistent `gsettings` configuration. If the process ever crashes or is killed, GNOME automatically restores normal power behavior.
- **Idle Auto-Start & Ubuntu Power Settings Integration:** Can run as a zero-polling background daemon (`--daemon`) using GNOME Mutter's `org.gnome.Mutter.IdleMonitor` D-Bus interface. Automatically reads and live-syncs with **Settings → Power → Screen Blank** (`org.gnome.desktop.session` `idle-delay`), or accepts a custom timeout via `--timeout` (`-t`).
- **Wake on Activity:** In idle/daemon mode, moving the mouse, clicking, or pressing any key immediately dismisses the screensaver and re-arms the idle timer. In manual mode, press `ESC` or click anywhere to exit (in `pictures` mode, `Right`/`Left` arrows skip photos and `Space` pauses/resumes).

---

## Requirements

All dependencies come pre-installed on standard Ubuntu Desktop (22.04+):

- `python3`
- `python3-gi`, `python3-gi-cairo`, and `gir1.2-gtk-3.0`
- GNOME Desktop session (`org.gnome.Mutter.IdleMonitor` for `--daemon` mode)

---

## Installation & Auto-Start on Login

Install `wsaver` to `/usr/local/bin/wsaver` and install the `systemd --user` service unit:

```bash
sudo make install
```

Enable and start the background idle daemon so it runs automatically whenever you log in:

```bash
make enable-service
# equivalent to:
# systemctl --user daemon-reload
# systemctl --user enable --now wsaver.service
```

Check the daemon status or logs at any time:

```bash
systemctl --user status wsaver.service
journalctl --user -u wsaver.service -f
```

To stop and disable auto-start, or uninstall completely:

```bash
make disable-service
sudo make uninstall
```

---

## Command-Line Usage

```text
usage: wsaver [-h] [-V] [-m {starfield,matrix,pictures,label,blank,random}]
              [--list-modes] [-d] [-t SECONDS] [--respect-inhibitors]
              [--label LABEL] [--no-label] [--drift-interval SECONDS]
              [--pictures-dir PATH] [--pictures-duration SECONDS]
              [--pictures-transition-duration SECONDS]
              [--pictures-transition {random,crossfade,fade_black,slide,push_cover,wipe,iris,blinds,tiles}]
              [--pictures-brightness 0.05..1.0]
              [--pictures-fit {contain,cover}] [--ken-burns | --no-ken-burns]
              [--pictures-recursive | --no-pictures-recursive]
              [--pictures-mirror | --no-pictures-mirror]

OLED-safe Wayland/X11 screensaver for Ubuntu GNOME. Can be launched
immediately or run as an idle daemon synced with Ubuntu Power Settings
(Settings -> Power -> Screen Blank).

options:
  -h, --help            show this help message and exit
  -V, --version         show program's version number and exit
  -m, --mode {starfield,matrix,pictures,label,blank,random}
                        Screensaver display mode (default: starfield)
  --list-modes          List all available screensaver modes and exit
  -d, --daemon          Run in the background and automatically start the
                        screensaver when the system is idle (uses Ubuntu
                        'Screen Blank' timeout unless -t is set)
  -t, --timeout SECONDS
                        Idle timeout in seconds before activating the
                        screensaver (overrides Ubuntu Power Settings; implies
                        --daemon)
  --respect-inhibitors  Do not activate on idle if another application is
                        inhibiting the GNOME session
  --label LABEL         Custom status label text for 'label' mode (default:
                        'wsaver active — Press ESC or click anywhere to exit')
  --no-label            Show a pure black screen with no graphics or text
                        (alias for --mode blank)
  --drift-interval SECONDS
                        Seconds between label position shifts in 'label' mode
                        (default: 5.0)

pictures mode options:
  Settings passed here are automatically remembered in ~/.config/wsaver/config.json.

  --pictures-dir PATH   Folder containing images for 'pictures' mode
                        (remembered once set)
  --pictures-duration SECONDS
                        Seconds each image is displayed (default: 8.0)
  --pictures-transition-duration SECONDS
                        Duration of transition animations in seconds, 0 to
                        disable (default: 1.2)
  --pictures-transition {random,crossfade,fade_black,slide,push_cover,wipe,iris,blinds,tiles}
                        Transition style between images, or 'random' to pick
                        one each time (default: random)
  --pictures-brightness 0.05..1.0
                        OLED brightness cap multiplier for photos (default:
                        0.85)
  --pictures-fit {contain,cover}
                        Image scaling mode: 'contain' (full photo with black
                        bars) or 'cover' (fill screen) (default: contain)
  --ken-burns, --no-ken-burns
                        Enable or disable subtle Ken Burns pan & zoom motion
                        (default: enabled)
  --pictures-recursive, --no-pictures-recursive
                        Scan subfolders inside --pictures-dir (default:
                        enabled)
  --pictures-mirror, --no-pictures-mirror
                        Mirror the same photo across all monitors instead of
                        showing independent photos per monitor (default:
                        disabled)
```

---

## Project Structure

```text
wsaver/
├── Makefile                        # Build/install/service management targets
├── README.md                       # Project documentation
├── bin/
│   └── wsaver                      # Executable CLI script
├── systemd/
│   └── wsaver.service              # systemd --user service unit
└── wsaver/
    ├── __init__.py                 # Package version
    ├── __main__.py                 # Module entrypoint (python3 -m wsaver)
    ├── cli.py                      # Argument parsing & CLI entrypoint
    ├── config.py                   # Persistent XDG JSON config (~/.config/wsaver/config.json)
    ├── app.py                      # Gtk.Application & D-Bus session inhibitor
    ├── idle.py                     # Mutter IdleMonitor & Gio.Settings integration
    ├── window.py                   # Fullscreen GTK window, cursor & input handling
    └── views/
        ├── __init__.py             # Mode registry & view factory
        ├── drifting_label.py       # Drifting OLED-safe status label widget
        ├── matrix.py               # Matrix digital rain widget
        ├── particles.py            # Glowing particle simulation (constellation/swarm/fireflies)
        ├── pictures.py             # Photo slideshow with transitions & Ken Burns
        └── starfield.py            # 3D perspective starfield + comets widget
```
---
## Contributing
Just open a PR or drop an email