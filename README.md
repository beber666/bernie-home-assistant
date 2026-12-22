# Bernie Link for Home Assistant

Follow a laser engraver shared by [Bernie Link](https://bernie.websolutis.com/) from Home Assistant: laser state,
job progress and remaining time, last alarm, laser hours, camera; pause or stop the job; get notified when a job ends
or an alarm fires (flame, tilt, lid…).

**No job ever starts from Home Assistant.** Bernie Link only starts a job confirmed by a person on the device that
sent it. Resuming a paused job fires the laser again: the *Resume* button only asks, and you confirm it in
**Settings › Repairs** (a dialog automations cannot answer), within 2 minutes.

## Installation

### HACS (custom repository)

1. HACS › ⋮ › **Custom repositories** › add the URL of this repository, type **Integration**.
2. Install **Bernie Link**, then restart Home Assistant.

### By hand

Copy `custom_components/bernie_link` into the `custom_components` folder of your Home Assistant configuration, then
restart Home Assistant.

## Setup

Bernie Link announces itself on the network (Bonjour / mDNS `_bernie-hub._tcp`): Home Assistant shows it under
**Settings › Devices & services › Discovered**. Otherwise, **Add integration › Bernie Link** and type its address
(`bernie-link.local` or its IP address; port `46490`).

Then type the **pairing code** (8 characters, without 0, O, 1, I or L):

| Bernie Link on | Where to read the code |
|---|---|
| Linux, Raspberry Pi, Orange Pi | `sudo bernie-hub --code` on the board (also shown at the end of the installation) |
| Windows | the Bernie Link window (`bernie-hub.exe`) |
| Mac sharing its laser | Settings › Automation › Laser Sharing |
| Bernie desktop app | Laser panel › Connection, once sharing is on |

After 8 wrong codes in a row, Bernie Link draws a new code, and every paired device must type it again. So as soon as
Bernie Link refuses the code once, the integration **stops polling** and asks for the new code (reauthentication):
it never burns the remaining tries by itself.

## Entities

One device *Bernie Link &lt;name&gt;* per Bernie Link.

| Entity | Content |
|---|---|
| Laser state | disconnected, idle, running, paused, moving, alarm, door open, homing, sleeping… |
| Progress | % of the running job |
| Job | name of the running job (attributes: device that sent it, time elapsed) |
| Remaining time | estimated from the G-code, corrected by the measured speed; pauses excluded |
| Jobs waiting | jobs in the queue of Bernie Link |
| Last job | completed or interrupted (attributes: name, device, error, duration) |
| Last alarm | meaning of the last alarm of the laser since the start of the last job (attribute: code) |
| Laser hours, working hours | counters of Bernie Link |
| Maintenance due, Bernie Link version, firmware | diagnostics |
| Laser connected, Job running, Laser firing, Door, Alarm | binary sensors |
| Pause, Resume, Stop | buttons (Resume: confirmed in Settings › Repairs) |
| Home, Unlock | buttons of Bernie Link without a screen, **disabled by default**: they move the head without any confirmation, enable them only if someone watches the machine |
| Camera | image of the camera served by Bernie Link, when it has one |

Bernie Link is read every 5 seconds, every second while a job runs or waits.

## Events

| Event | Data |
|---|---|
| `bernie_link_job_finished` | `device_id`, `entry_id`, `name`, `completed`, `error`, `duration_s`, `lines`, `client` |
| `bernie_link_alarm` | `device_id`, `entry_id`, `code`, `meaning` |

Example: notify the phone and turn the extraction off at the end of a job.

```yaml
automation:
  - alias: Laser job finished
    triggers:
      - trigger: event
        event_type: bernie_link_job_finished
    actions:
      - action: notify.mobile_app_my_phone
        data:
          title: "Laser"
          message: >-
            {{ trigger.event.data.name }}
            {{ 'finished' if trigger.event.data.completed else 'interrupted: ' ~ trigger.event.data.error }}
      - delay: "00:02:00"
      - action: switch.turn_off
        target:
          entity_id: switch.extraction

  - alias: Laser alarm
    triggers:
      - trigger: event
        event_type: bernie_link_alarm
    actions:
      - action: notify.mobile_app_my_phone
        data:
          title: "Laser alarm {{ trigger.event.data.code }}"
          message: "{{ trigger.event.data.meaning }}"
          data:
            priority: high
```

## Tests

```bash
python3 -m venv .venv
.venv/bin/pip install pytest-homeassistant-custom-component PyTurboJPEG
.venv/bin/python -m pytest
```

## License

MIT — see [LICENSE](LICENSE). The integration only talks to the public HTTP API of Bernie Link.
