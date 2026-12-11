import sys
import unittest
sys.path.insert(0, 'server')
import dobyvatel_server as d

class ProtocolTests(unittest.TestCase):
    def test_frame_roundtrip(self):
        source='<C CID="" MN="0" />\r\n<LOGIN NAME="Test" />\r\n'
        self.assertEqual(d.unpack_frame(d.pack_frame(source)), source)
    def test_default_key_flag_is_clear(self):
        self.assertEqual(d.pack_frame('<H CID="x" MN="2" R="0" />')[3], 0)

if __name__ == '__main__': unittest.main()
