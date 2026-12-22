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
This decoder stacks on top of the 'onewire_network' PD and decodes the
Maxim DS18B20 1-Wire digital thermometer protocol.

It decodes all function commands, the scratchpad contents (temperature, alarm
limits, resolution), and verifies the ROM and scratchpad CRCs. Transactions
addressed to devices of another family are ignored.

Limitations of the 'onewire_network' PD, which only outputs whole bytes:

 - The single status bit following 'Read power supply' is only decoded if the
   master reads at least 8 bits.
 - After a 'Skip ROM' command the addressed device is unknown, and assumed to
   be a DS18B20.

Details:
https://datasheets.maximintegrated.com/en/ds/DS18B20.pdf
'''

from .pd import Decoder
