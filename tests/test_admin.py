import http.client
import json
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import admin
import dobyvatel_server as d


class AdminDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = d.ThreadingHTTPServer(('127.0.0.1', 0), d.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.thread.join(2)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = (d.DATA_DIR, d.ACCOUNTS_FILE)
        d.DATA_DIR = self.temp.name
        d.ACCOUNTS_FILE = self.temp.name + '/accounts.json'
        d.sessions.clear(); d.friendly_rooms.clear()
        admin._admin_sessions.clear(); admin._failures.clear()
        admin.ensure_admin(d)
        text = Path(self.temp.name, 'admin_initial_password.txt').read_text()
        self.password = text.split('password: ')[1].strip()
        self.cookie = ''; self.csrf = ''

    def tearDown(self):
        d.DATA_DIR, d.ACCOUNTS_FILE = self.old
        self.temp.cleanup()

    def request(self, method, path, body=None, *, csrf=True):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Content-Type': 'application/json'}
        if self.cookie: headers['Cookie'] = self.cookie
        if csrf and self.csrf: headers['X-Admin-CSRF'] = self.csrf
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers=headers)
        res = conn.getresponse(); data = res.read(); cookie = res.getheader('Set-Cookie')
        conn.close()
        if cookie: self.cookie = cookie.split(';', 1)[0]
        try: payload = json.loads(data)
        except ValueError: payload = data
        return res.status, payload

    def sign_in(self):
        status, data = self.request('POST', '/admin/api/login',
                                    {'username': 'admin', 'password': self.password})
        self.assertEqual(status, 200, data)
        self.csrf = data['csrf']

    def test_initial_password_file_is_private_and_login_required(self):
        path = Path(self.temp.name, 'admin_initial_password.txt')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.request('GET', '/admin/api/overview')[0], 401)
        status, page = self.request('GET', '/admin')
        self.assertEqual(status, 200)
        self.assertIn(b'Dobyvatel', page)

    def test_wrong_password_is_rate_limited(self):
        for _ in range(admin.LOGIN_LIMIT):
            self.assertEqual(self.request('POST', '/admin/api/login',
                                          {'username': 'admin', 'password': 'nope'})[0], 401)
        self.assertEqual(self.request('POST', '/admin/api/login',
                                      {'username': 'admin', 'password': self.password})[0], 429)

    def test_post_without_csrf_token_is_refused(self):
        self.sign_in()
        status, _ = self.request('POST', '/admin/api/users',
                                 {'username': 'Sneaky', 'password': 'pass1234'}, csrf=False)
        self.assertEqual(status, 403)

    def test_user_lifecycle_and_ban_blocks_login(self):
        self.sign_in()
        status, data = self.request('POST', '/admin/api/users',
                                    {'username': 'Brother', 'password': 'pass1234'})
        self.assertEqual(status, 200, data)
        uid = data['user']['id']
        status, _ = self.request('POST', f'/admin/api/users/{uid}',
                                 {'gold': 777, 'display': 'Bráška', 'banned': True})
        self.assertEqual(status, 200)
        user = next(u for u in self.request('GET', '/admin/api/users')[1]['users'] if u['id'] == uid)
        self.assertEqual((user['gold'], user['display'], user['banned']), (777, 'Bráška', True))
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('POST', '/mobil.php', json.dumps(
            {'cmd': 'login', 'loginname': 'Brother', 'password': 'pass1234'}))
        reply = json.loads(conn.getresponse().read()); conn.close()
        self.assertEqual(reply['error'], 2)
        self.assertEqual(self.request('POST', f'/admin/api/users/{uid}/delete', {})[0], 200)
        self.assertEqual(self.request('GET', '/admin/api/users')[1]['users'], [])
        self.assertTrue(list(Path(self.temp.name).glob('deleted-player-*.json')))

    def test_registration_can_be_closed(self):
        self.sign_in()
        self.assertEqual(self.request('POST', '/admin/api/settings',
                                      {'registration_open': False})[0], 200)
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('POST', '/mobil.php', json.dumps(
            {'cmd': 'login', 'loginname': 'Newbie', 'password': 'pass1234'}))
        reply = json.loads(conn.getresponse().read()); conn.close()
        self.assertEqual(reply['error'], 2)
        self.assertIn('uzavřená', reply['errormsg'])

    def test_live_match_control_and_chat(self):
        self.sign_in()
        d.sessions['p1'] = {'name': 'Ari', 'user_id': '1', 'screen': 'WAIT',
                            'generation': '0', 'roomsel': '1'}
        room = d._solo_game_setup('p1')
        status, data = self.request('GET', '/admin/api/matches')
        key = data['matches'][0]['key']
        self.assertEqual(data['matches'][0]['kind'], 'solo')
        game = room['game']
        free = next(n for n, a in enumerate(game['areas'][1:], 1) if not a['base'])
        self.assertEqual(self.request('POST', f'/admin/api/matches/{key}/action',
                                      {'action': 'area', 'area': free, 'owner': 2})[0], 200)
        self.assertEqual(game['areas'][free]['owner'], 2)
        self.assertEqual(game['players'][2]['points'], 200)
        self.request('POST', f'/admin/api/matches/{key}/action',
                     {'action': 'points', 'slot': 1, 'amount': 500})
        self.assertEqual(game['players'][1]['points'], 500)
        self.request('POST', f'/admin/api/matches/{key}/action',
                     {'action': 'chat', 'slot': 3, 'text': 'Ahoj z robota'})
        tags = d._pending_chat(room, d.sessions['p1'])
        msg = ET.fromstring(tags[0])
        self.assertEqual((msg.get('FROM'), msg.get('MSG')), ('3', 'Ahoj z robota'))
        self.assertEqual(d._pending_chat(room, d.sessions['p1']), [])
        status, detail = self.request('GET', f'/admin/api/matches/{key}')
        self.assertEqual(status, 200)
        self.assertEqual(len(detail['areas']), 15)
        self.assertEqual(self.request('POST', f'/admin/api/matches/{key}/action',
                                      {'action': 'end'})[0], 200)
        self.assertEqual(game['state'], 16)
        self.assertTrue(game['game_recorded'])

    def test_custom_questions_survive_and_can_be_disabled(self):
        self.sign_in()
        status, data = self.request('POST', '/admin/api/questions', {
            'type': 'mc', 'category': 9, 'question': 'Kdo hraje v Pelíškách Šebka?',
            'answers': ['Miroslav Donutil', 'Jiří Kodet', 'Bolek Polívka', 'Ondřej Vetchý']})
        self.assertEqual(status, 200, data)
        qid = data['id']
        self.assertTrue(any(q['id'] == qid for q in d._load_mc_questions()))
        self.request('POST', f'/admin/api/questions/{qid}/disable', {})
        self.assertFalse(any(q['id'] == qid for q in d._load_mc_questions()))
        self.assertEqual(self.request('POST', '/admin/api/questions/cz-001/delete', {})[0], 400)
        self.assertEqual(self.request('POST', f'/admin/api/questions/{qid}/delete', {})[0], 200)

    def test_admin_password_change(self):
        self.sign_in()
        status, _ = self.request('POST', '/admin/api/password',
                                 {'username': 'ari', 'current': self.password, 'new': 'a-much-longer-secret'})
        self.assertEqual(status, 200)
        self.assertFalse(Path(self.temp.name, 'admin_initial_password.txt').exists())
        self.cookie = ''; self.csrf = ''
        self.assertEqual(self.request('POST', '/admin/api/login',
                                      {'username': 'ari', 'password': 'a-much-longer-secret'})[0], 200)



    def test_dashboard_is_not_reachable_through_the_public_tunnel(self):
        for method, path in (('GET', '/admin'), ('GET', '/admin/app.js'),
                             ('POST', '/admin/api/login')):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            conn.request(method, path, body=b'{}', headers={
                'Content-Type': 'application/json', 'Host': 'dobyvatel.xyz',
                'CF-Connecting-IP': '203.0.113.9', 'X-Forwarded-Proto': 'https'})
            res = conn.getresponse(); res.read(); conn.close()
            self.assertEqual(res.status, 404, path)
        self.assertEqual(self.request('GET', '/admin')[0], 200)   # home network still works

if __name__ == '__main__':
    unittest.main()
