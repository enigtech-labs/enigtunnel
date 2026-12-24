"""independent instances and fail-closed restart policy."""

import unittest

from support import UNIT, CredentialDir, TWO_SERVERS, load_runner

st = load_runner()


def unit_lines():
    return UNIT.read_text(encoding="utf-8").splitlines()


class RestartPolicy(unittest.TestCase):
    def test_each_server_is_a_separately_supervised_instance(self):
        lines = unit_lines()
        self.assertIn("Restart=on-failure", lines)
        self.assertIn("RestartPreventExitStatus=2", lines)
        self.assertIn("RestartSec=30", lines)
        self.assertIn("Type=simple", lines)
        self.assertIn("WantedBy=multi-user.target", lines)


class RunnerIsolation(unittest.TestCase):
    def setUp(self):
        self.broken = TWO_SERVERS + "tunnel broken { host h; port 22; user u; reverse nope; }\n"
        self.creds = CredentialDir(self.broken)
        self.addCleanup(self.creds.cleanup)

    def run_instance(self, *argv):
        calls = []
        code = st.run(list(argv), self.creds.path, self.creds.ids, calls.append)
        return code, calls

    def test_instance_execs_one_ssh_for_its_own_server_only(self):
        code, calls = self.run_instance("alpha")
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        argv = calls[0]
        self.assertEqual(argv[-2:], ["--", "alpha.example"])
        self.assertNotIn("beta.example", argv)
        self.assertEqual(argv.count("-R"), 2)
        self.assertEqual(argv[argv.index("-p") + 1], "22")
        self.assertEqual(argv[argv.index("-l") + 1], "operator")
        self.assertIn("-N", argv)
        self.assertIn("-T", argv)

    def test_reverse_operands_are_built_from_validated_fields(self):
        _, calls = self.run_instance("beta")
        argv = calls[0]
        self.assertEqual(argv[argv.index("-R") + 1], "[::1]:9000:[2001:db8::5]:443")
        self.assertEqual(argv[argv.index("-p") + 1], "2222")

    def test_invalid_selected_server_exits_2_without_ssh(self):
        for argv in (["broken"], ["absent"], ["Bad"], [], ["alpha", "beta"]):
            with self.subTest(argv=argv):
                code, calls = self.run_instance(*argv)
                self.assertEqual(code, 2)
                self.assertEqual(calls, [])

    def test_structural_error_blocks_new_starts(self):
        self.creds.write("config", TWO_SERVERS + "tunnel x {\n", 0o640)
        code, calls = self.run_instance("alpha")
        self.assertEqual((code, calls), (2, []))


if __name__ == "__main__":
    unittest.main()
