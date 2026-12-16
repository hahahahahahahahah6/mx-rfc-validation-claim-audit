import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mx_rfc_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        self.assertEqual(claims("We validate the Mexican RFC."), (True, False))
        self.assertEqual(claims("RFC validation is supported."), (True, False))
        self.assertEqual(
            claims("We check the Registro Federal de Contribuyentes."),
            (True, False))
        self.assertEqual(claims("It does not validate RFC numbers."), (False, True))
        self.assertEqual(claims("No RFC checking is performed."), (False, True))
        self.assertEqual(
            claims("Does not validate rfc; verify rfc number."), (True, True))
        self.assertEqual(claims(prose("```\nvalidate rfc\n```")), (False, False))
        self.assertEqual(claims("Unrelated prose."), (False, False))

    def test_evidence(self):
        for source in (
            "import stdnum.mx.rfc\nstdnum.mx.rfc.validate(x)",
            "from stdnum.mx import rfc as card\ncard.is_valid(x)",
            "from stdnum.mx.rfc import validate as check\ncheck(x)",
            "from custom import is_valid_rfc\nis_valid_rfc(x)",
            "obj.check_mexican_tax_number(x)",
        ):
            self.assertTrue(evidence(source), source)
        for source in (
            "from stdnum.mx.rfc import validate\nvalidate = other\nvalidate(x)",
            "from stdnum.mx import rfc\nrfc = other\nrfc.validate(x)",
            "def validate(x): pass\nvalidate(x)",
            "broken !",
        ):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text("We validate RFC numbers.\n")
            (root / "tests").mkdir()
            (root / "tests/test_sample.py").write_text(
                "from stdnum.mx.rfc import validate\nvalidate(x)\n")
            self.assertEqual(audit(root)["findings"][0]["severity"], "MEDIUM")
            cmd = [sys.executable, "-m", "mx_rfc_validation_claim_audit",
                   "audit", temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))

            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True,
                                      capture_output=True)

            finding = "documented-mx-rfc-validation-claim-false"
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--fail-on", finding).returncode, 1)
            self.assertEqual(run("--ignore", finding).returncode, 0)
            self.assertEqual(
                json.loads(run("--json", "--verbose").stdout)["findings"][0]["id"],
                finding)
            (root / "app.py").write_text(
                "from stdnum.mx.rfc import is_valid\nis_valid(x)\n")
            (root / "README.md").write_text("It does not validate RFC.\n")
            self.assertEqual(audit(root)["findings"][0]["id"],
                             "documented-no-mx-rfc-validation-claim-false")
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--bad").returncode, 1)
            self.assertEqual(run(str(root / "missing")).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)["findings"])
        self.assertEqual(
            claims(prose((ROOT / "README.md").read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "mx_rfc_validation_claim_audit", "--version"],
            env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "0.1.0"))


@unittest.skipUnless(importlib.util.find_spec("stdnum"),
                     "python-stdnum not installed")
class LiveFacts(unittest.TestCase):
    def test_rfc(self):
        from stdnum.mx import rfc
        from stdnum.exceptions import (
            InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength)
        for name in ("validate", "is_valid", "compact", "format",
                     "calc_check_digit"):
            self.assertTrue(callable(getattr(rfc, name)), name)
        for name in ("split", "mask", "info", "checksum"):
            self.assertFalse(hasattr(rfc, name), name)
        self.assertEqual(rfc.validate("GODE 561231 GR8"), "GODE561231GR8")
        self.assertEqual(rfc.validate("gode561231gr8"), "GODE561231GR8")
        self.assertEqual(rfc.validate("MAB-930714-8T4"), "MAB9307148T4")
        self.assertEqual(rfc.validate("COMG600703"), "COMG600703")
        self.assertEqual(rfc.validate("XAXX010101000"), "XAXX010101000")
        self.assertEqual(rfc.validate("GODE561231GR9"), "GODE561231GR9")
        self.assertEqual(rfc.compact("GODE-561231-GR8"), "GODE561231GR8")
        self.assertEqual(rfc.format("GODE561231GR8"), "GODE 561231 GR8")
        self.assertEqual(rfc.format("MAB9307148T4"), "MAB 930714 8T4")
        self.assertEqual(rfc.calc_check_digit("GODE561231GR"), "8")
        self.assertTrue(rfc.is_valid("GODE561231GR8"))
        with self.assertRaises(InvalidChecksum):
            rfc.validate("VACE460910SX6", validate_check_digits=True)
        cases = (
            (InvalidLength, ("", "GODE561231GR88")),
            (InvalidFormat, ("123456789012",)),
            (InvalidComponent, ("GODE561332GR8",)),
        )
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    rfc.validate(value)
                self.assertFalse(rfc.is_valid(value))


if __name__ == "__main__":
    unittest.main()
