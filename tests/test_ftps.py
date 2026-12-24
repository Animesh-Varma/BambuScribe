"""FTPS regression tests without network access or printer credentials."""
import ftplib
import ssl
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from backend.ftps import printer_connection


class UploadTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.control = MagicMock(spec=ssl.SSLSocket)
        self.data = MagicMock(spec=ssl.SSLSocket)
        self.data.__enter__.return_value = self.data
        self.context = stack.enter_context(patch("ssl.create_default_context")).return_value
        self.context.wrap_socket.side_effect = [self.control, self.data]
        stack.enter_context(patch("socket.create_connection"))
        stack.enter_context(patch("ftplib.FTP.makepasv", return_value=("localhost", 1234)))
        self.commands = stack.enter_context(patch("ftplib.FTP.putcmd"))

    def upload(self, final):
        self.control.makefile.return_value.readline.side_effect = [
            "220 ready", "331 password", "230 ok", "200 ok", "200 ok",
            "200 binary", "150 ready", final
        ]
        progress = []
        content = bytes(range(256)) * 90
        with printer_connection("localhost", "dummy") as ftp:
            ftp.upload("test.txt", content, progress.append)
        self.assertEqual(b"".join(progress), content)
        self.assertEqual(b"".join(c.args[0] for c in self.data.sendall.call_args_list), content)
        self.assertEqual([c.args[0] for c in self.commands.call_args_list],
                         ["USER bblp", "PASS dummy", "PBSZ 0", "PROT P", "TYPE I", "STOR /test.txt"])

    def test_tls12(self):
        self.resume_session(ssl.TLSVersion.TLSv1_2)

    def test_tls13(self):
        self.resume_session(ssl.TLSVersion.TLSv1_3)

    def resume_session(self, version):
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with tempfile.TemporaryDirectory() as tmp:
            pem = tmp + "/test.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                            "-nodes", "-subj", "/CN=localhost", "-keyout", pem,
                            "-out", pem], check=True, stderr=subprocess.PIPE)
            server.load_cert_chain(pem)
        client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client.check_hostname = False
        client.verify_mode = ssl.CERT_NONE

        def handshake(session=None):
            incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
            peer_in, peer_out = ssl.MemoryBIO(), ssl.MemoryBIO()
            local = client.wrap_bio(incoming, outgoing, server_hostname="localhost", session=session)
            peer = server.wrap_bio(peer_in, peer_out, server_side=True)
            for _ in range(12):
                for endpoint in (local, peer):
                    try:
                        endpoint.do_handshake()
                    except ssl.SSLWantReadError:
                        pass
                peer_in.write(outgoing.read())
                incoming.write(peer_out.read())
                if local.version() and peer.version():
                    peer.write(b"ok")
                    incoming.write(peer_out.read())
                    self.assertEqual(local.read(), b"ok")
                    return local, peer
            self.fail("TLS handshake incomplete")

        client.maximum_version = version
        control, _ = handshake()
        self.control.session = control.session
        self.upload("226 stored")
        session = self.context.wrap_socket.call_args.kwargs["session"]
        data, peer = handshake(session)
        self.assertTrue(data.session_reused and peer.session_reused)

    def list_to_eof(self, final, reason="SHUTDOWN_WHILE_IN_INIT"):
        self.control.makefile.return_value.readline.side_effect = [
            "220 ready", "331 password", "230 ok", "200 ok", "200 ok",
            "150 ready", final
        ]
        self.data.recv.side_effect = [b"test.txt\r\n", b""]
        error = ssl.SSLError()
        error.reason = reason
        self.data.unwrap.side_effect = error
        with printer_connection("localhost", "dummy") as ftp:
            with ftp.transfer("LIST /") as data:
                while data.recv(8192):
                    pass

    def test_unclean_list_eof_with_confirmation(self):
        self.list_to_eof("226 listing complete")
        self.assertEqual(self.data.recv.call_count, 2)
        self.data.unwrap.assert_called_once()

    def test_unclean_list_eof_with_rejection(self):
        with self.assertRaises(ftplib.error_temp):
            self.list_to_eof("426 transfer aborted")

    def test_other_list_shutdown_errors_propagate(self):
        with self.assertRaises(ssl.SSLError):
            self.list_to_eof("226 listing complete", "UNEXPECTED_MESSAGE")

    def test_missing_close_notify(self):
        self.data.unwrap.side_effect = ssl.SSLEOFError()
        self.upload("226 stored")

    def test_shutdown_timeout_with_confirmation(self):
        self.data.unwrap.side_effect = TimeoutError("The read operation timed out")
        self.upload("226 stored")
        self.data.settimeout.assert_called_once_with(1.0)
        self.data.__exit__.assert_called_once()
        self.control.settimeout.assert_not_called()

    def test_shutdown_timeout_with_rejection(self):
        self.data.unwrap.side_effect = TimeoutError()
        with self.assertRaises(ftplib.error_temp):
            self.upload("426 transfer aborted")

    def test_send_timeout_is_fatal(self):
        self.data.sendall.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.upload("226 stored")
        self.data.unwrap.assert_not_called()

    def test_control_timeout_is_fatal(self):
        self.data.unwrap.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.upload(TimeoutError())

    def test_rejected_after_last_block(self):
        with self.assertRaises(ftplib.error_perm):
            self.upload("552 disk full")

    def test_unconfirmed(self):
        with self.assertRaises(EOFError):
            self.upload("")
