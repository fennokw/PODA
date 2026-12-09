"""Fail-closed local neural subprocess network isolation.

macOS retains the original Seatbelt network-denial policy. Linux uses an
OS seccomp filter inherited across exec and by descendants. This denies
external socket creation/use, including Unix sockets, without granting a
network capability or adding a cloud fallback. Not filesystem confinement.
"""
import ctypes
import errno
from functools import lru_cache
from pathlib import Path
import os
import subprocess
import sys

MAC=("/usr/bin/sandbox-exec","-p","(version 1) (allow default) (deny network*)")
BLOCKED=("socket","socketcall","connect","bind","listen","accept","accept4",
         "sendto","sendmsg","sendmmsg","recvfrom","recvmsg","recvmmsg",
         "io_uring_setup","pidfd_getfd","bpf")

def linux_filter():
    if not sys.platform.startswith("linux"):raise RuntimeError("Linux seccomp unavailable")
    lib=ctypes.CDLL("libseccomp.so.2",use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int
    lib.seccomp_release.argtypes=[ctypes.c_void_p];lib.seccomp_release.restype=None
    context=lib.seccomp_init(0x7fff0000)
    if not context:raise RuntimeError("Cannot initialize seccomp")
    try:
        for name in BLOCKED:
            number=lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if number<0:
                if name=="socket":raise RuntimeError("Cannot resolve socket syscall")
                continue
            if lib.seccomp_rule_add(context,0x00050000|errno.EPERM,number,0)!=0:
                raise RuntimeError("Cannot install complete network filter")
        libc=ctypes.CDLL(None,use_errno=True)
        libc.prctl.argtypes=[ctypes.c_int,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong]
        if libc.prctl(38,1,0,0,0)!=0 or lib.seccomp_load(context)!=0:
            raise RuntimeError("Cannot enforce network isolation")
    finally:lib.seccomp_release(context)

def prefix():
    if sys.platform=="darwin" and Path(MAC[0]).is_file():return list(MAC)
    if sys.platform.startswith("linux"):return [sys.executable,str(Path(__file__).resolve()),"--exec"]
    raise ValueError("No supported local network-denied worker")

@lru_cache(maxsize=1)
def available():
    try:
        command=prefix()
        if sys.platform=="darwin":return True
        # Probe actual OS denial after exec, not merely library availability.
        probe=("import socket,sys,errno\n"
               "for family,address in ((socket.AF_INET,('127.0.0.1',1)),(socket.AF_UNIX,'/poda-nonexistent-offline-probe')):\n"
               " try:\n"
               "  s=socket.socket(family,socket.SOCK_STREAM);s.connect(address)\n"
               " except OSError as e:\n"
               "  if e.errno not in (errno.EPERM,errno.EACCES):sys.exit(1)\n"
               " else:sys.exit(1)\n")
        subprocess.run(command+[sys.executable,"-c",probe],stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,check=True,close_fds=True)
        return True
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):return False

def command(args):
    if not available():raise ValueError("Verified network-denied local worker unavailable")
    return prefix()+list(args)

if __name__=="__main__":
    if len(sys.argv)<3 or sys.argv[1]!="--exec":raise SystemExit(2)
    linux_filter()
    os.execv(sys.argv[2],sys.argv[2:])
