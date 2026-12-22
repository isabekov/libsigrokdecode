##
## This file is part of the libsigrokdecode project.
##
## Copyright (C) 2019 Benedikt Otto <benedikt_o@web.de>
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
from .lists import *

class SamplerateError(Exception):
    pass

class Decoder(srd.Decoder):
    api_version = 3
    id = 'ir_rc6'
    name = 'IR RC-6'
    longname = 'IR RC-6'
    desc = 'RC-6 infrared remote control protocol.'
    license = 'gplv2+'
    inputs = ['logic']
    outputs = []
    tags = ['IR']
    channels = (
        {'id': 'ir', 'name': 'IR', 'desc': 'IR data line'},
    )
    options = (
        {'id': 'polarity', 'desc': 'Polarity', 'default': 'auto',
            'values': ('auto', 'active-low', 'active-high')},
    )
    annotations = (
        ('bit', 'Bit'),
        ('sync', 'Sync'),
        ('startbit', 'Startbit'),
        ('field', 'Field'),
        ('togglebit', 'Togglebit'),
        ('address', 'Address'),
        ('command', 'Command'),
        ('code', 'Code'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('bits', 'Bits', (0,)),
        ('fields', 'Fields', (1, 2, 3, 4, 5, 6)),
        ('codes', 'Codes', (7,)),
        ('warnings', 'Warnings', (8,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.samplerate = None
        self.edges, self.deltas, self.bits = [], [], []
        self.state = 'IDLE'
        self.mode = 0
        self.synced = False

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def metadata(self, key, value):
        if key == srd.SRD_CONF_SAMPLERATE:
            self.samplerate = value
            # One bit: 0.889ms (one half low, one half high).
            self.halfbit = int((self.samplerate * 0.000889) / 2.0)

    def putb(self, bit, data):
        self.put(bit[0], bit[1], self.out_ann, data)

    def putbits(self, bit1, bit2, data):
        self.put(bit1[0], bit2[1], self.out_ann, data)

    def putx(self, ss, es, data):
        self.put(ss, es, self.out_ann, data)

    def putwarn(self, bit1, bit2, texts):
        self.putbits(bit1, bit2, [8, texts])

    def value(self, first, last):
        # Value of a range of bits (last is exclusive), MSB first.
        value = 0
        for bit in self.bits[first:last]:
            value = (value << 1) | bit[3]
        return value

    def handle_bit(self):
        if len(self.bits) != 6:
            return
        # The sync and start bits have to be 1.
        if self.bits[0][3] != 1 or self.bits[1][3] != 1:
            self.putwarn(self.bits[0], self.bits[1],
                ['Invalid start bit, check the polarity', 'Invalid start', 'Err'])
            self.synced = False
            return
        self.putb(self.bits[0], [1, ['Synchronisation', 'Sync']])
        self.putb(self.bits[1], [2, ['Startbit', 'Start']])
        self.mode = self.value(2, 5)
        self.putbits(self.bits[2], self.bits[4], [3, ['Mode: %d' % self.mode,
            'M: %d' % self.mode, 'M']])
        self.putb(self.bits[5], [4, ['Toggle: %d' % self.bits[5][3],
            'T: %d' % self.bits[5][3], 'T']])

    def putfield(self, first, last, ann, name):
        # Show a range of bits in hexadecimal, and return its value.
        value = self.value(first, last)
        text = '0x%0*X' % ((last - first + 3) // 4, value)
        self.putbits(self.bits[first], self.bits[last - 1],
            [ann, ['%s: %s' % (name, text), text]])
        return value

    def putcode(self, code, names=None):
        # Show the code of the whole message, and what it means (if known).
        texts = [code]
        if names:
            texts = ['%s (%s)' % (names[0], code), names[0], names[1], code]
        self.putbits(self.bits[0], self.bits[-1], [7, texts])

    def handle_package(self):
        num_bits = len(self.bits)

        if self.mode == 0 and num_bits == 22: # Mode 0 standard
            address = self.putfield(6, 14, 5, 'Address')
            cmd = self.putfield(14, 22, 6, 'Command')
            names = None
            if address in system:
                sys, sys_short = system[address]
                name, short = command[address].get(cmd,
                    ['Unknown command', 'Unknown'])
                names = ['%s: %s' % (sys, name), '%s %s' % (sys_short, short)]
            self.putcode('0x%04X' % ((address << 8) | cmd), names)

        elif self.mode == 6 and num_bits > 14 and self.bits[6][3] == 0:
            # Mode 6A, short customer code.
            self.putfield(6, 14, 5, 'Address')
            self.putfield(14, num_bits, 6, 'Data')
            self.putcode('0x%0*X' % ((num_bits - 6 + 3) // 4,
                self.value(6, num_bits)))

        elif self.mode == 6 and num_bits > 22 and self.bits[6][3] == 1:
            # Mode 6A, long customer code.
            address = self.putfield(6, 22, 5, 'Address')
            data = self.putfield(22, num_bits, 6, 'Data')
            code, names = self.value(6, num_bits), None
            if address == MCE_CUSTOMER and num_bits == 38:
                # The first data bit is another toggle bit.
                code &= ~0x8000
                if (data >> 8) & 0x7f == MCE_DEVICE and \
                        data & 0xff in mce_command:
                    name, short = mce_command[data & 0xff]
                    names = ['MCE: %s' % name, 'MCE %s' % short]
            self.putcode('0x%0*X' % ((num_bits - 6 + 3) // 4, code), names)

        elif num_bits > 6 and self.mode not in (0, 6):
            # Other modes aren't documented, only show the data.
            self.putfield(6, num_bits, 6, 'Data')
            self.putcode('0x%0*X' % ((num_bits - 6 + 3) // 4,
                self.value(6, num_bits)))

        else:
            self.putwarn(self.bits[0], self.bits[-1],
                ['Unexpected message length: %d bits' % num_bits,
                 'Unexpected length', 'Err'])

    def check_leader(self):
        # Warn (once per burst) if a pulse after a long gap isn't a leader, to
        # tell other protocols from a missing signal.
        if self.synced or self.deltas[-2:] == [6, 2]:
            return
        if len(self.edges) > 3:
            gap = self.deltas[-3]
        else:
            gap = self.edges[-3] / self.halfbit
        if gap >= 20:
            us = [(self.edges[i] - self.edges[i - 1]) * 1000000 /
                self.samplerate for i in (-2, -1)]
            self.putx(self.edges[-3], self.edges[-1], [8,
                ['Not RC-6: starts with %d/%d us instead of 2667/889 us' %
                    tuple(us), 'Not RC-6', 'Err']])

    def decode(self):
        if not self.samplerate:
            raise SamplerateError('Cannot decode without samplerate.')
        value = 0
        num_edges = -1
        num_bits = 0 # Number of bits handled so far.
        self.invert = False

        while True:
            conditions = [{0: 'e'}]
            if self.state == 'DATA':
                conditions.append({'skip': self.halfbit * 6})
            (self.ir,) = self.wait(conditions)

            timeout = len(conditions) == 2 and self.matched[1]
            if timeout:
                self.state = 'IDLE'

            self.edges.append(self.samplenum)
            if len(self.edges) < 2:
                continue

            delta = (self.edges[-1] - self.edges[-2]) / self.halfbit
            delta = int(delta + 0.5)
            self.deltas.append(delta)

            if len(self.deltas) < 2:
                continue

            self.check_leader()

            if self.deltas[-2:] == [6, 2]:
                self.state = 'SYNC'
                self.synced = True
                num_edges = 0
                num_bits = 0
                self.bits = []

                if self.options['polarity'] == 'auto':
                    value = 1
                else:
                    value = self.ir if self.options['polarity'] == 'active-high' else 1 - self.ir

                self.bits.append((self.edges[-3], self.edges[-1], 8, value))
                self.invert = self.ir == 0
                self.putb(self.bits[-1], [0, ['%d' % value]]) # Add bit.

            if self.synced and (num_edges % 2) == 0: # Only count every second edge.
                if self.deltas[-2] in [1, 2, 3] and self.deltas[-1] in [1, 2, 3, 6]:
                    self.state = 'DATA'
                    if self.deltas[-2] != self.deltas[-1]:
                        # Insert border between 2 bits.
                        self.edges.insert(-1, self.edges[-2] + self.deltas[-2] * self.halfbit)
                        total = self.deltas[-1]
                        self.deltas[-1] = self.deltas[-2]
                        self.deltas.append(total - self.deltas[-1])

                        self.bits.append((self.edges[-4], self.edges[-2], self.deltas[-2] * 2, value))

                        num_edges += 1
                    else:
                        self.bits.append((self.edges[-3], self.edges[-1], self.deltas[-1] * 2, value))

                    self.putb(self.bits[-1], [0, ['%d' % value]]) # Add bit.

            if self.synced:
                if len(self.bits) != num_bits:
                    self.handle_bit()
                num_bits = len(self.bits)
                if self.synced and timeout:
                    self.handle_package()
                    self.synced = False

            if self.options['polarity'] == 'auto':
                value = self.ir if self.invert else 1 - self.ir
            else:
                value = self.ir if self.options['polarity'] == 'active-low' else 1 - self.ir

            num_edges += 1
