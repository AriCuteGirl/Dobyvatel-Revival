import http.client
import json
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, 'server')
import dobyvatel_server as d


class FriendCodeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        d.DATA_DIR = cls.temp.name
        d.ACCOUNTS_FILE = cls.temp.name + '/accounts.json'
        d.web_tokens.clear()
        cls.httpd = d.ThreadingHTTPServer(('127.0.0.1', 0), d.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.thread.join(2)
        cls.temp.cleanup()

    def post(self, path, value):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        body = json.dumps(value).encode()
        conn.request('POST', path, body, {'Content-Type': 'application/json'})
        response = conn.getresponse(); data = response.read(); conn.close()
        self.assertEqual(response.status, 200)
        return json.loads(data)

    def get(self, path):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.request('GET', path)
        response = conn.getresponse(); data = response.read(); conn.close()
        self.assertEqual(response.status, 200)
        return json.loads(data)

    def login(self, name):
        return self.post('/mobil.php', {'cmd': 'login', 'loginname': name,
                                        'password': 'test-pass'})['data']

    def friends(self, auth, command='list', partner='0'):
        return self.post('/client_friends.php?stoc=' + auth['stoc'],
                         {'cmd': command, 'partnerid': partner})

    def test_codes_are_visible_and_pair_both_accounts(self):
        alice = self.login('FriendAlice')
        bob = self.login('FriendBob')
        alice_list = self.friends(alice)
        bob_list = self.friends(bob)
        code = bob_list['data']['friendcode']
        self.assertRegex(code, r'^[A-Z2-9]{8}$')
        added = self.friends(alice, 'add', code)
        self.assertEqual(added['data']['allitems'][0]['name'], '[Member] FriendBob')
        self.assertEqual(self.friends(bob)['data']['allitems'][0]['name'],
                         '[Member] FriendAlice')

        self.friends(alice, 'cancel_friendship',
                     added['data']['allitems'][0]['id'])
        self.assertEqual(self.friends(alice)['data']['allitems'], [])
        self.assertEqual(self.friends(bob)['data']['allitems'], [])

    def test_castle_badge_payload_has_every_array_consumed_by_client(self):
        payload = self.get('/client_castle.php?cmd=list')
        data = payload['data']; badges = data['allbadges']
        self.assertEqual(len(data['castlebadges']), 6)
        for name in ('CW1', 'CW2', 'XPT', 'XPM', 'RLP', 'TWD', 'USQ', 'EXT'):
            self.assertEqual(len(badges[name]), 7)
            self.assertEqual(badges['NEWLEVELS'][name], 0)


if __name__ == '__main__': unittest.main()
