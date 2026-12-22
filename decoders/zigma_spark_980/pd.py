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
    BIT, LEADER, STOP, CODE, WARNING = range(5)

NUM_BITS = 8

# Timing values in us.
LEADER_MARK = 4600
LEADER_SPACE = 4400
BIT_MARK = 667
ZERO_SPACE = 460
ONE_SPACE = 1585
TOLERANCE = 0.25
IDLE = 7000 # A longer space ends the transmission.

def matches(us, expected):
    return abs(us - expected) <= expected * TOLERANCE

class Decoder(srd.Decoder):
    api_version = 3
    id = 'zigma_spark_980'
    name = 'Zigma Spark 980'
    longname = 'Zigma Spark 980 IR remote'
    desc = 'Zigma Spark 980 8-bit remote control protocol.'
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
        ('leader', 'Leader'),
        ('stop', 'Stop'),
        ('code', 'Code'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('bits', 'Bits', (Ann.BIT, Ann.LEADER, Ann.STOP)),
        ('codes', 'Codes', (Ann.CODE,)),
        ('warnings', 'Warnings', (Ann.WARNING,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.samplerate = None
        self.bits = None      # Bits of the current frame, None outside of it.
        self.ss_frame = 0
        self.last_code = None # Previous code of this transmission.

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def metadata(self, key, value):
        if key == srd.SRD_CONF_SAMPLERATE:
            self.samplerate = value

    def us(self, samples):
        return samples * 1000000 / self.samplerate

    def putx(self, ss, es, ann, texts):
        self.put(ss, es, self.out_ann, [ann, texts])

    def end_frame(self, es):
        # A frame is only valid if it's followed by a long pulse. This rejects
        # longer messages of protocols with a similar timing.
        if self.bits is None:
            return
        if len(self.bits) == NUM_BITS:
            code = int(''.join(map(str, self.bits)), 2)
            repeat = ' (repeat)' if code == self.last_code else ''
            self.putx(self.ss_frame, es, Ann.CODE,
                ['Code: 0x%02X%s' % (code, repeat), '0x%02X' % code,
                 '%02X' % code])
            self.last_code = code
        else:
            self.warn(es, '%d bits instead of %d' % (len(self.bits), NUM_BITS))
        self.bits = None

    def warn(self, es, reason):
        self.putx(self.ss_frame, es, Ann.WARNING,
            ['Not a Zigma frame: %s' % reason, 'Not Zigma', 'Err'])
        self.bits = None
        self.last_code = None

    def end_transmission(self, ss, es):
        # The transmission ended with the pulse of the last bit. The value of
        # this bit is unknown, since there's no next pulse.
        code = int(''.join(map(str, self.bits)), 2) << 1
        if self.last_code is not None and self.last_code & ~1 == code:
            self.putx(ss, es, Ann.STOP, ['Stop', 'S'])
            self.putx(self.ss_frame, es, Ann.CODE,
                ['Code: 0x%02X (repeat)' % self.last_code,
                 '0x%02X' % self.last_code, '%02X' % self.last_code])
        else:
            self.putx(self.ss_frame, es, Ann.CODE,
                ['Code: 0x%02X or 0x%02X (last bit unknown)' % (code, code | 1),
                 '0x%02X/0x%02X' % (code, code | 1), '%02X/%02X' % \
                 (code, code | 1)])
        self.bits = None

    def handle_pulse(self, ss, rise, es, first, idle):
        # A pulse (ss to rise) and the space after it (rise to es).
        mark, space = self.us(rise - ss), self.us(es - rise)

        if matches(mark, LEADER_MARK) and (idle or matches(space, LEADER_SPACE)):
            self.end_frame(ss)
            if idle:
                self.putx(ss, rise, Ann.STOP, ['Stop', 'S'])
            else:
                self.putx(ss, es, Ann.LEADER, ['Leader', 'L'])
                self.ss_frame, self.bits = ss, []
        elif idle and self.bits is not None and \
                len(self.bits) == NUM_BITS - 1 and matches(mark, BIT_MARK):
            self.end_transmission(ss, rise)
        elif self.bits is not None:
            bit = None
            if matches(mark, BIT_MARK):
                if matches(space, ZERO_SPACE):
                    bit = 0
                elif matches(space, ONE_SPACE):
                    bit = 1
            if len(self.bits) == NUM_BITS:
                self.warn(rise, 'more than %d bits' % NUM_BITS)
            elif bit is None:
                self.warn(rise, 'pulse of %d us, space of %s us' % (mark,
                    '> %d' % IDLE if idle else '%d' % space))
            else:
                self.bits.append(bit)
                self.putx(ss, es, Ann.BIT, ['%d' % bit])
        elif first:
            self.ss_frame = ss
            self.warn(rise, 'starts with a pulse of %d us' % mark)

        if idle:
            self.bits = None
            self.last_code = None

    def decode(self):
        if not self.samplerate:
            raise SamplerateError('Cannot decode without samplerate.')
        mark_start, mark_end = {0: 'f'}, {0: 'r'}
        if self.options['polarity'] == 'active-high':
            mark_start, mark_end = mark_end, mark_start

        idle_samples = int(IDLE * self.samplerate / 1000000)
        self.wait(mark_start)
        # Don't warn if the capture starts within a transmission.
        first = self.samplenum >= idle_samples
        while True:
            ss = self.samplenum
            self.wait(mark_end)
            rise = self.samplenum
            self.wait([mark_start, {'skip': idle_samples}])
            idle = not self.matched[0]
            self.handle_pulse(ss, rise, self.samplenum, first, idle)
            first = idle
            if idle:
                self.wait(mark_start)
