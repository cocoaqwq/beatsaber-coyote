# Beat Saber Coyote Zap

Miss a block in Beat Saber and a DG-LAB Coyote 3.0 fires a short zap on channels A and B. A local overlay shows the shock count for OBS.

The app reads live miss data from the [DataPuller](https://github.com/WentTheFox/BSDataPuller) Beat Saber plugin and talks to the Coyote 3.0 over Bluetooth LE. No phone app is required while it is running.

## Features

- Zaps on missed notes and bad cuts
- Independent A/B channel power, pulse intensity, duration, and frequency
- Direct Coyote 3.0 Bluetooth connection
- OBS browser overlay with session and per-song shock counts
- Configurable from `config.toml` or the command line

## Requirements

- Windows PC with Bluetooth LE
- Python 3.11 or newer
- Beat Saber with mods enabled
- [DataPuller](https://github.com/WentTheFox/BSDataPuller) matching your Beat Saber version
- DG-LAB Coyote 3.0

DataPuller serves gameplay JSON on:

- `ws://127.0.0.1:2946/BSDataPuller/LiveData`
- `ws://127.0.0.1:2946/BSDataPuller/MapData`

`LiveData.Misses` increases for fully missed notes and bad cuts. Bombs do not count as misses.

## Install

1. Install DataPuller and its dependencies into Beat Saber.
2. Clone this repo and install the Python dependencies:

```powershell
git clone https://github.com/cocoaqwq/beatsaber-coyote
cd beatsaber-coyote
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

On Windows you can also double-click `start.bat`. The first launch creates the virtual environment and installs dependencies.

## Run

1. Power on the Coyote 3.0.
2. Disconnect the DG-LAB phone app. The box usually accepts one Bluetooth connection at a time.
3. Start Beat Saber
4. Start the zap app:

```powershell
python -m beatsaber_zap
```

The default output is low-moderate power. The first armed run asks you to type `YES`. `Ctrl+C` stops the app and sets both channels back to 0.

The Coyote is found by scanning for Bluetooth name `47L121000`. To skip scanning, put the MAC address in `config.toml` or pass `--address`.

```powershell
python -m beatsaber_zap --scan
```

## Shock power

Channel power is `0` to `200`. Pulse intensity is `0` to `100`.

Edit `config.toml`:

```toml
[coyote]
channel_power_a = 50
channel_power_b = 50
pulse_intensity = 100
duration_s = 0.2
```

Or set power for one launch:

```powershell
python -m beatsaber_zap --power 40
python -m beatsaber_zap --power-a 40 --power-b 30
```

Restart the app after changing `config.toml`.

## OBS overlay

While the app is running, the overlay is available at:

- OBS: `http://127.0.0.1:8765/`
- Browser preview: `http://127.0.0.1:8765/?preview=1`
- Number only: `http://127.0.0.1:8765/?compact=1`

In OBS:

1. Add a **Browser** source.
2. Set the URL to `http://127.0.0.1:8765/`.
3. Set width to `420` and height to `180`.
4. Leave **Shutdown source when not visible** unchecked.

The large number is shocks this session. The smaller line is the current song and shocks on that song.

Reset the session count:

```powershell
Invoke-RestMethod -Method POST http://127.0.0.1:8765/api/reset
```

## Configuration

| Key | Default | Meaning |
| --- | --- | --- |
| `beatsaber.host` | `127.0.0.1` | DataPuller host |
| `beatsaber.port` | `2946` | DataPuller port |
| `coyote.address` | empty | BLE address, or empty to scan |
| `coyote.channel_power_a` | `200` | Channel A power |
| `coyote.channel_power_b` | `200` | Channel B power |
| `coyote.pulse_intensity` | `100` | Pulse intensity |
| `coyote.pulse_frequency` | `10` | Pulse frequency |
| `coyote.duration_s` | `0.2` | Zap length in seconds |
| `coyote.max_continuous_s` | `1.0` | Cap when misses stack |
| `overlay.port` | `8765` | Overlay HTTP port |

Useful flags:

```powershell
python -m beatsaber_zap --dry-run --yes
python -m beatsaber_zap --mock-game --dry-run --yes
python -m beatsaber_zap --test-zap --power 20
python -m beatsaber_zap --duration 0.2 --pulse-intensity 80
python -m beatsaber_zap --host 192.168.1.20
```

`--dry-run` watches misses without connecting the Coyote. `--mock-game` starts a fake DataPuller feed. `--host` is for Beat Saber running on another PC.

## Safety

This software drives an electrical stimulation device. Use it only if you already know how to operate a Coyote safely.

- Keep a way to power the box off.
- Start below maximum power on a new setup.
- Place electrodes according to the Coyote manual. Keep pads below the waist, and never place them on the chest, neck, or head.
- Do not use the device if the manual lists you as restricted, including pacemakers, heart conditions, or epilepsy.
- Stop output before moving or reseating pads.

The authors are not responsible for injury or hardware damage.

## How it works

1. DataPuller publishes live Beat Saber state over a local websocket.
2. It watches for `Misses` and treats each increase as a shock trigger.
3. On a miss, it sets Coyote channels A and B and plays a short pulse.
4. The overlay server pushes the updated shock count to OBS.
