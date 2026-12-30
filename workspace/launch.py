"""Portable entry point. No external engine, account service, or hosted backend."""
import argparse
import os
import socket
import sys
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description="UGN Marketing")
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--lan",action="store_true",help="Explicitly allow access from trusted local Wi-Fi")
    a=p.parse_args()
    root=Path(__file__).resolve().parent
    os.chdir(root)
    os.environ["STUDIO_DATA"]=str(root/"data")
    os.environ["STUDIO_HOST"]="0.0.0.0" if a.lan else "127.0.0.1"
    os.environ["STUDIO_PUBLIC_URL"]=""
    with socket.socket() as sock:
        sock.bind((os.environ["STUDIO_HOST"],0))
        os.environ["STUDIO_PORT"]=str(sock.getsockname()[1])
    sys.argv=["studio","run"]+([] if a.no_browser else ["--open"])
    import studio.__main__
if __name__=="__main__":
    main()
