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


# Mode 0 addresses and commands: Philips consumer electronics. Only commands
# which are common to several remote controls are listed.
digits = {i: [str(i), str(i)] for i in range(10)}

cursor = {
    88: ['Up', 'Up'],
    89: ['Down', 'Dn'],
    90: ['Left', 'Lt'],
    91: ['Right', 'Rt'],
    92: ['OK', 'OK'],
}

system = {
    0: ['TV', 'TV'],
    4: ['DVD player', 'DVD'],
}

command = {
    0: {**digits, **cursor, **{
        10: ['Previous channel', 'Prev'],
        12: ['Standby', 'StBy'],
        13: ['Mute', 'M'],
        15: ['Info', 'Info'],
        16: ['Volume up', 'Vol+'],
        17: ['Volume down', 'Vol-'],
        32: ['Channel up', 'Ch+'],
        33: ['Channel down', 'Ch-'],
        43: ['Rewind', 'Rew'],
        49: ['Stop', 'St'],
        60: ['Teletext', 'Txt'],
        64: ['Options', 'Opt'],
        75: ['Subtitle', 'Sub'],
        84: ['Menu', 'Menu'],
        109: ['Red', 'Red'],
        110: ['Green', 'Grn'],
        111: ['Yellow', 'Yel'],
        112: ['Blue', 'Blu'],
    }},
    4: {**digits, **cursor, **{
        12: ['Standby', 'StBy'],
        13: ['Mute', 'M'],
        15: ['Display', 'Disp'],
        28: ['Shuffle', 'Shuf'],
        29: ['Repeat', 'Rep'],
        32: ['Next', 'Next'],
        33: ['Previous', 'Prev'],
        42: ['Scan', 'Scan'],
        44: ['Play', 'Pl'],
        48: ['Pause', 'Pau'],
        49: ['Stop', 'St'],
        59: ['Repeat A-B', 'A-B'],
        75: ['Subtitle', 'Sub'],
        78: ['Audio', 'Aud'],
        84: ['Disc menu', 'Menu'],
        130: ['System menu', 'Sys'],
        133: ['Angle', 'Ang'],
        247: ['Zoom', 'Zoom'],
    }},
}

# Mode 6A, customer code 0x800f, device 4: Windows Media Center remotes.
MCE_CUSTOMER = 0x800f
MCE_DEVICE = 0x04

mce_command = {**digits, **{
    0x0a: ['Clear', 'Clr'],
    0x0b: ['Enter', 'Ent'],
    0x0c: ['Power', 'Pwr'],
    0x0d: ['Windows Media Center', 'MCE'],
    0x0e: ['Mute', 'M'],
    0x0f: ['Info', 'Info'],
    0x10: ['Volume up', 'Vol+'],
    0x11: ['Volume down', 'Vol-'],
    0x12: ['Channel up', 'Ch+'],
    0x13: ['Channel down', 'Ch-'],
    0x14: ['Fast forward', 'FFW'],
    0x15: ['Rewind', 'Rew'],
    0x16: ['Play', 'Pl'],
    0x17: ['Record', 'Rec'],
    0x18: ['Pause', 'Pau'],
    0x19: ['Stop', 'St'],
    0x1a: ['Next', 'Next'],
    0x1b: ['Previous', 'Prev'],
    0x1c: ['#', '#'],
    0x1d: ['*', '*'],
    0x1e: ['Up', 'Up'],
    0x1f: ['Down', 'Dn'],
    0x20: ['Left', 'Lt'],
    0x21: ['Right', 'Rt'],
    0x22: ['OK', 'OK'],
    0x23: ['Back', 'Back'],
    0x24: ['DVD menu', 'DVD'],
    0x25: ['Live TV', 'Live'],
    0x26: ['Guide', 'EPG'],
    0x27: ['Aspect', 'Asp'],
    0x46: ['TV', 'TV'],
    0x47: ['Music', 'Mus'],
    0x48: ['Recorded TV', 'RecTV'],
    0x49: ['Pictures', 'Pic'],
    0x4a: ['Videos', 'Vid'],
    0x50: ['Radio', 'Rad'],
    0x5a: ['Teletext', 'Txt'],
    0x5b: ['Red', 'Red'],
    0x5c: ['Green', 'Grn'],
    0x5d: ['Yellow', 'Yel'],
    0x5e: ['Blue', 'Blu'],
    0x65: ['TV power', 'TVPwr'],
    0x6e: ['Play/pause', 'P/P'],
}}
