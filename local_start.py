"""Configure and launch BambuScribe on loopback from start.sh."""
import getpass
import ipaddress
import json
import os
from pathlib import Path
import sys
import tempfile


def configure(path):
    print("Settings are stored unencrypted in config.json, readable by your user account.")
    try:
        ip = ipaddress.IPv4Address(input("Printer IP address: ").strip())
    except ValueError:
        sys.exit("Invalid IPv4 address.")
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_reserved:
        sys.exit("Use the printer's private LAN address.")
    code = getpass.getpass("LAN access code (hidden): ").strip()
    sn = input("Printer serial number: ").strip()
    if not code or not sn.isalnum():
        sys.exit("Missing code or invalid serial number. Run again.")
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as tmp:
        json.dump(dict(PRINTER_IP=str(ip), ACCESS_CODE=code, SERIAL_NUMBER=sn), tmp)
    os.replace(tmp.name, path)


def main():
    os.umask(0o077)
    path = Path("config.json")
    print("Keep the pen removed. Use LAN Only and Developer Mode on a trusted network.")
    if not path.exists() or "--configure" in sys.argv:
        configure(path)
    path.chmod(0o600)
    from app import app
    print("Open http://127.0.0.1:5050 in your browser. Ctrl+C stops the server.")
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)


if __name__ == "__main__":
    main()
