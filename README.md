# NVIDIA NVML Fan Curve

Temperature-based NVIDIA GPU fan control for Linux and a reusable Ansible role
in [ansible/roles/nvidia_fan_curve](ansible/roles/nvidia_fan_curve).
Uses Python 3 and the NVIDIA driver's NVML shared library.

GPU selection is explicit by UUID. The controller applies a linearly interpolated
curve to every reported fan on each selected GPU. Higher demand applies immediately.
A decrease uses a 3 °C hysteresis margin and a 30-second delay. Polling defaults
to two seconds, with a write reassertion every 30 seconds.

## Default curve

| GPU temperature | Requested fan speed |
| --- | --- |
| ≤40 °C | 35% |
| 50 °C | 45% |
| 60 °C | 60% |
| 70 °C | 75% |
| 80 °C | 80% |
| 85 °C | 85% |
| ≥90 °C | 100% |

This starting curve needs validation against the actual cooling system.
Reaching 100% cannot guarantee a temperature ceiling.

The API was tested manually on an RTX PRO 6000 Blackwell Max-Q with driver
615.71.10. Fixed 85% reduced core temperature from 85 °C to 77–79 °C at
approximately 300 W and 100% utilization. The controller and Ansible role
have local automated validation. Deployment and full-load validation are pending.

## Manual configuration and operation

Requires Linux, Python 3.8+, systemd for service operation, a working NVIDIA
driver and libnvidia-ml.so.1. Fan writes require root and supported NVML fan APIs.

Create /etc/nvidia-nvml-fan-curve.json using your GPU UUID from nvidia-smi -L.

```json
{
  "gpu_uuids": ["GPU-00000000-0000-0000-0000-000000000000"],
  "curve": [[40, 35], [50, 45], [60, 60], [70, 75], [80, 80], [85, 85], [90, 100]],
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

## Credits

Inspired by [jjziets/GPU_FAN_OC_Manager](https://github.com/jjziets/GPU_FAN_OC_Manager),
reviewed at [f45a67d](https://github.com/jjziets/GPU_FAN_OC_Manager/tree/f45a67da032a0e5f6d0a442b12fb89a97426923a).
This implementation was written from scratch.
Repository and role organization follows
[romancone/supermicro-ipmi-fan-curve](https://github.com/romancone/supermicro-ipmi-fan-curve).
NVIDIA documents the fan control and automatic recovery calls in the
[NVML API](https://docs.nvidia.com/deploy/nvml-api/620/api/group__nvmlDeviceCommands.html).
