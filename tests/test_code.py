import os
import types
import unittest
from unittest import mock

from tests.support import load_src_module, make_adafruit_logging_stub


class StopLoop(BaseException):
    """Sentinel used by tests to break out of the infinite main loop."""


class FakeTime:
    def __init__(self, start_ns: int = 0) -> None:
        self.now_ns = start_ns
        self.sleeps = []

    def monotonic_ns(self) -> int:
        return self.now_ns

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now_ns += int(seconds * 1_000_000_000)


class FakeLED:
    def __init__(self) -> None:
        self.history = []
        self._value = False

    def switch_to_output(self, value: bool = False) -> None:
        self.value = value

    @property
    def value(self) -> bool:
        return self._value

    @value.setter
    def value(self, new_value: bool) -> None:
        self._value = new_value
        self.history.append(new_value)


class FakeWatchdog:
    def __init__(self) -> None:
        self.timeout = None
        self.mode = None
        self.feed_count = 0

    def feed(self) -> None:
        self.feed_count += 1


class FakeSCD4X:
    def __init__(self, samples) -> None:
        self._samples = list(samples)
        self._current = None
        self.periodic_started = False

    def start_periodic_measurement(self) -> None:
        self.periodic_started = True

    @property
    def data_ready(self) -> bool:
        if not self._samples:
            return False
        sample = self._samples.pop(0)
        if sample is None:
            return False
        self._current = sample
        return True

    @property
    def CO2(self):
        return self._current[0]

    @property
    def temperature(self):
        return self._current[1]

    @property
    def relative_humidity(self):
        return self._current[2]


class TestCode(unittest.TestCase):
    def _build_env(
        self,
        *,
        usb_connected: bool = False,
        samples=(),
        loop_action=None,
        start_ns: int = 0,
        wifi_error: Exception | None = None,
    ):
        events = []
        fake_time = FakeTime(start_ns=start_ns)
        fake_led = FakeLED()
        fake_watchdog = FakeWatchdog()
        fake_scd4x = FakeSCD4X(samples)
        mqtt_clients = []

        adafruit_logging = make_adafruit_logging_stub()

        board = types.ModuleType("board")
        board.LED = "LED"
        board.GP2 = "GP2"
        board.GP3 = "GP3"

        busio = types.ModuleType("busio")
        busio.I2C = lambda scl, sda: ("I2C", scl, sda)

        digitalio = types.ModuleType("digitalio")
        digitalio.DigitalInOut = lambda pin: fake_led

        mdns = types.ModuleType("mdns")
        mdns.Server = lambda radio: types.SimpleNamespace(hostname=None)

        watchdog_mod = types.ModuleType("watchdog")
        watchdog_mod.WatchDogMode = types.SimpleNamespace(RESET="RESET", RAISE="RAISE")

        microcontroller = types.ModuleType("microcontroller")
        microcontroller.cpu = types.SimpleNamespace(uid=bytes.fromhex("0123456789abcdef"))
        microcontroller.watchdog = fake_watchdog
        microcontroller.reset = lambda: events.append(("microcontroller.reset",))

        socketpool = types.ModuleType("socketpool")
        socketpool.SocketPool = lambda radio: "SOCKET_POOL"

        storage = types.ModuleType("storage")
        storage.getmount = lambda path: types.SimpleNamespace(readonly=True)

        supervisor = types.ModuleType("supervisor")
        supervisor.runtime = types.SimpleNamespace(usb_connected=usb_connected)
        supervisor.reload = lambda: events.append(("supervisor.reload",))

        wifi = types.ModuleType("wifi")

        def wifi_connect(ssid, password):
            events.append(("wifi.connect", ssid, password))
            if wifi_error is not None:
                raise wifi_error

        wifi.radio = types.SimpleNamespace(
            hostname=None,
            ipv4_address="192.0.2.10",
            ipv4_gateway="192.0.2.1",
            ipv4_dns="192.0.2.1",
            connect=wifi_connect,
        )

        class FakeMQTT:
            def __init__(self, **kwargs) -> None:
                self.init_kwargs = kwargs
                self.logger = None
                self.published = []
                self.loop_calls = 0
                mqtt_clients.append(self)

            def will_set(self, topic, payload, *, retain=False, qos=0) -> None:
                events.append(("will_set", topic, payload, retain, qos))

            def connect(self) -> None:
                events.append(("connect",))

            def publish(self, topic, payload, *, retain=False, qos=0) -> None:
                events.append(("publish", topic, payload, retain, qos))
                self.published.append((topic, payload, retain, qos))

            def loop(self) -> None:
                self.loop_calls += 1
                events.append(("loop", self.loop_calls))
                if loop_action is not None:
                    loop_action(self.loop_calls, fake_time, fake_watchdog)

        minimqtt_pkg = types.ModuleType("adafruit_minimqtt")
        minimqtt_mod = types.ModuleType("adafruit_minimqtt.adafruit_minimqtt")
        minimqtt_mod.MQTT = FakeMQTT
        minimqtt_pkg.adafruit_minimqtt = minimqtt_mod

        scd4x_mod = types.ModuleType("adafruit_scd4x")
        scd4x_mod.SCD4X = lambda i2c: fake_scd4x

        mqtt_real = load_src_module(self, "mqtt.py", module_name="pico_co2_mqtt_for_code")
        logging_real = load_src_module(
            self,
            "logging.py",
            module_name="pico_co2_logging_for_code",
            stubs={
                "adafruit_logging": adafruit_logging,
                "storage": storage,
                "supervisor": supervisor,
            },
        )

        code_module = load_src_module(
            self,
            "code.py",
            module_name="pico_co2_code",
            stubs={
                "board": board,
                "busio": busio,
                "digitalio": digitalio,
                "mdns": mdns,
                "microcontroller": microcontroller,
                "socketpool": socketpool,
                "storage": storage,
                "supervisor": supervisor,
                "watchdog": watchdog_mod,
                "wifi": wifi,
                "adafruit_logging": adafruit_logging,
                "adafruit_minimqtt": minimqtt_pkg,
                "adafruit_minimqtt.adafruit_minimqtt": minimqtt_mod,
                "adafruit_scd4x": scd4x_mod,
                "logging": logging_real,
                "mqtt": mqtt_real,
            },
        )

        env_vars = {
            "WIFI_HOSTNAME": "pico-co2-test",
            "CIRCUITPY_WIFI_SSID": "test-ssid",
            "CIRCUITPY_WIFI_PASSWORD": "test-password",
            "MQTT_HOSTNAME": "mqtt.example.com",
            "MQTT_USERNAME": "mqtt-user",
            "MQTT_PASSWORD": "mqtt-pass",
        }
        env_patch = mock.patch.dict(os.environ, env_vars, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

        time_patch_ns = mock.patch.object(
            code_module.time, "monotonic_ns", side_effect=fake_time.monotonic_ns
        )
        time_patch_sleep = mock.patch.object(
            code_module.time, "sleep", side_effect=fake_time.sleep
        )
        time_patch_ns.start()
        time_patch_sleep.start()
        self.addCleanup(time_patch_ns.stop)
        self.addCleanup(time_patch_sleep.stop)

        return types.SimpleNamespace(
            code=code_module,
            events=events,
            time=fake_time,
            led=fake_led,
            watchdog=fake_watchdog,
            watchdog_mod=watchdog_mod,
            scd4x=fake_scd4x,
            mqtt_clients=mqtt_clients,
            logger=adafruit_logging.getLogger(),
        )

    def test_startup_mqtt_client_will_before_connect_and_discovery(self) -> None:
        def stop_first_loop(_call, _time, _watchdog):
            raise StopLoop()

        env = self._build_env(usb_connected=True, loop_action=stop_first_loop)
        with self.assertRaises(StopLoop):
            env.code.main(env.logger)

        self.assertTrue(env.scd4x.periodic_started)
        self.assertEqual(len(env.mqtt_clients), 1)
        client = env.mqtt_clients[0]
        device_id = "0123456789abcdef"
        availability_topic = f"sensor/{device_id}/availability"

        self.assertEqual(client.init_kwargs["client_id"], device_id)
        self.assertEqual(client.init_kwargs["keep_alive"], 20)
        self.assertEqual(client.init_kwargs["recv_timeout"], 5)
        self.assertFalse(client.init_kwargs["is_ssl"])

        will_index = env.events.index(
            ("will_set", availability_topic, "offline", True, 1)
        )
        connect_index = env.events.index(("connect",))
        online_index = env.events.index(
            ("publish", availability_topic, "online", True, 1)
        )
        discovery_indices = [
            index
            for index, event in enumerate(env.events)
            if event[0] == "publish" and event[1].startswith("homeassistant/sensor/")
        ]

        self.assertLess(will_index, connect_index)
        self.assertLess(connect_index, online_index)
        self.assertEqual(len(discovery_indices), 3)
        self.assertTrue(all(online_index < index for index in discovery_indices))

        # LED turns on at startup and turns off once monitoring begins
        self.assertEqual(env.led.history, [True, False])
        self.assertIsNone(env.watchdog.mode)
        self.assertEqual(env.watchdog.feed_count, 0)

    def test_monotonic_ns_averaging_invalid_samples_and_buffer_reset(self) -> None:
        # Start 100 days in to confirm integer nanosecond math works past 30-bit float precision
        start_ns = 100 * 86_400 * 1_000_000_000
        step_ns = 30 * 1_000_000_000

        samples = [
            (600, 20.0, 40.0),   # loop 1: t+30s -> buffered
            (800, 22.0, 50.0),   # loop 2: t+60s -> publishes avg (700.0, 21.0, 45.0)
            (0, 22.0, 50.0),     # loop 3: t+90s -> skipped (invalid CO2 == 0)
            (None, 22.0, 50.0),  # loop 4: t+120s -> skipped (CO2 is None), empty buffer -> no publish
            (500, None, 35.0),   # loop 5: t+150s -> skipped (temperature is None)
            (500, 19.0, None),   # loop 6: t+180s -> skipped (humidity is None)
            (500, 19.0, 35.0),   # loop 7: t+210s -> publishes (500.0, 19.0, 35.0)
            (900, 23.0, 55.0),   # loop 8: t+240s -> buffered (< 60s)
            None,                # loop 9: t+270s -> data_ready=False, publishes buffered (900.0, 23.0, 55.0)
        ]

        def advance_clock(call_number, fake_time, _watchdog):
            if call_number > len(samples):
                raise StopLoop()
            fake_time.now_ns += step_ns

        env = self._build_env(
            usb_connected=False,
            samples=samples,
            loop_action=advance_clock,
            start_ns=start_ns,
        )
        with self.assertRaises(StopLoop):
            env.code.main(env.logger)

        device_id = "0123456789abcdef"
        state_publishes = [
            (topic, payload, retain, qos)
            for topic, payload, retain, qos in env.mqtt_clients[0].published
            if topic.startswith(f"sensor/{device_id}/state/")
        ]
        self.assertEqual(
            state_publishes,
            [
                (f"sensor/{device_id}/state/co2", "700.0", False, 0),
                (f"sensor/{device_id}/state/temperature", "21.0", False, 0),
                (f"sensor/{device_id}/state/humidity", "45.0", False, 0),
                (f"sensor/{device_id}/state/co2", "500.0", False, 0),
                (f"sensor/{device_id}/state/temperature", "19.0", False, 0),
                (f"sensor/{device_id}/state/humidity", "35.0", False, 0),
                (f"sensor/{device_id}/state/co2", "900.0", False, 0),
                (f"sensor/{device_id}/state/temperature", "23.0", False, 0),
                (f"sensor/{device_id}/state/humidity", "55.0", False, 0),
            ],
        )

        # Watchdog configured and fed on every loop iteration when headless
        self.assertEqual(env.watchdog.timeout, 8)
        self.assertEqual(env.watchdog.mode, env.watchdog_mod.WatchDogMode.RESET)
        self.assertEqual(env.watchdog.feed_count, len(samples) + 1)

        # LED blinked True->False for each publish batch and ended off
        self.assertFalse(env.led.value)
        warnings = [msg for level, msg in env.logger.records if level == "WARNING"]
        self.assertEqual(len(warnings), 4)

    def test_crash_recovery_headless_feeds_watchdog_and_resets(self) -> None:
        def crash_on_second_loop(call_number, _time, _watchdog):
            if call_number == 2:
                raise RuntimeError("broker disconnected")

        env = self._build_env(usb_connected=False, loop_action=crash_on_second_loop)
        env.code._run()

        self.assertEqual(env.watchdog.timeout, 8)
        self.assertEqual(env.watchdog.mode, env.watchdog_mod.WatchDogMode.RESET)
        # 2 feeds in main loop + 10 feeds during crash recovery backoff
        self.assertEqual(env.watchdog.feed_count, 12)
        self.assertEqual(env.time.sleeps, [1] * 10)
        self.assertIn(("microcontroller.reset",), env.events)
        self.assertNotIn(("supervisor.reload",), env.events)
        self.assertTrue(
            any(
                level == "CRITICAL" and "broker disconnected" in message
                for level, message in env.logger.records
            )
        )

    def test_crash_recovery_usb_reloads_without_watchdog(self) -> None:
        def crash_on_first_loop(_call, _time, _watchdog):
            raise RuntimeError("usb error")

        env = self._build_env(usb_connected=True, loop_action=crash_on_first_loop)
        env.code._run()

        self.assertIsNone(env.watchdog.mode)
        self.assertEqual(env.watchdog.feed_count, 0)
        self.assertEqual(env.time.sleeps, [1] * 10)
        self.assertIn(("supervisor.reload",), env.events)
        self.assertNotIn(("microcontroller.reset",), env.events)

    def test_crash_during_startup_does_not_feed_unarmed_watchdog(self) -> None:
        env = self._build_env(
            usb_connected=False, wifi_error=OSError("Wi-Fi unavailable")
        )
        env.code._run()

        self.assertIsNone(env.watchdog.mode)
        self.assertEqual(env.watchdog.feed_count, 0)
        self.assertEqual(env.time.sleeps, [1] * 10)
        self.assertIn(("microcontroller.reset",), env.events)
