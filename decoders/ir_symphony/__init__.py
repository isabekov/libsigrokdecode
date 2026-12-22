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
Symphony is a 12-bit infrared protocol without a start pulse, used by the
remote controls of many fans and air coolers (e.g. Symphony, SilverCrest,
Westinghouse, Blyss) and by the SamHop SM5021 encoder chip.

Each bit takes 1.65ms, and starts with IR on:

 - 1: 1.25ms on, 0.40ms off
 - 0: 0.40ms on, 1.25ms off

The bits are sent MSB first, and the frame is repeated while a button is held.
IR receivers change the pulse widths somewhat, which is tolerated.

Details:
https://github.com/crankyoldgit/IRremoteESP8266/blob/master/src/ir_Symphony.cpp
'''

from .pd import Decoder
