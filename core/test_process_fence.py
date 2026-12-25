# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import os
# TIMESTAMP START 2026-12-24T12:54:43-05:00 | REVISION R000060
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from broker import Refusal
from process_fence import KernelLease,identify_owned,stop_owned_group

@unittest.skipUnless(os.name=='posix','native Windows adapter not yet verified')
class ProcessSafety(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.lock=pathlib.Path(self.temp.name)/"supervisor.lock"
    def tearDown(self):self.temp.cleanup()
    def test_kernel_lock_exclusive_and_stale_metadata(self):
        unrelated=subprocess.Popen([sys.executable,"-I","-B","-c","import time;time.sleep(30)"],start_new_session=True)
        try:
            self.lock.write_text(json.dumps({"pid":unrelated.pid,"generation":"STALE"}));self.lock.chmod(0o600)
            one=KernelLease(self.lock);two=KernelLease(self.lock)
            one.acquire("GEN1")
            try:
                with self.assertRaises(Refusal):two.acquire("GEN2")
                self.assertIsNone(unrelated.poll())
            finally:one.release()
            two.acquire("GEN2");two.release()
            self.assertIsNone(unrelated.poll())
        finally:unrelated.terminate();unrelated.wait(timeout=1)
    def test_actual_group_child_killed_unrelated_untouched(self):
        child_code="import subprocess,sys,time,os,json; p=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(30)']);print(json.dumps({'child':p.pid,'group':os.getpgid(p.pid)}),flush=True); time.sleep(30)"
        proc=subprocess.Popen([sys.executable,"-I","-B","-c",child_code],stdout=subprocess.PIPE,text=True,start_new_session=True)
        other=subprocess.Popen([sys.executable,"-I","-B","-c","import time;time.sleep(30)"],start_new_session=True)
        try:
            data=json.loads(proc.stdout.readline())
            identity=identify_owned(proc)
            self.assertEqual(data["group"],identity["pgid"])
            start=time.monotonic()
            self.assertTrue(stop_owned_group(proc,identity))
            self.assertLess(time.monotonic()-start,1.0)
            self.assertIsNotNone(proc.poll());self.assertIsNone(other.poll())
            with self.assertRaises(ProcessLookupError):os.kill(data["child"],0)
        finally:
            if proc.poll() is None:proc.kill();proc.wait(timeout=1)
            proc.stdout.close()
            other.terminate();other.wait(timeout=1)
    def test_kernel_lock_survives_controller_loss_without_pid_guess(self):
        code="import fcntl,os,sys,time;fd=os.open(sys.argv[1],os.O_CREAT|os.O_RDWR,0o600);fcntl.flock(fd,fcntl.LOCK_EX);print('ready',flush=True);time.sleep(30)"
        proc=subprocess.Popen([sys.executable,"-I","-B","-c",code,str(self.lock)],stdout=subprocess.PIPE,text=True,start_new_session=True)
        lease=KernelLease(self.lock)
        try:
            self.assertEqual(proc.stdout.readline().strip(),"ready")
            with self.assertRaises(Refusal):lease.acquire("GEN1")
            identity=identify_owned(proc)
            self.assertTrue(stop_owned_group(proc,identity))
            lease.acquire("GEN2");lease.release()
        finally:
            if proc.poll() is None:proc.kill();proc.wait(timeout=1)
            proc.stdout.close()
    def test_wrong_start_token_does_not_signal(self):
        proc=subprocess.Popen([sys.executable,"-I","-B","-c","import time;time.sleep(30)"],start_new_session=True)
        try:
            ident=identify_owned(proc);wrong=dict(ident,start="wrong")
            self.assertFalse(stop_owned_group(proc,wrong));self.assertIsNone(proc.poll())
            self.assertTrue(stop_owned_group(proc,ident))
        finally:
            if proc.poll() is None:proc.kill();proc.wait(timeout=1)

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T12:54:43-05:00 | REVISION R000060
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
