# attendance-agent (on-site)

A small Python service that runs on any always-on machine on the same network as the ZKTeco
devices. It reads the devices with [pyzk](https://github.com/fananimi/pyzk) and uploads punches
to the attendance API over HTTPS. The devices never need to be reachable from the internet.

## What it does each cycle (default every 60 s)

1. Connects to each device; reads its serial number, clock, counts and attendance log (and the
   user list every `users_every` cycles).
2. Queues punches at or after the device's **cursor** (the newest time already queued) in a local
   SQLite **outbox**.
3. Sends a **heartbeat**: which devices are online, their clocks and counts (this also registers
   new devices with the server).
4. Uploads the outbox in batches of up to 500. A batch leaves the outbox only after the server
   accepts it, so nothing is lost when the network or the server is down. Uploads are idempotent.
5. Claims **jobs** for its devices (add/remove a user, set the clock), runs them, reports results.
6. Optionally **clears** a device's log (`clear_after_upload: true`), only when its outbox is
   empty, with the device disabled during the check, and only if nothing on the device is newer
   than the cursor.

When the API is unreachable the wait between cycles doubles each time (60 s, 120 s, … up to 15 min)
and returns to normal after the next success.

## Requirements

- Python 3.11+ on Windows 10/11, Windows Server, or Linux.
- Network access to each device on TCP (or UDP) port 4370, and HTTPS access to the API.
- An **agent** API key: `python manage.py create_api_key --tenant <facility id> --name "<site> agent" --scope agent`.
  In Care360, `<facility id>` is the facility UUID (the `X-Facility-ID` value).

## Install

```bash
python -m venv C:\attendance-agent\venv          # Linux: python3 -m venv /opt/attendance-agent/venv
C:\attendance-agent\venv\Scripts\pip install attendance-agent   # or: pip install ./agent from the repo
```

## Configure

Copy `agent.example.yaml` to `agent.yaml`:

```yaml
api_url: https://care360-api.example.org/api/v1/attendance   # where the attendance app is mounted
api_key: env:ATTENDANCE_AGENT_KEY                             # or the key itself (keep the file private)
poll_seconds: 60
users_every: 10
batch_size: 500
data_dir: C:/ProgramData/attendance-agent      # outbox.sqlite3 lives here — back it up with the machine
log_file: C:/ProgramData/attendance-agent/agent.log
devices:
  - name: Main gate          # unique; shown in logs
    ip: 192.168.1.201
    port: 4370
    password: 0              # the device's comm key, if set
    timeout: 10
    force_udp: false         # true for older firmware that only speaks UDP
    ommit_ping: false        # true when ICMP is blocked between agent and device
    clear_after_upload: false
```

| Setting | Default | Notes |
|---|---|---|
| `api_url` | — | Required. No trailing slash needed |
| `api_key` | — | Required. `env:NAME` reads an environment variable |
| `poll_seconds` | 60 | At least 5 |
| `users_every` | 10 | Send each device's user list every N cycles (and on the first) |
| `batch_size` | 500 | 1–500 |
| `data_dir` | `agent-data` | Outbox and cursors |
| `log_file` | none | Rotates at 5 MB, keeps 5 |
| `max_backoff_seconds` | 900 | Longest wait after repeated failures |
| device `clear_after_upload` | false | Leave off unless device memory fills up; uploaded punches are safe on the server either way |

Check the setup before installing the service:

```bash
attendance-agent check -c agent.yaml     # each device: OK serial=… time=…; then API: OK
attendance-agent once -c agent.yaml -v   # one full cycle: queued=… uploaded=…
```

## Run as a service

### Windows (NSSM)

```powershell
nssm install AttendanceAgent C:\attendance-agent\venv\Scripts\attendance-agent.exe run -c C:\attendance-agent\agent.yaml
nssm set AttendanceAgent AppEnvironmentExtra ATTENDANCE_AGENT_KEY=att_xxxxxxxx_xxxxxxxx
nssm set AttendanceAgent Start SERVICE_AUTO_START
nssm set AttendanceAgent AppExit Default Restart
nssm start AttendanceAgent
```

### Linux (systemd)

`/etc/systemd/system/attendance-agent.service`:
```ini
[Unit]
Description=Attendance agent (ZKTeco → attendance API)
After=network-online.target
Wants=network-online.target

[Service]
User=attendance
Environment=ATTENDANCE_AGENT_KEY=att_xxxxxxxx_xxxxxxxx
ExecStart=/opt/attendance-agent/venv/bin/attendance-agent run -c /opt/attendance-agent/agent.yaml
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now attendance-agent
journalctl -u attendance-agent -f
```

## Commands

| Command | Does |
|---|---|
| `attendance-agent run -c agent.yaml` | Poll forever (the service command). Stops cleanly on Ctrl+C / SIGTERM |
| `attendance-agent once -c agent.yaml` | One cycle, prints a summary. Exit 1 if the API was unreachable |
| `attendance-agent check -c agent.yaml` | Tests every device and the key. Exit 1 on any failure |
| `attendance-agent reset-cursor --serial SN -c agent.yaml` | Re-read that device's whole log next cycle (the server ignores duplicates) |
| `-v` | Debug logging |

Exit code 2 means the configuration is invalid.

## Several sites, one tenant

Run one agent per site with its own key (or a shared agent key) and only that site's devices in
its `agent.yaml`. Each agent claims jobs only for the device serials it has seen.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `check`: device FAILED `can't reach device` | Wrong IP/port, device off, firewall. Try `ommit_ping: true` if ping is blocked; `force_udp: true` for old firmware |
| Device FAILED `Unauthenticated` | Device has a comm key: set `password` |
| `API: FAILED 401` | Wrong or revoked key, or the `env:` variable is not set for the service |
| `API: FAILED 403` | A **host** key was used; the agent needs an **agent** key |
| `API: FAILED 404` | `api_url` is wrong (must include the mount path, e.g. `/api/v1/attendance`) |
| Punches missing for a period | Device clock was moved backwards (records older than the cursor are skipped): run `reset-cursor` |
| Device shows "N min off" | Queue "Set device clock" from the device page; check the agent machine's own clock (NTP) |
| People show as "Not linked" | Link the device user to staff on the device page; earlier punches follow the link |
| Outbox keeps growing | Look for `API unavailable` in the log; uploads resume on their own once the API is back |

Files in `data_dir`: `outbox.sqlite3` (queue + cursors). Deleting it is safe only when the outbox
is empty; the next cycle then re-reads every device log and the server ignores duplicates.
