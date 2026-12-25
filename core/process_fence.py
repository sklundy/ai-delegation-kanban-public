# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:54:43-05:00 | REVISION R000060
"""Kernel lock + direct-owned local process-group termination.
Never signal a recorded PID alone, an unrelated process or shared server.
A group that survives or cannot be proven absent stays unreconciled.
"""
try:
    import fcntl
except ImportError:
    fcntl=None
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import time
from broker import Refusal,ident,require

def _start(pid):
    r=subprocess.run(["/bin/ps","-o","lstart=","-p",str(pid)],
        capture_output=True,text=True,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},timeout=1)
    value=r.stdout.strip()
    require(r.returncode==0 and value,"process start identity unavailable")
    return value

class KernelLease:
    def __init__(self,path):
        self.path=Path(path);self.fd=None
    def acquire(self,generation):
        require(fcntl is not None and os.name=='posix','verified POSIX lease adapter required')
        ident(generation)
        require(self.fd is None,"already locked")
        fd=os.open(self.path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            s=os.fstat(fd)
            require(stat.S_ISREG(s.st_mode) and stat.S_IMODE(s.st_mode)&0o077==0,"lock file not private")
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise Refusal("another supervisor holds the kernel lock")
            # Stale metadata is informational only. Never read or signal a PID
            # found in the old file. Actual lock acquisition precedes rewrite.
            meta={"generation":generation,"pid":os.getpid(),"start":_start(os.getpid())}
            raw=json.dumps(meta,separators=(",",":")).encode()
            os.ftruncate(fd,0);os.lseek(fd,0,os.SEEK_SET);os.write(fd,raw);os.fsync(fd)
            self.fd=fd
            return meta
        except BaseException:
            os.close(fd);raise
    def release(self):
        if self.fd is not None:
            fcntl.flock(self.fd,fcntl.LOCK_UN);os.close(self.fd);self.fd=None

def identify_owned(proc):
    """Actual direct child Popen handle plus new-session group and start token."""
    require(os.name=="posix","verified POSIX process identity adapter required")
    require(isinstance(proc,subprocess.Popen) and proc.poll() is None,"direct child not running")
    pgid=os.getpgid(proc.pid)
    require(pgid==proc.pid and pgid!=os.getpgrp(),"not a dedicated owned process group")
    return {"pid":proc.pid,"pgid":pgid,"start":_start(proc.pid)}

def _group_absent(group):
    try:os.killpg(group,0);return False
    except ProcessLookupError:return True
    except PermissionError:return False

def stop_owned_group(proc,identity,seconds=.8):
    """Kill only a currently verified direct child group. No bare PID call.
    If the leader is already dead and the group remains, don't signal unknown
    members. Failed absence verification means uncertain effects, not success.
    """
    require(isinstance(proc,subprocess.Popen),"direct child handle required")
    if not isinstance(identity,dict) or identity.get("pid")!=proc.pid or identity.get("pgid")!=proc.pid:
        # Without an exact group identity the direct child can be killed but
        # no group claim is allowed. Popen is our own direct handle.
        if proc.poll() is None:proc.kill();proc.wait(timeout=.5)
        return False
    pgid=identity["pgid"]
    if pgid==os.getpgrp():return False
    if proc.poll() is None:
        try:
            if identify_owned(proc)!=identity:return False
            # Signal once while the owned leader identity is current. Killing
            # the group hard preserves the no-late-effect boundary; downstream
            # reconciliation must still handle partial/remote side effects.
            os.killpg(pgid,signal.SIGKILL)
        except (ProcessLookupError,PermissionError,Refusal):return False
    deadline=time.monotonic()+seconds
    try:proc.wait(timeout=seconds)
    except subprocess.TimeoutExpired:return False
    while time.monotonic()<deadline:
        if _group_absent(pgid):return True
        time.sleep(.015)
    return _group_absent(pgid)
# TIMESTAMP END 2026-12-24T12:54:43-05:00 | REVISION R000060
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
