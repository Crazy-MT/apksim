"""Check Android static mutexes using the actual Linux ELF symbol resolver."""
import ctypes as c
import errno
import platform
import signal
import unittest

loader = c.CDLL("/opt/apksim/work/runtime/libelfloader.so")
lookup = loader.bionic_lookup
lookup.argtypes = [c.c_char_p]
lookup.restype = c.c_void_p


def mutex(op):
    address = lookup(("pthread_mutex_" + op).encode())
    if not address:
        raise RuntimeError(op)
    return c.CFUNCTYPE(c.c_int, c.c_void_p)(address)


class BionicTest(unittest.TestCase):
    def test_static_mutex(self):
        lock, attempt, unlock, destroy = map(mutex, ("lock", "trylock", "unlock", "destroy"))
        for offset in (0, 4):
            for kind in range(3):
                with self.subTest(offset=offset, kind=kind):
                    buf = (c.c_uint64 * 6)()
                    ptr = c.addressof(buf) + offset
                    c.c_uint32.from_address(ptr).value = kind << 14
                    self.assertEqual(attempt(ptr), 0)
                    if kind == 2:
                        self.assertEqual(lock(ptr), errno.EDEADLK)
                    elif kind == 1:
                        self.assertEqual(attempt(ptr), 0)
                        self.assertEqual(unlock(ptr), 0)
                    else:
                        self.assertEqual(attempt(ptr), errno.EBUSY)
                    self.assertEqual(unlock(ptr), 0)
                    self.assertEqual(destroy(ptr), 0)

    @unittest.skipUnless(platform.machine() == "x86_64", "x86_64 global")
    def test_guard(self):
        address = lookup(b"__stack_chk_guard")
        self.assertTrue(address)
        self.assertEqual(address, lookup(b"__stack_chk_guard"))
        self.assertNotEqual(c.c_size_t.from_address(address).value, 0)


if __name__ == "__main__":
    signal.alarm(10)
    unittest.main()
