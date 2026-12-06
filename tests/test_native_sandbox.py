"""macOS-only behavior check: the native worker's sandbox rejects networking."""
import errno
import socket
import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform!="darwin",reason="macOS sandbox-exec only")
def test_native_worker_profile_cannot_connect_to_local_listener():
    from poda_app.computer_use import SANDBOX,SANDBOX_PROFILE
    # Local-only synthetic listener. Do not contact the internet in this test.
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1",0))
        listener.listen()
        port=listener.getsockname()[1]
        code="""import errno,socket,sys
try:
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
        s.settimeout(2)
        s.connect(("127.0.0.1",int(sys.argv[1])))
except OSError as exc:
    if exc.errno not in (errno.EACCES,errno.EPERM):
        raise
    print("blocked")
else:
    raise SystemExit("sandbox permitted a network connection")
"""
        child=subprocess.run([str(SANDBOX),"-p",SANDBOX_PROFILE,sys.executable,"-c",code,str(port)],
                             capture_output=True,text=True,timeout=15)
        assert child.returncode==0,child.stderr
        assert child.stdout.strip()=="blocked"
