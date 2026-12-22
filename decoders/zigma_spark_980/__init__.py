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
Decoder for the infrared remote control of the Zigma Spark 980.

The protocol was determined from a capture, its official name (if any) is
unknown. All times are IR on/off times as output by a TSOP1738 receiver:

 - Leader: 4.60ms on, 4.40ms off
 - 8 data bits: 0.67ms on, followed by 0.46ms off (0) or 1.58ms off (1)

The bits have the same timing as NEC, but the frames don't: NEC has a 9ms
leader, 32 bits including an inverted copy of the command, and a special
repeat frame. The 'ir_nec' decoder can't decode this signal.

While a button is held the frame is repeated without a gap. The transmission
ends with either a final 4.60ms pulse, or the pulse of the last data bit. In
the latter case the value of that bit is unknown, as it's determined by the
following space. It's assumed to be a repeat if the other 7 bits match the
previous frame.

The bit order is unknown, codes are shown with the first bit as the MSB.
'''

from .pd import Decoder
