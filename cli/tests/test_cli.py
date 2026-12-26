"""Exercise the public CLI against the SDK's simulated USB interfaces."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from unittest.mock import patch

import ch347
from usb2grove import cli

from _support import FakeBackendTestCase


class CliTestCase(FakeBackendTestCase):
    def invoke(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = cli.main(list(args))
        self.assertEqual(actual, status, out.getvalue() + err.getvalue())
        self.assertEqual(len(self.fake.opened), len(self.fake.closed))
        return out.getvalue(), err.getvalue()

    def result(self, *args, status=0):
        out, err = self.invoke(*args, "--json", status=status)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["ok"], status == 0)
        return report


class DiscoveryTest(CliTestCase):
    def test_list_and_info_do_not_open_interfaces(self):
        out, _ = self.invoke("--json", "list")
        self.assertEqual([d["role"] for d in json.loads(out)["devices"]], ["uart", "i2c"])
        library = dict(path="vendor", platform="fake", machine="test", python="3", version=None)
        with patch.object(ch347, "library_info", return_value=library):
            report = self.result("info", "--path", "fake:1")
        self.assertEqual(report["library"], library)
        self.assertEqual([d["path"] for d in report["devices"]], ["fake:1"])
        self.assertEqual(self.fake.opened, [])

    def test_empty_list_is_valid_but_scan_requires_hardware(self):
        self.fake.devices.clear()
        self.assertEqual(self.result("list")["count"], 0)
        report = self.result("i2c", "scan", status=2)
        self.assertEqual(report["error"]["code"], "DEVICE_NOT_FOUND")

    def test_duplicate_roles_require_explicit_path(self):
        self.fake.devices.append(replace(self.fake.devices[1], path="other"))
        report = self.result("i2c", "probe", "0x29", status=2)
        self.assertEqual(report["error"]["code"], "AMBIGUOUS_DEVICE")
        self.assertEqual(self.fake.opened, [])
        self.assertTrue(self.result("i2c", "probe", "0x29", "--path", "other")["ack"])
        self.assertEqual(self.fake.opened, ["other"])

    def test_wrong_role_rejected_before_io(self):
        report = self.result("uart", "send", "Hello", "--path", "fake:1", status=2)
        self.assertEqual(report["error"]["code"], "WRONG_INTERFACE")
        self.assertEqual(self.fake.opened, [])

    def test_reassigned_path_closes_without_writing(self):
        before = list(self.fake.devices)
        after = [replace(before[1], path="fake:0")]
        with patch.object(self.fake, "enumerate_devices", side_effect=[before, after]):
            report = self.result("uart", "send", "Hello", status=2)
        self.assertEqual(report["error"]["code"], "WRONG_INTERFACE")
        self.assertEqual(self.fake.uart_writes, [])
        self.assertEqual(self.fake.closed, [1])

    def test_busy_error_goes_to_stderr_in_text_mode(self):
        with patch.object(ch347, "open", side_effect=ch347.DeviceBusy("busy")):
            out, err = self.invoke("uart", "read", status=2)
        self.assertEqual(out, "")
        self.assertIn("DEVICE_BUSY", err)

    def test_invalid_inputs_return_json_without_device_access(self):
        cases = [
            ["i2c", "scan", "--first", "21", "--last", "20"],
            ["i2c", "read", "0x80", "0"],
            ["i2c", "read", "0x29", "0", "0"],
            ["i2c", "write", "0x29", "0", "FF" * 4096],
            ["i2c", "xfer", "0x29"],
            ["i2c", "xfer", "0x29", "--read", "4097"],
            ["uart", "send", "Hello", "--hex", "FF"],
            ["uart", "send", "--hex", "A"],
            ["uart", "xfer", ""],
            ["uart", "monitor", "--duration-ms", "0"],
            ["test", "--i2c-address", "0x78"],
        ]
        with patch.object(ch347, "list_devices") as enumerate_devices:
            for args in cases:
                with self.subTest(command=args[:2]):
                    report = self.result(*args, status=2)
                    self.assertEqual(report["error"]["code"], "INVALID_ARGUMENT")
            enumerate_devices.assert_not_called()


class I2CTest(CliTestCase):
    def test_scan_range_and_configuration(self):
        report = self.result("i2c", "scan", "--speed", "400000", "--clock-stretch",
                             "--timeout-ms", "150", "--first", "0x28", "--last", "0x29")
        self.assertEqual(report["addresses"], ["0x29"])
        self.assertEqual(self.fake.i2c_log, [(1, b"\x50", 0), (1, b"\x52", 0)])
        self.assertEqual(self.fake.i2c_mode, ch347.I2C_CLOCK_MODES[400000])
        self.assertTrue(self.fake.i2c_stretch)
        self.assertEqual(self.fake.timeouts, [(1, 150, 150)])

    def test_register_read_uses_repeated_start(self):
        report = self.result("i2c", "read", "0x29", "0x00", "2")
        self.assertEqual(report["read_hex"], "29 2A")
        self.assertEqual(self.fake.i2c_log, [(1, b"\x52\x00", 2)])

    def test_register_write_accepts_hex_bytes(self):
        report = self.result("i2c", "write", "0x29", "0x01", "FF")
        self.assertEqual(report["ack_count"], 3)
        self.assertEqual(self.fake.i2c_log, [(1, b"\x52\x01\xff", 0)])

    def test_raw_pure_read(self):
        self.fake.i2c_script = [(1, b"\xff")]
        self.assertEqual(self.result("i2c", "xfer", "41", "--read", "1")["read_hex"], "FF")
        self.assertEqual(self.fake.i2c_log, [(1, b"\x53", 1)])

    def test_raw_multi_byte_pointer(self):
        self.fake.i2c_script = [(4, b"\x01")]
        self.result("i2c", "xfer", "0x29", "--write", "0x01 0x02", "--read", "1")
        self.assertEqual(self.fake.i2c_log, [(1, b"\x52\x01\x02", 1)])

    def test_nack_is_not_success(self):
        report = self.result("i2c", "probe", "0x40", status=1)
        self.assertEqual(report["error"]["code"], "I2C_NACK")

    def test_partial_write_is_not_success(self):
        self.fake.i2c_script = [(2, b"")]
        report = self.result("i2c", "write", "0x29", "1", "FF", status=1)
        self.assertEqual(report["error"]["code"], "TRANSFER_FAILED")

    def test_failed_configuration_releases_device(self):
        with patch.object(self.fake, "set_timeout", side_effect=OSError("unplugged")):
            report = self.result("i2c", "scan", status=2)
        self.assertEqual(report["error"]["code"], "OS_ERROR")
        self.assertEqual(self.fake.closed, [1])
        self.assertEqual(self.fake.i2c_log, [])


class UARTTest(CliTestCase):
    def test_send_utf8_without_newline(self):
        report = self.result("uart", "send", "你好", "--baud", "9600", "--bits", "7",
                             "--parity", "even", "--stop", "2", "--byte-timeout", "16")
        self.assertEqual(self.fake.uart_writes, ["你好".encode()])
        self.assertEqual(report["bytes_written"], 6)
        self.assertEqual(self.fake.uart_settings, {
            "baud_rate": 9600, "data_bits": 7, "parity_code": ch347.PARITY_CODES["even"],
            "stop_code": ch347.STOP_CODES[2], "byte_timeout": 16,
        })
        self.assertFalse(self.fake.uart_reads)

    def test_xfer_shares_one_handle_and_preserves_binary_data(self):
        self.fake.uart_bytes = [b"\x00\xff"]
        report = self.result("uart", "xfer", "--hex", "EF01FFFFFFFF010003D700DB",
                             "--timeout-ms", "300", "--max-bytes", "2")
        self.assertEqual(self.fake.opened, ["fake:0"])
        self.assertEqual(self.fake.uart_writes, [bytes.fromhex("EF01FFFFFFFF010003D700DB")])
        self.assertEqual(self.fake.uart_reads, [(1, 2)])
        self.assertEqual(self.fake.timeouts[-1], (1, 300, 300))
        self.assertEqual(report["read_hex"], "00 FF")

    def test_read_never_writes(self):
        self.fake.uart_bytes = [b"OK"]
        out, err = self.invoke("uart", "read")
        self.assertEqual((out, err), ("RX (2): 4F 4B\n", ""))
        self.assertEqual(self.fake.uart_writes, [])

    def test_short_write_stops_before_read(self):
        with patch.object(self.fake, "uart_write", return_value=1) as write:
            report = self.result("uart", "xfer", "Hello", status=1)
        write.assert_called_once()
        self.assertEqual(report["error"]["code"], "TRANSFER_FAILED")
        self.assertFalse(self.fake.uart_reads)

    def test_timeout_does_not_resend(self):
        report = self.result("uart", "xfer", "AT", status=1)
        self.assertEqual(report["error"]["code"], "UART_TIMEOUT")
        self.assertEqual(self.fake.uart_writes, [b"AT"])

    def monitor(self, chunks, *flags):
        self.fake.uart_bytes = chunks
        times = [0.0] + [0.1] * len(chunks) + [1.0]
        with patch.object(cli.time, "monotonic", side_effect=times):
            out, err = self.invoke("uart", "monitor", "--duration-ms", "1000", *flags)
        self.assertEqual(err, "")
        self.assertEqual(self.fake.closed, [1])
        return out

    def test_monitor_emits_one_json_object_per_nonempty_chunk(self):
        out = self.monitor([b"\x01", b"", b"\x02\x03"], "--json")
        self.assertEqual([json.loads(line)["read_hex"] for line in out.splitlines()],
                         ["01", "02 03"])

    def test_monitor_reassembles_split_utf8(self):
        text = "测试\n".encode()
        self.assertEqual(self.monitor([text[:1], text[1:]]), "测试\n")

    def test_monitor_hex(self):
        self.assertEqual(self.monitor([b"\x00\xff"], "--hex"), "00 FF\n")

    def test_interrupted_monitor_releases_interface(self):
        with patch.object(self.fake, "uart_read", side_effect=KeyboardInterrupt):
            self.assertEqual(self.invoke("uart", "monitor", "--json", status=130), ("", ""))
        self.assertEqual(self.fake.closed, [1])


class ProductionTest(CliTestCase):
    firmware = bytes.fromhex("EF 01 FF FF FF FF 07 00 04 00 01 00 0C")
    sleeping = bytes.fromhex("EF 01 FF FF FF FF 07 00 03 FE 01 08")
    activated = bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")

    def test_sleeping_fingerprint_and_fragmented_reply(self):
        self.fake.uart_bytes = [b"", self.sleeping, self.activated, self.firmware[:4], self.firmware[4:]]
        report = self.result("test", "--i2c-address", "0x29", "--i2c-speed", "200000")
        self.assertTrue(report["passed"])
        i2c, uart = report["results"]
        self.assertEqual(i2c["data"], {"addresses": ["0x29"], "speed": 200000})
        self.assertEqual(uart["data"]["firmware_version"], "0x01")
        self.assertEqual([data[9] for data in self.fake.uart_writes], [0xD7, 0xD4, 0xD7])
        self.assertEqual(self.fake.opened, ["fake:1", "fake:0"])

    def test_failed_address_still_reports_uart(self):
        self.fake.uart_bytes = [b"", self.firmware]
        report = self.result("test", "--i2c-address", "0x30", status=1)
        self.assertFalse(report["passed"])
        self.assertEqual([r["passed"] for r in report["results"]], [False, True])

    def test_missing_uart_reply_is_reported_per_port(self):
        out, err = self.invoke("test", status=1)
        self.assertIn("[PASS] I2C", out)
        self.assertIn("[FAIL] UART", out)
        self.assertIn("RESULT: FAIL", out)
        self.assertEqual(err, "")

    def test_short_write_cannot_pass_with_a_stale_reply(self):
        self.fake.uart_bytes = [b"", self.firmware]
        with patch.object(self.fake, "uart_write", return_value=1):
            report = self.result("test", status=1)
        self.assertIn("1/12", report["results"][1]["detail"])
        self.assertEqual(self.fake.uart_bytes, [self.firmware])

    def test_missing_wakeup_ack_stops_retry(self):
        self.fake.uart_bytes = [b"", self.sleeping, b"", self.firmware]
        report = self.result("test", status=1)
        self.assertFalse(report["results"][1]["passed"])
        self.assertEqual([data[9] for data in self.fake.uart_writes], [0xD7, 0xD4])

    def test_wakeup_rejected_stops_retry(self):
        self.fake.uart_bytes = [b"", self.sleeping, self.sleeping, self.firmware]
        report = self.result("test", status=1)
        self.assertIn("激活失败", report["results"][1]["detail"])
        self.assertEqual(len(self.fake.uart_writes), 2)

    def test_missing_confirmation_is_a_protocol_error(self):
        self.fake.uart_bytes = [b"", bytes.fromhex("EF 01 FF FF FF FF 07 00 02 00 09")]
        report = self.result("test", status=1)
        self.assertIn("缺少确认码", report["results"][1]["detail"])

    def test_custom_command_rejection_fails(self):
        self.fake.uart_bytes = [b"", bytes.fromhex("EF 01 FF FF FF FF 07 00 03 01 00 0B")]
        report = self.result("test", "--fp-command", "0x35", status=1)
        self.assertEqual(report["results"][1]["data"]["response"]["confirmation_code"], 1)

    def test_check_both_paths_before_starting(self):
        report = self.result("test", "--uart-path", "fake:1", status=2)
        self.assertEqual(report["error"]["code"], "WRONG_INTERFACE")
        self.assertEqual(self.fake.opened, [])

    def test_parallel_fixtures_need_explicit_paths(self):
        self.fake.devices.extend([replace(self.fake.devices[0], path="second:0"),
                                  replace(self.fake.devices[1], path="second:1")])
        report = self.result("test", status=2)
        self.assertEqual(report["error"]["code"], "AMBIGUOUS_DEVICE")
        self.assertEqual(self.fake.opened, [])
        self.fake.uart_bytes = [b"", self.firmware]
        self.result("test", "--uart-path", "second:0", "--i2c-path", "second:1")
        self.assertEqual(self.fake.opened, ["second:1", "second:0"])
