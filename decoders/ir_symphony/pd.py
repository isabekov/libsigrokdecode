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

class SamplerateError(Exception):
    pass

class Ann:
    BIT, CODE, WARNING = range(3)

NUM_BITS = 12

# Timing values in us.
BIT_TIME = 1650
BIT_TIME_MIN = 1250
BIT_TIME_MAX = 2050
MARK_MIN = 200
MARK_MAX = 1700
MARK_THRESHOLD = 850 # Longer marks (IR on) are 1 bits.
FRAME_GAP = 3500     # A longer space (IR off) ends the frame.
REPEAT_GAP = 50000   # Same code after a shorter space is a repeat.

class Decoder(srd.Decoder):
    api_version = 3
    id = 'ir_symphony'
    name = 'IR Symphony'
    longname = 'IR Symphony'
    desc = 'Symphony (SM5021) 12-bit fan remote control protocol.'
    license = 'gplv2+'
    inputs = ['logic']
    outputs = []
    tags = ['IR']
    channels = (
        {'id': 'ir', 'name': 'IR', 'desc': 'IR data line'},
    )
    options = (
        {'id': 'polarity', 'desc': 'Polarity', 'default': 'active-low',
            'values': ('active-low', 'active-high')},
    )
    annotations = (
        ('bit', 'Bit'),
        ('code', 'Code'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('bits', 'Bits', (Ann.BIT,)),
        ('codes', 'Codes', (Ann.CODE,)),
        ('warnings', 'Warnings', (Ann.WARNING,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.samplerate = None
        self.marks = []       # The first marks of the frame: (start, end).
        self.count = 0        # Number of marks in the frame.
        self.last_code = None
        self.last_end = 0

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def metadata(self, key, value):
        if key == srd.SRD_CONF_SAMPLERATE:
            self.samplerate = value

    def samples(self, us):
        return int(us * self.samplerate / 1000000)

    def us(self, samples):
        return samples * 1000000 / self.samplerate

    def putx(self, ss, es, ann, texts):
        self.put(ss, es, self.out_ann, [ann, texts])

    def frame_error(self):
        # Return why this isn't a valid frame, or None if it is.
        if self.count != NUM_BITS:
            return '%d pulses instead of %d' % (self.count, NUM_BITS)
        for i, (ss, es) in enumerate(self.marks):
            if not MARK_MIN <= self.us(es - ss) <= MARK_MAX:
                return 'pulse %d is %d us' % (i + 1, self.us(es - ss))
            if i + 1 < NUM_BITS:
                bit_time = self.us(self.marks[i + 1][0] - ss)
                if not BIT_TIME_MIN <= bit_time <= BIT_TIME_MAX:
                    return 'bit %d takes %d us' % (i + 1, bit_time)
        return None

    def handle_frame(self, end):
        ss = self.marks[0][0]
        error = self.frame_error()
        if error:
            self.putx(ss, end, Ann.WARNING,
                ['Not a Symphony frame: %s' % error, 'Not Symphony', 'Err'])
            self.last_code = None
            self.last_end = end
            return

        # The last bit has no following pulse, it ends after the nominal time.
        borders = [mark[0] for mark in self.marks]
        borders.append(max(borders[-1] + self.samples(BIT_TIME), end))
        code = 0
        for i, (mark_ss, mark_es) in enumerate(self.marks):
            bit = int(self.us(mark_es - mark_ss) > MARK_THRESHOLD)
            code = (code << 1) | bit
            self.putx(borders[i], borders[i + 1], Ann.BIT, ['%d' % bit])

        repeat = code == self.last_code and \
            self.us(ss - self.last_end) < REPEAT_GAP
        self.putx(ss, borders[-1], Ann.CODE,
            ['Code: 0x%03X%s' % (code, ' (repeat)' if repeat else ''),
             '0x%03X' % code, '%03X' % code])
        self.last_code = code
        self.last_end = end

    def decode(self):
        if not self.samplerate:
            raise SamplerateError('Cannot decode without samplerate.')
        mark_start, mark_end = {0: 'f'}, {0: 'r'}
        if self.options['polarity'] == 'active-high':
            mark_start, mark_end = mark_end, mark_start

        gap = self.samples(FRAME_GAP)
        synced = False # Ignore everything before the first gap.
        end = 0
        while True:
            # Wait for the next pulse, or for the end of the frame.
            self.wait([mark_start, {'skip': max(end + gap - self.samplenum, 1)}])
            if not self.matched[0]:
                if synced and self.count:
                    self.handle_frame(end)
                self.marks, self.count = [], 0
                synced = True
                self.wait(mark_start)
            ss = self.samplenum
            self.wait(mark_end)
            end = self.samplenum
            self.count += 1
            if self.count <= NUM_BITS:
                self.marks.append((ss, end))
