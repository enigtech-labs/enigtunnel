"""configuration parsing and validation."""

import unittest

from support import TWO_SERVERS, load_runner

st = load_runner()


def block(body, name="home"):
    return f"tunnel {name} {{\n    host ssh.example.invalid;\n    port 22;\n    user tunnel;\n{body}\n}}\n"


class ParseMultipleServers(unittest.TestCase):
    def test_selects_each_named_server_with_its_reverse_mappings(self):
        blocks = st.parse_config(TWO_SERVERS)
        alpha = st.select_tunnel(blocks, "alpha")
        self.assertEqual((alpha.host, alpha.port, alpha.user), ("alpha.example", 22, "operator"))
        self.assertEqual(len(alpha.mappings), 2)
        self.assertEqual(alpha.mappings[0].kind, "reverse")
        self.assertEqual(str(alpha.mappings[0].listen), "localhost:8322")
        self.assertEqual(str(alpha.mappings[0].dest), "localhost:22")
        beta = st.select_tunnel(blocks, "beta")
        self.assertEqual((beta.host, beta.port), ("beta.example", 2222))
        self.assertEqual(str(beta.mappings[0].listen), "[::1]:9000")
        self.assertEqual(str(beta.mappings[0].dest), "[2001:db8::5]:443")

    def test_comments_and_free_whitespace_are_accepted(self):
        text = "tunnel a{host h;port 22;user u;reverse 1.2.3.4:1 h:2;} # trailing\n"
        self.assertEqual(st.select_tunnel(st.parse_config(text), "a").mappings[0].listen.port, 1)

    def test_wildcard_remote_listener_is_allowed(self):
        t = st.select_tunnel(st.parse_config(block("reverse *:7322 127.0.0.1:22;")), "home")
        self.assertEqual(str(t.mappings[0].listen), "*:7322")


class StructuralFailuresBlockAllStarts(unittest.TestCase):
    def assertStructural(self, text):
        with self.assertRaises(st.ConfigError):
            st.parse_config(text)

    def test_empty_or_missing_configuration_has_no_tunnels(self):
        with self.assertRaises(st.ConfigError):
            st.select_tunnel(st.parse_config(""), "home")

    def test_unbalanced_braces(self):
        self.assertStructural("tunnel a { host h; port 22; user u; reverse h:1 h:2;\n")

    def test_missing_semicolon(self):
        self.assertStructural("tunnel a { host h }\n")

    def test_top_level_directive(self):
        self.assertStructural("include /etc/other;\n" + block("reverse h:1 h:2;"))

    def test_nested_block(self):
        self.assertStructural("tunnel a { host h; inner { port 22; } }\n")

    def test_duplicate_tunnel_names(self):
        self.assertStructural(block("reverse h:1 h:2;") + block("reverse h:3 h:4;"))


class SelectedBlockValidation(unittest.TestCase):
    def assertInvalid(self, body, name="home"):
        blocks = st.parse_config(block(body, name) if body is not None else "")
        with self.assertRaises(st.ConfigError):
            st.select_tunnel(blocks, name)

    def test_unknown_server_name(self):
        with self.assertRaises(st.ConfigError):
            st.select_tunnel(st.parse_config(TWO_SERVERS), "absent")

    def test_requires_at_least_one_mapping(self):
        self.assertInvalid("")

    def test_duplicate_connection_settings(self):
        self.assertInvalid("    port 2222;\n    reverse h:1 h:2;")
        self.assertInvalid("    user other;\n    reverse h:1 h:2;")
        self.assertInvalid("    host other;\n    reverse h:1 h:2;")

    def test_missing_connection_settings(self):
        text = "tunnel home { host h; user u; reverse h:1 h:2; }"
        with self.assertRaises(st.ConfigError):
            st.select_tunnel(st.parse_config(text), "home")

    def test_unknown_directive(self):
        self.assertInvalid("    proxycommand h:1;\n    reverse h:1 h:2;")

    def test_invalid_endpoints(self):
        for endpoint in (
            "h:0", "h:65536", "h:port", "h", ":22", "h:", "-oProxyCommand=x:1",
            "bad_host:1", "a..b:1", "-a.b:1", "a-.b:1", "999.1.1.1:1",
            "::1:22", "[::1:22", "[fe80::1%eth0]:22", "[1.2.3.4]:22",
            "'h':22", "h:22;x", "h\x01:22",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertInvalid(f"    reverse {endpoint} localhost:22;")

    def test_wildcard_destination_is_rejected(self):
        self.assertInvalid("    reverse 127.0.0.1:7322 *:22;")

    def test_reverse_endpoint_count(self):
        self.assertInvalid("    reverse 127.0.0.1:7322;")
        self.assertInvalid("    reverse 127.0.0.1:7322 h:22 h:23;")

    def test_invalid_connection_values(self):
        defaults = {"host": "h", "port": "22", "user": "u"}
        for key, value in (("host", "-oProxyCommand=x"), ("host", "*"), ("host", "[::1]"),
                           ("port", "0"), ("port", "70000"), ("port", "22a"), ("user", "-l"),
                           ("user", "a b"), ("user", ".x"), ("user", "a'b")):
            settings = dict(defaults, **{key: value})
            text = "tunnel home {{ host {host}; port {port}; user {user}; reverse h:1 h:2; }}".format(**settings)
            with self.subTest(key=key, value=value):
                try:
                    blocks = st.parse_config(text)
                except st.ConfigError:
                    continue
                with self.assertRaises(st.ConfigError):
                    st.select_tunnel(blocks, "home")

    def test_duplicate_listener_on_same_side(self):
        self.assertInvalid("    reverse 127.0.0.1:7322 h:22;\n    reverse 127.0.0.1:7322 h:23;")

    def test_invalid_instance_name(self):
        for name in ("Home", "-home", "home-", "ho_me", "", "a" * 300):
            with self.subTest(name=name):
                with self.assertRaises(st.ConfigError):
                    st.select_tunnel(st.parse_config(block("reverse h:1 h:2;")), name)


class SelectedBlockIsolation(unittest.TestCase):
    def test_invalid_unrelated_block_does_not_block_valid_server(self):
        text = TWO_SERVERS + block("reverse not-an-endpoint;", "broken")
        blocks = st.parse_config(text)
        self.assertEqual(st.select_tunnel(blocks, "alpha").host, "alpha.example")
        with self.assertRaises(st.ConfigError):
            st.select_tunnel(blocks, "broken")


if __name__ == "__main__":
    unittest.main()
