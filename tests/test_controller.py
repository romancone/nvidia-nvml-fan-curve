import json
import runpy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "ansible/roles/nvidia_fan_curve/files/nvidia-nvml-fan-curve"
MODULE = runpy.run_path(str(SOURCE))
GPU = "GPU-00000000-0000-0000-0000-000000000001"
CONFIG = {
    "gpu_uuids": [GPU],
    "curve": [[40, 35], [60, 60], [80, 100]],
    "poll_seconds": 2,
    "hysteresis_c": 3,
    "decrease_delay_seconds": 30,
    "reassert_seconds": 30,
}


class FakeNVML:
    def __init__(self, fail_fan=None):
        self.writes = []
        self.restored = []
        self.fail_fan = fail_fan

    def device(self, identifier):
        return identifier, 2

    def limits(self, handle):
        return 30, 100

    def temperature(self, handle):
        return 70

    def set_speed(self, handle, fan, speed):
        self.writes.append((fan, speed))
        if fan == self.fail_fan:
            raise RuntimeError("fan write failed")

    def restore(self, handle, fan):
        self.restored.append(fan)


class OneCycle:
    def __init__(self):
        self.done = False

    def is_set(self):
        return self.done

    def wait(self, seconds):
        self.done = True


class ControllerTests(unittest.TestCase):
    def test_interpolation_and_bounds(self):
        speed = MODULE["curve_speed"]
        self.assertEqual(speed(CONFIG["curve"], 20), 35)
        self.assertEqual(speed(CONFIG["curve"], 50), 48)
        self.assertEqual(speed(CONFIG["curve"], 70), 80)
        self.assertEqual(speed(CONFIG["curve"], 100), 100)

    def test_config_rejects_decreasing_curve_and_invalid_values(self):
        for changed in (
            {"curve": [[40, 50], [60, 40], [80, 100]]},
            {"curve": [[40, 35], [80, 90]]},
            {"gpu_uuids": [GPU, GPU]},
            {"poll_seconds": 0},
        ):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "config.json"
                path.write_text(json.dumps({**CONFIG, **changed}))
                with self.assertRaises(ValueError):
                    MODULE["load_config"](path)

    def test_success_and_stop_restore_every_fan(self):
        nvml = FakeNVML()
        MODULE["run_controller"](nvml, CONFIG, OneCycle())
        self.assertEqual(nvml.writes, [(0, 80), (1, 80)])
        self.assertEqual(nvml.restored, [0, 1])

    def test_partial_write_failure_restores_every_fan(self):
        nvml = FakeNVML(fail_fan=1)
        with self.assertRaises(RuntimeError):
            MODULE["run_controller"](nvml, CONFIG, OneCycle())
        self.assertEqual(nvml.restored, [0, 1])

    def test_invalid_hardware_limits_prevent_manual_control(self):
        nvml = FakeNVML()
        nvml.limits = lambda _: (40, 100)
        with self.assertRaises(ValueError):
            MODULE["run_controller"](nvml, CONFIG, OneCycle())
        self.assertEqual(nvml.writes, [])

    def test_recovery_continues_after_one_gpu_is_missing(self):
        nvml = FakeNVML()
        def lookup(identifier):
            if identifier != GPU:
                raise RuntimeError("GPU lost")
            return identifier, 2
        nvml.device = lookup
        with self.assertRaises(RuntimeError):
            MODULE["restore_configured"](nvml, {**CONFIG, "gpu_uuids": ["missing", GPU]})
        self.assertEqual(nvml.restored, [0, 1])

    def test_rising_demand_is_immediate_and_decrease_is_delayed(self):
        nvml = FakeNVML()
        temperatures = iter([70, 80, 50, 50])
        nvml.temperature = lambda _: next(temperatures)
        stop = threading.Event()
        cycles = 0
        def wait(_):
            nonlocal cycles
            cycles += 1
            if cycles == 4:
                stop.set()
        stop.wait = wait
        with patch("time.monotonic", side_effect=[100, 102, 104, 136]):
            MODULE["run_controller"](nvml, CONFIG, stop)
        self.assertEqual(nvml.writes, [(0, 80), (1, 80), (0, 100), (1, 100), (0, 52), (1, 52)])


if __name__ == "__main__":
    unittest.main()
