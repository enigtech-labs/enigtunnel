"""all four mapping types."""

import unittest
from pathlib import Path

from support import EXAMPLE, load_runner

st = load_runner()

MIXED = """
tunnel home {
    host ssh.example.invalid;
    port 22;
    user tunnel-user;

    reverse         127.0.0.1:7322 127.0.0.1:22;
    forward         127.0.0.1:8080 127.0.0.1:80;
    dynamic-reverse 127.0.0.1:1080;
    dynamic-forward 127.0.0.1:1081;
    reverse         *:7323 localhost:23;
    forward         [::1]:8081 [2001:db8::1]:443;
    dynamic-forward *:1082;
}
"""


def tunnel(body):
    text = f"tunnel t {{ host h; port 22; user u; {body} }}"
    return st.select_tunnel(st.parse_config(text), "t")


class MappingSyntax(unittest.TestCase):
    """Nginx-style syntax, four types, mixed/repeated directives, endpoint counts."""

    def test_mixed_and_repeated_types_in_one_block(self):
        t = st.select_tunnel(st.parse_config(MIXED), "home")
        self.assertEqual([m.kind for m in t.mappings], [
            "reverse", "forward", "dynamic-reverse", "dynamic-forward",
            "reverse", "forward", "dynamic-forward",
        ])
        self.assertIsNone(t.mappings[2].dest)
        self.assertEqual(str(t.mappings[1].dest), "127.0.0.1:80")

    def test_example_configuration_shows_all_four_types(self):
        text = EXAMPLE.read_text(encoding="utf-8")
        kinds = {m.kind for b in st.parse_config(text) for m in st.select_tunnel([b], b.name).mappings}
        self.assertEqual(kinds, {"reverse", "forward", "dynamic-reverse", "dynamic-forward"})

    def test_incorrect_endpoint_counts(self):
        for body in ("forward 127.0.0.1:8080;", "forward h:1 h:2 h:3;",
                     "dynamic-reverse 127.0.0.1:1080 h:22;", "dynamic-forward;",
                     "dynamic-forward 127.0.0.1:1081 h:1;"):
            with self.subTest(body=body):
                with self.assertRaises(st.ConfigError):
                    tunnel(body)

    def test_invalid_endpoints_for_new_types(self):
        for body in ("forward 127.0.0.1:8080 *:80;", "forward h:0 h:80;", "dynamic-forward -D:1;",
                     "dynamic-reverse [fe80::1%eth0]:1080;", "dynamic-forward 127.0.0.1;"):
            with self.subTest(body=body):
                with self.assertRaises(st.ConfigError):
                    tunnel(body)

    def test_duplicate_listeners_are_per_side(self):
        # Same address/port on opposite sides is allowed: one remote, one local.
        tunnel("reverse 127.0.0.1:9000 h:1; forward 127.0.0.1:9000 h:2;")
        tunnel("dynamic-reverse 127.0.0.1:9001; dynamic-forward 127.0.0.1:9001;")
        for body in ("forward 127.0.0.1:9000 h:1; dynamic-forward 127.0.0.1:9000;",
                     "reverse 127.0.0.1:9000 h:1; dynamic-reverse 127.0.0.1:9000;",
                     "forward [::1]:9000 h:1; forward [0:0::1]:9000 h:2;"):
            with self.subTest(body=body):
                with self.assertRaises(st.ConfigError):
                    tunnel(body)

    def test_unknown_mapping_type_still_rejected(self):
        with self.assertRaises(st.ConfigError):
            tunnel("tunnel-forward h:1 h:2;")


class SshArguments(unittest.TestCase):
    """generated ssh operands and local/remote endpoint direction."""

    def setUp(self):
        self.argv = st.build_ssh_argv(st.select_tunnel(st.parse_config(MIXED), "home"), Path("/etc/enigtunnel"))

    def pairs(self):
        return [(a, b) for a, b in zip(self.argv, self.argv[1:]) if a in ("-R", "-L", "-D")]

    def test_flag_and_operand_per_type_in_configuration_order(self):
        self.assertEqual(self.pairs(), [
            ("-R", "127.0.0.1:7322:127.0.0.1:22"),   # reverse: remote listener -> local destination
            ("-L", "127.0.0.1:8080:127.0.0.1:80"),   # forward: local listener -> remote destination
            ("-R", "127.0.0.1:1080"),                # dynamic-reverse: remote SOCKS listener
            ("-D", "127.0.0.1:1081"),                # dynamic-forward: local SOCKS listener
            ("-R", "*:7323:localhost:23"),
            ("-L", "[::1]:8081:[2001:db8::1]:443"),
            ("-D", "*:1082"),
        ])

    def test_host_remains_last_after_terminator(self):
        self.assertEqual(self.argv[-2:], ["--", "ssh.example.invalid"])


if __name__ == "__main__":
    unittest.main()
