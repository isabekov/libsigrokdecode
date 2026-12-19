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

import sigrokdecode as srd
from .hd44780_library import Hd44780Library

class LibraryError(Exception):
    pass

# Channel indices, in the order of 'channels' + 'optional_channels'.
DB4, DB5, DB6, DB7, E, RS, RW = range(7)

PAIRINGS = {'auto': 0, 'even': 1, 'odd': 2}

class Decoder(srd.Decoder):
    api_version = 3
    id = 'hd44780'
    name = 'HD44780'
    longname = 'Hitachi HD44780 (4-bit)'
    desc = 'Character LCD controller, 4-bit parallel interface.'
    license = 'gplv2+'
    inputs = ['logic']
    outputs = []
    tags = ['Display']
    channels = (
        {'id': 'db4', 'name': 'DB4', 'desc': 'Data bit 4'},
        {'id': 'db5', 'name': 'DB5', 'desc': 'Data bit 5'},
        {'id': 'db6', 'name': 'DB6', 'desc': 'Data bit 6'},
        {'id': 'db7', 'name': 'DB7', 'desc': 'Data bit 7'},
        {'id': 'e', 'name': 'E', 'desc': 'Enable (data latched on falling edge)'},
        {'id': 'rs', 'name': 'RS', 'desc': 'Register select (0 = instruction, 1 = data)'},
    )
    optional_channels = (
        {'id': 'rw', 'name': 'RW', 'desc': 'Read/write (0 = write); write if not connected'},
    )
    options = (
        {'id': 'columns', 'desc': 'Display columns', 'default': 16,
            'values': (8, 16, 20, 24, 40)},
        {'id': 'pairing', 'desc': 'Nibble pairing', 'default': 'auto',
            'values': ('auto', 'even', 'odd')},
    )
    annotations = (
        ('nibble', 'Nibble'),
        ('instruction', 'Instruction'),
        ('data', 'Data write'),
        ('read', 'Read'),
        ('init', '8-bit mode init nibble'),
        ('line1', 'Display line 1'),
        ('line2', 'Display line 2'),
        ('text', 'Display text'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('nibbles', 'Nibbles', (0,)),
        ('bytes', 'Instructions/data', (1, 2, 3, 4)),
        ('line1s', 'Line 1', (5,)),
        ('line2s', 'Line 2', (6,)),
        ('texts', 'Text', (7,)),
        ('warnings', 'Warnings', (8,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.lib = None

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def flush(self):
        for ss, es, cls, texts in self.lib.annotations():
            self.put(ss, es, self.out_ann, [cls, texts])

    def decode(self):
        try:
            self.lib = Hd44780Library(self.options['columns'],
                PAIRINGS[self.options['pairing']])
        except OSError as e:
            raise LibraryError(str(e))
        has_rw = self.has_channel(RW)
        chans = [DB4, DB5, DB6, DB7, E, RS] + ([RW] if has_rw else [])
        bits = [1, 2, 4, 8, 64, 16, 32]
        conds = [{c: 'e'} for c in chans]
        sample = self.lib.sample

        pins = self.wait()
        try:
            while True:
                v = 0
                for c in chans:
                    if pins[c]:
                        v |= bits[c]
                sample(self.samplenum, v)
                if v & 64 == 0:
                    # E low: annotations of the last pulse are ready.
                    self.flush()
                pins = self.wait(conds)
        except EOFError:
            self.lib.finish()
            self.flush()
            raise
