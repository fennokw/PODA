"""POST an exact-size ZIP64 archive containing conversation JSON to a disposable local PODA."""
import argparse
from contextlib import closing
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

import httpx

SPACE = b" " * (1024 * 1024)


class ArchiveBody:
    """Replay a real ZIP without a second ten-gigabyte file on the client."""
    def __init__(self, padding):
        self.parts = []
        self.size = 0
        with zipfile.ZipFile(self, "w", compression=zipfile.ZIP_STORED) as archive:
            with archive.open("conversations.json", "w", force_zip64=True) as member:
                member.write(b"[")
                while padding >= len(SPACE):
                    member.write(SPACE)
                    padding -= len(SPACE)
                member.write(SPACE[:padding])
                member.write(json.dumps({"uuid":"scale","name":"Size qualification","chat_messages":[
                    {"uuid":"one","sender":"human","text":"Verified ten gigabyte Brain import."}]}).encode()+b"]")

    def write(self, data):
        if data is SPACE:
            if self.parts and isinstance(self.parts[-1], int):
                self.parts[-1] += 1
            else:
                self.parts.append(1)
        elif data:
            self.parts.append(data)
        self.size += len(data)
        return len(data)

    def flush(self):
        pass

    def __iter__(self):
        for part in self.parts:
            if isinstance(part,int):
                for _ in range(part):
                    yield SPACE
            else:
                yield part


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bytes",type=int,default=10_000_000_000)
    args=parser.parse_args()
    padding=args.bytes-1024
    provisional=ArchiveBody(padding)
    body=ArchiveBody(padding+args.bytes-provisional.size)
    assert body.size==args.bytes
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        address="http://127.0.0.1:"+str(listener.getsockname()[1])
        os.environ.update(PODA_DATA_DIR=tmp,PODA_BACKUP_DIR=tmp+"/backups",PODA_DB_ENCRYPTION="required",
                          PODA_DB_KEY_HEX=os.urandom(32).hex(),PODA_PORT=str(listener.getsockname()[1]))
        server=subprocess.Popen([sys.executable,"-m","uvicorn","poda_app.main:app","--fd",str(listener.fileno())],
                                cwd=root,pass_fds=(listener.fileno(),))
        try:
            with httpx.Client(base_url=address,timeout=2400,trust_env=False) as client:
                for _ in range(200):
                    try:
                        client.get("/").raise_for_status()
                        break
                    except httpx.TransportError:
                        if server.poll() is not None:raise
                        time.sleep(.1)
                started=time.monotonic()
                response=client.post("/imports/llm-export?filename=scale.zip&apply_profile=false",
                                     headers={"Content-Length":str(body.size),"Content-Type":"application/zip"},
                                     content=iter(body))
                response.raise_for_status()
                assert response.json()["messages"]==1
                stream=client.get("/brain/streams").json()["streams"][0]["session_id"]
                event=client.get("/brain/timeline",params={"session_id":stream}).json()["events"][0]
                assert event["content"]=="Verified ten gigabyte Brain import."
                sys.path.insert(0,str(root))
                from poda_app.runtime.db import connect
                with closing(connect()) as db:
                    assert db.execute("SELECT count(*) FROM memory_nodes WHERE source_message_id=?",(event["id"],)).fetchone()[0]==1
                    assert db.execute("SELECT count(*) FROM action_receipts").fetchone()[0]==0
                print(json.dumps({"bytes":body.size,"elapsed_s":round(time.monotonic()-started,2),
                                  "timeline":True,"graph":True,"receipts":0}),flush=True)
        finally:
            server.terminate()
            server.wait(timeout=30)


if __name__=="__main__":
    main()
