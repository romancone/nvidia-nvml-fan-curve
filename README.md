# NVIDIA NVML Fan Curve

Temperature-based NVIDIA GPU fan control for Linux and a reusable Ansible role
in [ansible/roles/nvidia_fan_curve](ansible/roles/nvidia_fan_curve).
Written from scratch, the controller uses Python 3 and the NVIDIA driver's
NVML shared library.

GPU selection is explicit by UUID. The controller applies a linearly interpolated
curve to every reported fan on each selected GPU. Higher demand applies immediately.
A decrease uses a 3 °C hysteresis margin and a 30-second delay. Polling defaults
to two seconds, with a write reassertion every 30 seconds.

## Default curve

| GPU temperature | Requested fan speed |
| --- | --- |
| ≤40 °C | 30% |
| 50 °C | 35% |
| 60 °C | 40% |
| 70 °C | 50% |
| 80 °C | 60% |
| 84 °C | 65% |
| 86 °C | 70% |
| 88 °C | 75% |
| 90 °C | 80% |
| 92 °C | 90% |
| ≥94 °C | 100% |

### Test setup and noise

The curve was tested with an RTX PRO 6000 Blackwell Max-Q in a compact
ASUS Prime AP201 case. The build used one exhaust fan and one bottom intake fan
directly below the GPU blower. The perforated panels help air move through the
compact enclosure.

At roughly 300 W under sustained GPU load, the median GPU temperature was 82 °C.
The controller logged a peak of 85 °C and requested at most 68% fan speed.
At idle, the GPU settled around 40 °C at about 31% fan speed.

On this build, 60% was still quiet, 65% was clearly audible, and 75% was loud
but tolerable. At 100%, the blower was extremely loud. These are subjective
observations.

### Why these points

The curve keeps fan speed low at idle and reaches the quiet 60% point at
80 °C. Above 80 °C it adds airflow in small steps: 65% at 84 °C, 70% at 86 °C
and 75% at 88 °C. This keeps noise down during sustained load while letting the
GPU run in the low 80s. The 90–94 °C points ramp up faster, from 80% to 100%.
The GPU stayed below that range in this test. Validate the curve with your
own enclosure and airflow.

## Manual configuration and operation

Requires Linux, Python 3.8+, systemd for service operation, a working NVIDIA
driver and libnvidia-ml.so.1. Fan writes require root and supported NVML fan APIs.

Create /etc/nvidia-nvml-fan-curve.json using your GPU UUID from nvidia-smi -L.

```json
{
  "gpu_uuids": ["GPU-00000000-0000-0000-0000-000000000000"],
  "curve": [[40, 30], [50, 35], [60, 40], [70, 50], [80, 60], [84, 65], [86, 70], [88, 75], [90, 80], [92, 90], [94, 100]],
  "poll_seconds": 2,
  "hysteresis_c": 3,
  "decrease_delay_seconds": 30,
  "reassert_seconds": 30
}
```

From the repository root, install the controller and validate the configuration.

```bash
sudo install -m 0755 ansible/roles/nvidia_fan_curve/files/nvidia-nvml-fan-curve /usr/local/sbin/
sudo /usr/local/sbin/nvidia-nvml-fan-curve --check
sudo /usr/local/sbin/nvidia-nvml-fan-curve
```

Ctrl-C requests automatic control before exit. To restore automatic control after
the controller has exited, run the recovery command.

```bash
sudo /usr/local/sbin/nvidia-nvml-fan-curve --auto
```

The controller holds a shared lock with the recovery command to prevent concurrent
instances of this program. Transfer ownership from any other fan controller first.

## Ansible deployment

The role installs Python 3, the controller, its JSON configuration and one systemd
unit. Host-specific UUIDs and curve overrides belong in inventory.
Use the [inventory example](ansible/inventory/hosts.example) and
[host variable example](ansible/inventory/gpu-host.example.yml).

```bash
cd ansible
cp inventory/hosts.example inventory/hosts
mkdir -p inventory/host_vars
cp inventory/gpu-host.example.yml inventory/host_vars/gpu-host.yml
# Edit the SSH address, account and GPU UUID before deployment.
ansible-playbook fans.yml --diff --limit gpu-host --list-hosts
ansible-playbook fans.yml --diff --limit gpu-host --check
ansible-playbook fans.yml --diff --limit gpu-host
```

The first check-mode run skips configuration validation when the controller would
need installation. A normal deployment validates JSON before replacing configuration.
Changed files are backed up. Reapplying an unchanged configuration should report changed=0.

The unit attempts automatic control after every stop, including process crashes,
then restarts on failure. Restart attempts are limited to five per two minutes.
Automatic-control recovery is best-effort if the GPU or driver is inaccessible.
A killed process needs systemd's recovery command. Hardware thermal protection
continues to determine the device's operating limits.

## Inspect and stop

On the managed host, inspect the service and its temperature/requested-speed log.

```bash
sudo systemctl status nvidia-nvml-fan-curve --no-pager
sudo journalctl -fu nvidia-nvml-fan-curve
nvidia-smi --query-gpu=uuid,temperature.gpu,fan.speed,power.draw,utilization.gpu --format=csv
```

Stop the controller and return automatic control through ExecStopPost.

```bash
sudo systemctl disable --now nvidia-nvml-fan-curve
```

NVML fan percentages report the intended fan speed. Confirm physical airflow and
cooling under representative load. A fan or driver failure can prevent software recovery.

## Local checks

```bash
python3 -m unittest discover -s tests
cd ansible
ansible-playbook fans.yml --diff --syntax-check -i inventory/hosts.example
```

## NVML reference

NVIDIA documents the fan control and automatic recovery calls in the
[NVML API](https://docs.nvidia.com/deploy/nvml-api/620/api/group__nvmlDeviceCommands.html).
