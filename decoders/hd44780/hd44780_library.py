##
## This file is part of the libsigrokdecode project.
##
## Copyright (C) 2026 Altynbek Isabekov
##
## This program is free software; you can redistribute it and/or modify
## it under the terms of the GNU General Public License as published by
## the Free Software Foundation; either version 2 of the License, or
## (at your option) any later version.
##
## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.
##
## You should have received a copy of the GNU General Public License
## along with this program; if not, see <http://www.gnu.org/licenses/>.
##

'''
Python binding for the libhd44780 decoder core.
'''

import ctypes
import os
import platform

TEXT_LEN = 256

class Annotation(ctypes.Structure):
    _fields_ = [
        ('ss', ctypes.c_uint64),
        ('es', ctypes.c_uint64),
        ('cls', ctypes.c_int32),
        ('text', (ctypes.c_char * TEXT_LEN) * 3),
    ]

def _library_names():
    system = platform.uname()[0]
    if system == 'Linux':
        return ['libhd44780.so', 'libhd44780.so.0']
    if system == 'Darwin':
        return ['libhd44780.dylib', 'libhd44780.0.dylib']
    return ['hd44780.dll', 'libhd44780-0.dll']

def _load():
    '''Load the library from the search path, else next to this file.'''
    here = os.path.dirname(os.path.abspath(__file__))
    errors = []
    for name in _library_names():
        for path in (name, os.path.join(here, name)):
            try:
                return ctypes.cdll.LoadLibrary(path)
            except OSError as e:
                errors.append(str(e))
    raise OSError('libhd44780 not found: ' + '; '.join(errors))

class Hd44780Library:
    '''One decoder core instance.'''

    PIN_DB4, PIN_DB5, PIN_DB6, PIN_DB7 = 1, 2, 4, 8
    PIN_RS, PIN_RW, PIN_E = 16, 32, 64

    def __init__(self, columns, pairing):
        lib = _load()
        lib.hd44780_new.restype = ctypes.c_void_p
        lib.hd44780_new.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.hd44780_free.restype = None
        lib.hd44780_free.argtypes = [ctypes.c_void_p]
        lib.hd44780_sample.restype = None
        lib.hd44780_sample.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32]
        lib.hd44780_finish.restype = None
        lib.hd44780_finish.argtypes = [ctypes.c_void_p]
        lib.hd44780_get_ann.restype = ctypes.c_int
        lib.hd44780_get_ann.argtypes = [ctypes.c_void_p, ctypes.POINTER(Annotation)]
        self._lib = lib
        self._ann = Annotation()
        self._ctx = lib.hd44780_new(columns, pairing)
        if not self._ctx:
            raise MemoryError('hd44780_new() failed')
        self.sample = lambda n, pins: lib.hd44780_sample(self._ctx, n, pins)

    def __del__(self):
        if getattr(self, '_ctx', None):
            self._lib.hd44780_free(self._ctx)
            self._ctx = None

    def finish(self):
        self._lib.hd44780_finish(self._ctx)

    def annotations(self):
        '''Yield (ss, es, cls, [texts]) for each pending annotation.'''
        a = self._ann
        while self._lib.hd44780_get_ann(self._ctx, ctypes.byref(a)):
            texts = [t.value.decode('latin-1') for t in a.text]
            yield a.ss, a.es, a.cls, texts
