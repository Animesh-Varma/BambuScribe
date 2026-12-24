"""Implicit FTPS for the printer. Run with python -m backend.ftps to check the SD card."""
import ftplib
import io
import socket
import ssl
from contextlib import contextmanager


class ImplicitFTP_TLS(ftplib.FTP_TLS):
    def connect(self, host, port=990):
        self.host, self.port = host, port
        with socket.create_connection((host, port), self.timeout) as raw:
            self.af = raw.family
            self.sock = self.context.wrap_socket(raw, server_hostname=host)
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd, rest=None):
        # Start with plain FTP's passive socket so TLS is applied exactly once.
        if not self._prot_p:
            raise RuntimeError("FTPS data protection required")
        raw, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        with raw:
            data = self.context.wrap_socket(
                raw, server_hostname=self.host, session=self.sock.session
            )
        return data, size

    @contextmanager
    def transfer(self, cmd):
        with self.transfercmd(cmd) as data:
            yield data
            # Some printers wait for TCP EOF instead of replying to close_notify.
            # Bound only TLS shutdown, then close before reading the FTP reply.
            data.settimeout(1.0)
            try:
                data.unwrap()
            except (TimeoutError, ssl.SSLEOFError, ConnectionResetError, BrokenPipeError):
                pass
            except ssl.SSLError as exc:
                # LIST can reach EOF without close_notify before unwrap().
                # Only tolerate this shutdown error for the listing diagnostic.
                if cmd.split()[0] != "LIST" or getattr(exc, "reason", None) != "SHUTDOWN_WHILE_IN_INIT":
                    raise
        response = self.voidresp()
        if response[:3] not in ("226", "250"):
            raise ftplib.error_reply(response)

    def upload(self, filename, content, callback):
        self.voidcmd("TYPE I")
        with self.transfer(f"STOR /{filename}") as data:
            source = io.BytesIO(content)
            while block := source.read(8192):
                data.sendall(block)
                callback(block)


@contextmanager
def printer_connection(host, code):
    # Keep the existing LAN printer's self-signed certificate handling.
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ftp = ImplicitFTP_TLS(context=ctx, timeout=30)
    try:
        ftp.connect(host)
        ftp.login("bblp", code)
        ftp.prot_p()
        yield ftp
    finally:
        ftp.close()


if __name__ == "__main__":
    import argparse
    import uuid
    from backend.config import ACCESS_CODE, PRINTER_IP

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-upload", action="store_true",
                        help="Upload and delete a temporary text file instead of listing the SD card")
    args = parser.parse_args()
    print("Testing implicit FTPS on port 990, login and PROT P...")
    with printer_connection(PRINTER_IP, ACCESS_CODE) as ftp:
        print(f"Login OK ({ftp.sock.version()}).")
        if args.test_upload:
            name = f"bambuscribe_test_{uuid.uuid4().hex}.txt"
            print(f"Testing upload of /{name}")
            ftp.upload(name, b"BambuScribe FTPS diagnostic\n" * 512, lambda block: None)
            print("Upload confirmed. Removing test file.")
            ftp.delete("/" + name)
            print("Test file removed.")
        else:
            with ftp.transfer("LIST /") as data:
                print(f"Data TLS session reused: {data.session_reused}")
                while data.recv(8192):
                    pass
            print("SD listing confirmed. No files changed.")
