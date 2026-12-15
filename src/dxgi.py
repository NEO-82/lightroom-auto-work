"""DXGI adapter order is the DirectML EP device_id order, unlike CIM."""

import ctypes as c
import os
import uuid


def adapters():
    if os.name != "nt":
        return {}

    class Desc(c.Structure):
        _fields_ = [
            ("name", c.c_wchar * 128),
            ("vendor", c.c_uint),
            ("device", c.c_uint),
            ("sub", c.c_uint),
            ("rev", c.c_uint),
            ("dedicated", c.c_size_t),
            ("system", c.c_size_t),
            ("shared", c.c_size_t),
            ("luid", c.c_uint64),
            ("flags", c.c_uint),
        ]

    def call(ptr, index, *args):
        table = c.cast(ptr, c.POINTER(c.POINTER(c.c_void_p))).contents
        fn = c.WINFUNCTYPE(c.c_long, c.c_void_p, *[type(a) for a in args])(table[index])
        return fn(ptr, *args)

    factory = c.c_void_p()
    iid = uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
    if c.WinDLL("dxgi").CreateDXGIFactory1(iid, c.byref(factory)) != 0:
        return {}
    devices = {}
    try:
        for i in range(32):
            dev = c.c_void_p()
            if call(factory, 12, c.c_uint(i), c.pointer(dev)) != 0:
                break
            try:
                desc = Desc()
                if call(dev, 10, c.pointer(desc)) == 0 and not desc.flags & 2:
                    devices[i] = (desc.name, desc.dedicated / 1024**3)
            finally:
                call(dev, 2)
    finally:
        call(factory, 2)
    return devices
