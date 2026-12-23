"""File encryption tests: python -m unittest discover tests"""

import io
import os
import tempfile
import unittest
from pathlib import Path

from fsm_cipher import file_mode as fm

KEY = bytes(range(16))


def _enc(data: bytes, **kw) -> bytes:
    out = io.BytesIO()
    fm.encrypt_stream(io.BytesIO(data), out, **kw)
    return out.getvalue()


def _dec(data: bytes, **kw) -> bytes:
    out = io.BytesIO()
    fm.decrypt_stream(io.BytesIO(data), out, **kw)
    return out.getvalue()


class TestFileMode(unittest.TestCase):
    def test_roundtrip_lengths(self):
        """Empty data, an incomplete block, exactly one block, several chunks."""
        for n in (0, 1, 15, 16, 17, 100, fm.CHUNK - 1, fm.CHUNK, fm.CHUNK + 5):
            data = os.urandom(n)
            ct = _enc(data, key=KEY)
            self.assertEqual(_dec(ct, key=KEY), data, n)

    def test_roundtrip_ecb(self):
        for n in (0, 15, 16, 17, fm.CHUNK + 5):
            data = os.urandom(n)
            out = io.BytesIO()
            ct = _enc(data, key=KEY, mode="ecb")
            self.assertEqual(fm.decrypt_stream(io.BytesIO(ct), out, key=KEY), "ecb")
            self.assertEqual(out.getvalue(), data, n)

    def test_ecb_matches_block_cipher(self):
        """ECB: each block is encrypted independently; identical blocks give identical ciphertext."""
        from fsm_cipher import FSMCipher
        block = bytes(range(16))
        ct = _enc(block * 3, key=KEY, mode="ecb")
        body = ct[7:-fm.TAG_LEN]  # MAGIC, VERSION, MODE, KDF
        expected = FSMCipher(KEY).encrypt_block(block)
        self.assertEqual(body[:48], expected * 3)
        self.assertEqual(body[48:], FSMCipher(KEY).encrypt_block(bytes([16]) * 16))

    def test_cbc_hides_repeats(self):
        ct = _enc(bytes(16) * 3, key=KEY)
        body = ct[7 + 16:-fm.TAG_LEN]
        self.assertEqual(len({body[i:i + 16] for i in range(0, 48, 16)}), 3)

    def test_header(self):
        """The header contains the current format version; blocks are encrypted with FSMCipher."""
        from fsm_cipher import FSMCipher
        block = bytes(range(16))
        ct = _enc(block, key=KEY, mode="ecb")
        self.assertEqual(ct[4], fm.VERSION)
        self.assertEqual(ct[7:23], FSMCipher(KEY).encrypt_block(block))

    def test_unknown_version(self):
        ct = bytearray(_enc(b"abc", key=KEY))
        ct[4] = fm.VERSION + 1
        with self.assertRaises(fm.FileFormatError):
            _dec(bytes(ct), key=KEY)

    def test_password(self):
        data = os.urandom(50)
        ct = _enc(data, password="secret")
        self.assertEqual(_dec(ct, password="secret"), data)
        with self.assertRaises(fm.AuthenticationError):
            _dec(ct, password="other")

    def test_wrong_key_and_tamper(self):
        ct = bytearray(_enc(b"hello world" * 10, key=KEY))
        with self.assertRaises(fm.AuthenticationError):
            _dec(bytes(ct), key=bytes(16))
        ct[30] ^= 1
        with self.assertRaises(fm.AuthenticationError):
            _dec(bytes(ct), key=KEY)

    def test_random_iv(self):
        self.assertNotEqual(_enc(b"x" * 32, key=KEY), _enc(b"x" * 32, key=KEY))

    def test_not_fsm_file(self):
        with self.assertRaises(fm.FileFormatError):
            _dec(b"%PDF-1.7 something", key=KEY)

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            src, enc, dec = Path(d, "a.bin"), Path(d, "a.bin.fsm"), Path(d, "b.bin")
            src.write_bytes(os.urandom(1000))
            fm.encrypt_file(src, enc, key=KEY)
            fm.decrypt_file(enc, dec, key=KEY)
            self.assertEqual(dec.read_bytes(), src.read_bytes())
            # on error, no output file is created
            bad = Path(d, "bad.bin")
            with self.assertRaises(fm.AuthenticationError):
                fm.decrypt_file(enc, bad, key=bytes(16))
            self.assertFalse(bad.exists())
            self.assertFalse(Path(d, "bad.bin.part").exists())


if __name__ == "__main__":
    unittest.main()
