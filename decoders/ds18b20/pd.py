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

FAMILY_CODE = 0x28

# Function commands: (long name, short name).
commands = {
    0x44: ('Convert temperature', 'Convert'),
    0x4e: ('Write scratchpad', 'Write SP'),
    0xbe: ('Read scratchpad', 'Read SP'),
    0x48: ('Copy scratchpad to EEPROM', 'Copy SP'),
    0xb8: ('Recall EEPROM', 'Recall'),
    0xb4: ('Read power supply', 'Power'),
}

# Bits of the temperature register which are undefined at 9/10/11/12 bits.
undefined_bits = (0x7, 0x3, 0x1, 0x0)

class Ann:
    RESET, ROM, COMMAND, DATA, TEMPERATURE, WARNING = range(6)

def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8c if crc & 1 else crc >> 1
    return crc

def signed8(val):
    return val - 256 if val & 0x80 else val

class Decoder(srd.Decoder):
    api_version = 3
    id = 'ds18b20'
    name = 'DS18B20'
    longname = 'Maxim DS18B20'
    desc = '1-Wire programmable resolution digital thermometer.'
    license = 'gplv2+'
    inputs = ['onewire_network']
    outputs = []
    tags = ['IC', 'Sensor']
    annotations = (
        ('reset', 'Reset/presence'),
        ('rom', 'ROM'),
        ('command', 'Function command'),
        ('data', 'Data'),
        ('temperature', 'Temperature'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('transactions', 'Transactions',
            (Ann.RESET, Ann.ROM, Ann.COMMAND, Ann.DATA)),
        ('temperatures', 'Temperatures', (Ann.TEMPERATURE,)),
        ('warnings', 'Warnings', (Ann.WARNING,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.command = None
        self.ignore = False
        self.data = [] # Bytes following the function command: (ss, es, val).

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def putx(self, ann, texts):
        self.put(self.ss, self.es, self.out_ann, [ann, texts])

    def put_temperature(self, resolution):
        # The full resolution is assumed if the config register wasn't read.
        raw = self.data[0][2] | (self.data[1][2] << 8)
        raw &= ~undefined_bits[(resolution or 12) - 9]
        celsius = (raw - 0x10000 if raw & 0x8000 else raw) / 16
        ss, es = self.data[0][0], self.data[1][1]
        self.put(ss, es, self.out_ann, [Ann.TEMPERATURE,
            ['Temperature: %.4f °C' % celsius, '%.4f °C' % celsius,
             '%.1f' % celsius]])
        if raw == 0x0550:
            self.put(ss, es, self.out_ann, [Ann.WARNING,
                ['85 °C is the power-on value, possibly no conversion done',
                 'Power-on value', 'PON']])

    def handle_settings(self, idx, val):
        # Alarm limits and config, same order when reading and writing.
        if idx == 0:
            self.putx(Ann.DATA, ['Alarm high (TH): %d °C' % signed8(val),
                'TH: %d °C' % signed8(val), 'TH'])
        elif idx == 1:
            self.putx(Ann.DATA, ['Alarm low (TL): %d °C' % signed8(val),
                'TL: %d °C' % signed8(val), 'TL'])
        else:
            bits = 9 + ((val >> 5) & 0x3)
            self.putx(Ann.DATA, ['Config: 0x%02x (%d bit resolution)' % \
                (val, bits), 'Config: %d bit' % bits, '%d bit' % bits, 'C'])

    def handle_read_scratchpad(self, idx, val):
        if idx == 0:
            self.putx(Ann.DATA, ['Temperature LSB: 0x%02x' % val,
                'T LSB: 0x%02x' % val, 'TLSB'])
        elif idx == 1:
            self.putx(Ann.DATA, ['Temperature MSB: 0x%02x' % val,
                'T MSB: 0x%02x' % val, 'TMSB'])
        elif idx <= 4:
            self.handle_settings(idx - 2, val)
            if idx == 4:
                self.put_temperature(9 + ((val >> 5) & 0x3))
        elif idx <= 7:
            self.putx(Ann.DATA, ['Reserved: 0x%02x' % val, 'Res', 'R'])
        elif idx == 8:
            crc = crc8([d[2] for d in self.data[:8]])
            if crc == val:
                self.putx(Ann.DATA, ['CRC: 0x%02x (ok)' % val, 'CRC ok', 'CRC'])
            else:
                self.putx(Ann.DATA, ['CRC: 0x%02x (wrong)' % val, 'CRC wrong',
                    'CRC'])
                self.putx(Ann.WARNING, ['Scratchpad CRC mismatch: got 0x%02x, '
                    'expected 0x%02x' % (val, crc), 'CRC mismatch', 'CRC'])
        else:
            self.handle_unexpected(val)

    def handle_unexpected(self, val):
        self.putx(Ann.DATA, ['Data: 0x%02x' % val, '0x%02x' % val])

    def handle_status(self, val, busy, done):
        # The device sends 0 bits while busy, followed by 1 bits.
        self.putx(Ann.DATA, busy if val == 0 else done)

    def handle_data(self, val):
        idx = len(self.data)
        self.data.append((self.ss, self.es, val))
        if self.command == 0xbe:
            self.handle_read_scratchpad(idx, val)
        elif self.command == 0x4e and idx < 3:
            self.handle_settings(idx, val)
        elif self.command == 0x44:
            self.handle_status(val, ['Converting', 'Busy', 'B'],
                ['Conversion done', 'Done', 'D'])
        elif self.command == 0x48:
            self.handle_status(val, ['Copying', 'Busy', 'B'],
                ['Copy done', 'Done', 'D'])
        elif self.command == 0xb8:
            self.handle_status(val, ['Recalling', 'Busy', 'B'],
                ['Recall done', 'Done', 'D'])
        elif self.command == 0xb4 and idx == 0:
            # Parasite powered devices pull the first bit low.
            self.putx(Ann.DATA, ['External power', 'External', 'Ext'] \
                if val & 1 else ['Parasite power', 'Parasite', 'Par'])
        else:
            self.handle_unexpected(val)

    def handle_reset(self, present):
        # The master can stop reading the scratchpad before the config register.
        if self.command == 0xbe and 2 <= len(self.data) < 5:
            self.put_temperature(None)
        self.reset()
        self.putx(Ann.RESET, ['Reset/presence: %s' % \
            ('true' if present else 'false'), 'Reset', 'R'])

    def handle_rom(self, rom):
        rom_bytes = rom.to_bytes(8, 'little')
        text = ':'.join('%02x' % b for b in rom_bytes)
        self.ignore = rom_bytes[0] != FAMILY_CODE
        if self.ignore:
            self.putx(Ann.ROM, ['ROM: %s (not a DS18B20)' % text,
                'Not a DS18B20', 'ROM'])
        else:
            self.putx(Ann.ROM, ['ROM: %s' % text, 'ROM'])
        crc = crc8(rom_bytes[:7])
        if crc != rom_bytes[7]:
            self.putx(Ann.WARNING, ['ROM CRC mismatch: got 0x%02x, expected '
                '0x%02x' % (rom_bytes[7], crc), 'ROM CRC mismatch', 'CRC'])

    def handle_command(self, val):
        self.command = val
        if val in commands:
            name, short = commands[val]
            self.putx(Ann.COMMAND, ['%s (0x%02x)' % (name, val), name, short])
        else:
            self.putx(Ann.COMMAND, ['Unknown command: 0x%02x' % val,
                '0x%02x' % val])
            self.putx(Ann.WARNING, ['Unknown command', 'Unknown'])

    def decode(self, ss, es, data):
        code, val = data
        self.ss, self.es = ss, es

        if code == 'RESET/PRESENCE':
            self.handle_reset(val)
        elif code == 'ROM':
            self.handle_rom(val)
        elif code == 'DATA' and not self.ignore:
            if self.command is None:
                self.handle_command(val)
            else:
                self.handle_data(val)
