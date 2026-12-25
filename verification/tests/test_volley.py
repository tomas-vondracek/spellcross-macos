"""The two modes can show identical Orc strength while other outcomes differ."""

import struct
import unittest
from unittest.mock import patch

from verification.parity import volley


def save():
    payload = bytearray(270670)
    struct.pack_into('<6i',payload,228566,31,1,3,48,31,32)
    for ident, offset in volley.OFFSETS.items():
        kind, x, y, ap = volley.UNITS[ident]
        xp = {1:926,2:453,31:6,32:40,48:17573}[ident]
        men = {1:23,2:20,31:20,32:100,48:1}[ident]
        struct.pack_into('<9iBi',payload,offset,ident,kind,x,y,xp,1,men,7 if ident==1 else 0,
                         350 if ident==48 else 0,int(ident in (1,2)),ap)
    return b'M01_01A.DEF'.ljust(199) + b'--PAYLOAD--\nSSCV\x09\0\0\0' + payload


class VolleyTests(unittest.TestCase):
    def test_fraction_discriminates_rules(self):
        data = save()
        volley.check_save(data, (2,'original'))
        with self.assertRaisesRegex(ValueError, 'damage differs'):
            volley.check_save(data, (2,'enhanced'))

    def test_template_cannot_substitute_for_live_unit(self):
        data = bytearray(save())
        start = 219 + volley.OFFSETS[1]
        data[240000:240041] = data[start:start+41]
        data[start] = 0
        with self.assertRaisesRegex(ValueError, 'wrong live unit'):
            volley.check_save(bytes(data), (2,'original'))

    def test_delayed_second_shot(self):
        lines = ['format=1 seed=197 mode=enhanced','before','result=round_complete ticks=313']
        frames = []
        for tick, shots, queue in [(55,0,[(48,1,16)]),(56,1,[]),(162,1,[(32,1,9)]),(164,2,[])]:
            state = dict(round='2',enemy='1',blocked='enemy_turn',reaction_started=str(shots))
            frames.append(dict(tick=tick,queue=queue,state=state,units={}))
        with patch.object(volley,'snapshots',return_value=frames), self.assertRaisesRegex(ValueError,'missing reaction start'):
            volley.check_trace(lines,(1,'enhanced'))
