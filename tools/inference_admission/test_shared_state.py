"""Native shared protocol tests; fake runtime and temporary state only."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from admission import Admission, Completion, Result
from shared_state import SharedState, CONTRACT, RECOVERY, contract_bytes, identity
from test_admission import Fake, DIGEST, REQUEST


class SharedNativeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.root = self.parent / "coordination"
        self.root.mkdir()
        self.deployment = "a"*32
        self.contract = self.root / CONTRACT
        self.contract.write_bytes(contract_bytes(self.deployment))
        self.binding = self.fingerprint(self.root)
        self.state = self.open()
        self.runtime = Fake()
        self.admission = Admission(self.state, self.runtime, DIGEST, lambda: 100)

    def fingerprint(self, root):
        material = contract_bytes(self.deployment) + repr((identity(root),
            identity(root / CONTRACT, directory=False))).encode("ascii")
        return hashlib.sha256(material).hexdigest()

    def open(self):
        return SharedState(self.root, self.deployment, self.binding)

    def test_success(self):
        self.assertEqual(self.admission.run(REQUEST), Result("accepted","completed"))
        self.assertFalse(self.state.lock.exists())
        self.assertFalse((self.root/RECOVERY).exists())
        self.assertEqual(self.runtime.calls,1)

    def test_mismatched_binding(self):
        with self.assertRaises(ValueError):
            SharedState(self.root,self.deployment,"0"*64)
        with self.assertRaises(ValueError):
            SharedState(self.root,"b"*32,self.binding)

    def test_copied_contract(self):
        other = self.parent/"other"
        other.mkdir()
        (other/CONTRACT).write_bytes(self.contract.read_bytes())
        with self.assertRaises(ValueError):
            SharedState(other,self.deployment,self.binding)

    def test_contract_change(self):
        self.contract.write_bytes(contract_bytes("b"*32))
        self.assertEqual(self.admission.run(REQUEST),Result("denied","state_unavailable"))
        self.assertEqual(self.runtime.calls,0)

    def test_busy_preserved(self):
        self.state.lock.mkdir()
        self.assertEqual(self.admission.run(REQUEST),Result("denied","busy"))
        self.assertTrue(self.state.lock.exists())
        self.assertEqual(self.runtime.calls,0)

    def test_pause(self):
        (self.root/"PAUSE").touch()
        self.assertEqual(self.admission.run(REQUEST),Result("denied","paused"))
        self.assertFalse(self.state.lock.exists())

    def test_recovery_without_lock(self):
        (self.root/RECOVERY).mkdir()
        self.assertEqual(self.admission.run(REQUEST),Result("recovery_required","recovery_latched"))
        self.assertFalse(self.state.lock.exists())

    def test_uncertain_completion_durable(self):
        self.runtime.during=lambda:Completion(True,False)
        self.assertEqual(self.admission.run(REQUEST),Result("recovery_required","completion_unverified"))
        self.assertTrue(self.state.lock.exists())
        self.assertTrue((self.root/RECOVERY).exists())
        other=Admission(self.open(),Fake(),DIGEST,lambda:100)
        self.assertEqual(other.run(REQUEST),Result("recovery_required","recovery_latched"))

    def test_recovery_during_observation(self):
        self.runtime.before=lambda:(self.root/RECOVERY).mkdir()
        result=self.admission.run(REQUEST)
        self.assertEqual(result.outcome,"recovery_required")
        self.assertEqual(self.runtime.calls,0)
        self.assertTrue(self.state.lock.exists())

    def test_interruption_durable(self):
        def interrupted():
            raise KeyboardInterrupt()
        self.runtime.during=interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.admission.run(REQUEST)
        self.assertTrue(self.state.lock.exists())
        self.assertTrue((self.root/RECOVERY).exists())

    def test_missing_lock_durable(self):
        def missing():
            self.state.lock.rmdir()
            return Completion(True,True)
        self.runtime.during=missing
        self.assertEqual(self.admission.run(REQUEST),Result("recovery_required","lock_cleanup_unverified"))
        self.assertTrue((self.root/RECOVERY).exists())

    def test_no_data_root_required(self):
        self.assertEqual(set(p.name for p in self.parent.iterdir()),{"coordination"})
        self.assertEqual(self.admission.run(REQUEST),Result("accepted","completed"))
        self.assertEqual(set(p.name for p in self.parent.iterdir()),{"coordination"})


if __name__=="__main__":
    unittest.main()
