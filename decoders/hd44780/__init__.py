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
This decoder handles the Hitachi HD44780 character LCD controller (and its
compatibles, e.g. KS0066, ST7066) in 4-bit mode: DB4..DB7, E, RS and an
optional RW line.

The bus is read in the middle of each E pulse. Nibbles are grouped into
bytes by the gaps between E pulses (short inside a byte, long between
bytes), which also finds the single nibbles of the initialization sequence.
Instructions and data are decoded, and the bytes are replayed through a
model of the display RAM to show the content of a 2-line display.

The decoding is done by the C library libhd44780 (hd44780/ in the
libsigrokdecode source tree), this Python module only passes the pin
changes to it.
'''

from .pd import Decoder
