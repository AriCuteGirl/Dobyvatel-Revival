import http.client
import json
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, 'server')
import dobyvatel_server as d


class FriendlyRoomIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        d.DATA_DIR = cls.temp.name
        d.ACCOUNTS_FILE = cls.temp.name + '/accounts.json'
        d.sessions.clear(); d.friendly_rooms.clear()
        cls.httpd = d.ThreadingHTTPServer(('127.0.0.1', 0), d.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.thread.join(2)
        cls.temp.cleanup()

    def setUp(self):
        d.sessions.clear(); d.friendly_rooms.clear()

    def post(self, path, body, content_type='application/octet-stream'):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.request('POST', path, body=body, headers={'Content-Type': content_type})
        response = conn.getresponse(); data = response.read(); conn.close()
        self.assertEqual(response.status, 200, data.decode('utf-8', 'replace'))
        return data

    def login(self, name):
        request = json.dumps({'cmd': 'login', 'loginname': name,
                              'password': 'test-pass'}).encode()
        auth = json.loads(self.post('/mobil.php', request, 'application/json'))['data']
        self.login_xml = ('<C CID="" MN="1" />\r\n<LOGIN UID="{userid}" NAME="{username}" '
                          'GUID="{guid}" TIME="{time}" SIGN="{sign}" />\r\n').format(**auth)
        roots = self.game(self.login_xml)
        return roots[0].get('CID')

    def game(self, xml):
        raw = self.post('/game?CH=C', d.pack_frame(xml))
        return list(ET.fromstring('<ROOT>' + d.unpack_frame(raw) + '</ROOT>'))

    def command(self, cid, name, arguments=''):
        xml = f'<C CID="{cid}" MN="2" />\r\n<{name}{(" " + arguments) if arguments else ""} />\r\n'
        return self.game(xml)

    def listen(self, cid, ready=False):
        ready_attr = ' READY="1"' if ready else ''
        xml = f'<L CID="{cid}" MN="3" />\r\n<LISTEN{ready_attr} />\r\n'
        return self.game(xml)

    def drive_match(self, players, *, exit_owner_in_war=None):
        """Play a whole match over HTTP; returns states and GAMEOVER receivers."""
        states, finished = [], set()
        exited = False
        for _ in range(3000):
            for cid in players:
                tags = self.listen(cid, ready=True)
                for tag in tags:
                    if tag.tag == 'STATE' and tag.get('ST'):
                        states.append(tag.get('ST'))
                    if tag.tag == 'GAMEOVER':
                        finished.add(cid)
                    if tag.tag != 'CMD':
                        continue
                    name = tag.get('CMD')
                    room = d._active_game_room(cid)
                    if name == 'SELECT':
                        area = d._area_bits(int(tag.get('AVAILABLE'), 16))[-1]
                        self.command(cid, 'SELECT', f'AREA="{area}"')
                    elif name == 'TIP':
                        self.command(cid, 'TIP', f'TIP="{room["game"]["question"]["answer"]}"')
                    elif name == 'ANSWER':
                        self.command(cid, 'ANSWER', f'ANSWER="{room["game"]["mc_good"]}"')
            room = d._active_game_room(players[0])
            with d.friendly_lock:
                game = room['game']
                for slot in range(1, 4):
                    if game['players'][slot]['cmd'] and d._friendly_is_bot(room, slot):
                        game['players'][slot]['cmd_due'] = 1.0
                if exit_owner_in_war and game['state'] == 4 and not exited:
                    exited = True
            if exited and exit_owner_in_war:
                self.command(exit_owner_in_war, 'EXITROOM')
                exit_owner_in_war = None
            if finished == set(players):
                return states, finished
        self.fail('match did not finish: ' + ' '.join(states[-12:]))

    def start_friendly(self, rules):
        alice = self.login('Alice' + rules)
        bob = self.login('Bob' + rules)
        self.command(alice, 'CHANGEWAITHALL', 'WH="GAME"')
        self.command(bob, 'CHANGEWAITHALL', 'WH="GAME"')
        self.command(alice, 'ADDSEPROOM', f'OPP1="-2" OPP2="-1" RULES="{rules}" QCATS="1,2"')
        code = next(t for t in self.listen(alice) if t.tag == 'ACTIVESEPROOM').get('CODE')
        self.assertEqual(self.command(bob, 'ENTERSEPROOM', f'CODE="{code}"')[0].get('R'), '0')
        self.command(alice, 'STARTSEPROOM')
        return alice, bob

    def test_two_clients_join_by_code_and_share_match_state(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice = self.login('Alice')
        bob = self.login('Bob')
        charlie = self.login('Charlie')
        for cid in (alice, bob, charlie):
            self.command(cid, 'CHANGEWAITHALL', 'WH="GAME"')
        self.listen(charlie)
        extdata = self.command(alice, 'GETEXTDATA', 'IDLIST=""')
        self.assertTrue(any(tag.tag == 'EXTDATA' for tag in extdata))
        self.command(alice, 'ADDSEPROOM', 'OPP1="-2" OPP2="-1" RULES="2" QCATS="1,2"')
        active = next(tag for tag in self.listen(alice) if tag.tag == 'ACTIVESEPROOM')
        code = active.get('CODE')
        self.assertRegex(code or '', r'^\d{4}$')
        self.assertEqual(active.get('P2'), '-2,0')
        listed = next(tag for tag in self.listen(charlie) if tag.tag == 'SEPROOM')
        self.assertEqual(listed.get('CODE'), code)
        # The client rebuilds its room list from every long-poll answer, so an
        # idle (non-dirty) answer must still carry the open room.
        self.assertTrue(any(tag.tag == 'SEPROOM' for tag in self.listen(charlie)))
        self.assertEqual(self.command(bob, 'ENTERSEPROOM', f'CODE="{code}"')[0].get('R'), '0')
        alice_active = next(tag for tag in self.listen(alice) if tag.tag == 'ACTIVESEPROOM')
        self.assertEqual(alice_active.get('PN2'), '[Member] Bob')
        self.assertEqual(alice_active.get('STARTDELAY'), '1')

        self.command(alice, 'STARTSEPROOM')
        alice_map = self.listen(alice); bob_map = self.listen(bob)
        self.assertEqual(next(t for t in alice_map if t.tag == 'PLAYERS').get('YOU'), '1,2,3')
        self.assertEqual(next(t for t in bob_map if t.tag == 'PLAYERS').get('YOU'), '2,1,3')
        self.assertEqual(next(t for t in bob_map if t.tag == 'PLAYERS').get('RULES'), '1,0')

        states, finished = self.drive_match([alice, bob], exit_owner_in_war=alice)
        self.assertNotIn('1,0,1', states)
        self.assertIn('1,0,3', states)
        self.assertTrue(any(s.startswith('3,') for s in states))
        self.assertTrue(any(s.startswith('4,') for s in states), 'war phase never started')
        self.assertTrue(any(s.startswith('15,') for s in states))
        accounts = d._load_accounts()['accounts']
        self.assertEqual(accounts['alice']['game_count'], 1)
        self.assertEqual(accounts['bob']['game_count'], 1)
        self.command(alice, 'CLOSEGAME'); self.command(bob, 'CLOSEGAME')
        self.assertEqual(d.friendly_rooms, {})

    def test_long_campaign_friendly_match_runs_spreading_and_war(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('1')
        states, _ = self.drive_match([alice, bob])
        self.assertTrue(any(s.startswith('2,') for s in states))
        self.assertTrue(any(s.startswith('4,') for s in states))

    def test_player_leaving_mid_match_hands_slot_to_bot(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('2')
        self.listen(alice); self.listen(bob)
        self.command(alice, 'CLOSEGAME')
        room = d._active_game_room(bob)
        self.assertIsNotNone(room)
        self.assertTrue(d._friendly_is_bot(room, 1))
        states, finished = self.drive_match([bob])
        self.assertTrue(any(s.startswith('4,') for s in states))

    def test_reconnect_mid_match_takes_over_the_players_slot(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('2')
        bob_login = self.login_xml
        self.listen(alice); self.listen(bob)
        new_bob = self.game(bob_login)[0].get('CID')
        self.assertNotEqual(new_bob, bob)
        self.assertNotIn(bob, d.sessions)
        room = d._active_game_room(new_bob)
        self.assertIs(room, d._active_game_room(alice))
        self.assertEqual(d._friendly_slot(room, new_bob), 2)
        self.assertFalse(d._friendly_is_bot(room, 2))
        states, finished = self.drive_match([alice, new_bob])
        self.assertTrue(any(s.startswith('4,') for s in states))
        self.assertEqual(finished, {alice, new_bob})

    def test_listen_ready_advances_a_delivered_solo_state(self):
        player = self.login('ListenReady')
        room = d._solo_game_setup(player)
        prepare = self.listen(player)
        self.assertEqual(next(t for t in prepare if t.tag == 'STATE').get('ST'),
                         '11,1,0')
        turn = self.listen(player, ready=True)
        self.assertEqual(room['game']['state'], 1)
        self.assertEqual(next(t for t in turn if t.tag == 'STATE').get('ST'), '1,0,0')
        placed = self.listen(player, ready=True)
        self.assertEqual(next(t for t in placed if t.tag == 'STATE').get('ST'), '1,0,3')
        self.assertFalse(any(t.tag == 'CMD' for t in placed))

    def test_long_campaign_solo_asks_player_to_pick_a_castle(self):
        player = self.login('LongPick')
        d.sessions[player]['roomsel'] = '2'
        d._solo_game_setup(player)
        self.listen(player)
        self.listen(player, ready=True)
        selected = self.listen(player, ready=True)
        self.assertEqual(next(t for t in selected if t.tag == 'STATE').get('ST'), '1,0,1')
        cmd = next(t for t in selected if t.tag == 'CMD')
        self.assertEqual(cmd.get('AVAILABLE'), '007fff')

    def test_lobby_offers_long_campaign_room(self):
        player = self.login('LobbyLong')
        self.command(player, 'CHANGEWAITHALL', 'WH="GAME"')
        rooms = {t.get('ID'): t.get('TITLE') for t in self.listen(player) if t.tag == 'GAMEROOM'}
        # Below level 10 the client lists only rooms titled DEFAULT.
        self.assertEqual(rooms, {'1': 'DEFAULT', '2': 'DEFAULT'})
        d.sessions[player]['roomsel'] = '2'
        self.assertEqual(d._solo_game_setup(player)['game']['rule'], 0)

    def test_invited_friend_accepts_reserved_room_slot(self):
        owner = self.login('InviteOwner')
        friend = self.login('InviteFriend')
        self.command(owner, 'CHANGEWAITHALL', 'WH="GAME"')
        self.command(friend, 'CHANGEWAITHALL', 'WH="GAME"')
        self.listen(friend)
        friend_id = d.sessions[friend]['user_id']
        self.command(owner, 'ADDSEPROOM',
                     f'OPP1="{friend_id}" OPP2="-1" NAME1="InviteFriend" RULES="2"')
        invite = next(tag for tag in self.listen(friend) if tag.tag == 'SEPROOM')
        self.assertEqual(invite.get('P2'), friend_id + ',0')
        self.command(friend, 'CHANGEWAITHALL', 'WH="GAME"')
        result = self.command(friend, 'CONFIRMSEPROOM')
        self.assertEqual(result[0].get('R'), '0')
        active = next(tag for tag in self.listen(owner) if tag.tag == 'ACTIVESEPROOM')
        self.assertEqual(active.get('PN2'), '[Member] InviteFriend')
        self.assertEqual(active.get('STARTDELAY'), '1')

    def test_login_sends_question_categories_for_subject_picker(self):
        cid = self.login('Subjects')
        qcats = next(tag for tag in self.listen(cid) if tag.tag == 'QCATS')
        ids = [part.split('^')[0] for part in qcats.get('CATEGORIES').split('|')]
        self.assertIn('9', ids)
        self.assertTrue(all('^' in part for part in qcats.get('CATEGORIES').split('|')))


    def test_finished_match_updates_profile_stats_xp_and_avatars(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('2')
        self.drive_match([alice, bob])
        alice_id = d.sessions[alice]['user_id']; bob_id = d.sessions[bob]['user_id']
        account = d._account_by_id(alice_id)
        self.assertEqual(account['game_count'], 1)
        self.assertEqual(account['friendly_count'], 1)
        self.assertEqual(sum(account.get(f'place{n}_count', 0) for n in (1, 2, 3)), 1)
        self.assertGreater(account['tip_count'] + account['mc_answers'], 0)
        self.assertEqual(account['xp'], 100)              # learning levels: flat 100 XP
        self.assertEqual(account['level'], 2)
        self.assertEqual(account['pending_levelup'], 2)
        self.assertEqual(d.sessions[alice]['last_match_xp'], '100')
        # MYDATA pushes (this one re-armed; the match loop consumed the first)
        # carry the level-up ceremony until it is seen, plus the avatar.
        d.sessions[alice]['season_reward'] = '1'
        tags = self.listen(alice)
        names = [t.tag for t in tags]
        self.assertIn('LEVELCHANGE', names)
        mydata = next(t for t in tags if t.tag == 'MYDATA')
        self.assertEqual(mydata.get('ACTION'), 'LVL:LEVELUP')
        self.assertEqual(mydata.get('USECUSTOMAVATAR'), '1')
        self.assertRegex(mydata.get('CUSTOMAVATAR'), d.AVATAR_RE.pattern)
        self.assertEqual(mydata.get('GAMECOUNTSR'), '1')
        self.command(alice, 'SEENWINDOW', 'WINDOW="LVL:LEVELUP"')
        self.assertNotIn('pending_levelup', d._account_by_id(alice_id))
        # Friends' avatars resolve through GETEXTDATA, which the emoticons need.
        extdata = self.command(alice, 'GETEXTDATA', f'IDLIST="{bob_id}"')
        user = next(t for t in extdata[1].iter('USER'))
        self.assertEqual(user.get('ID'), bob_id)
        self.assertEqual(user.get('USECUSTOM'), '1')

    def test_profile_window_gets_formatted_dates(self):
        account = {'created_at': 1796990000, 'last_game': 0}
        self.assertRegex(d._fmt_date(account['created_at']), r'^\d{2}\.\d{2}\.\d{4}$')
        self.assertEqual(d._fmt_date(account['last_game']), '-')

    def test_level_curve_matches_semu(self):
        # Semu.CalculateXPLevel, 1-based: 100 XP per level up to 1000, then 3500, 6500...
        self.assertEqual([d._level_for_xp(x) for x in (0, 99, 100, 999, 1000, 1001, 3499, 3500, 6500)],
                         [1, 1, 2, 10, 11, 12, 12, 13, 14])


    def economy(self, cid, command, args=''):
        roots = self.command(cid, command, args)
        return roots[0].get('R'), roots

    def test_village_economy_daily_reward_upgrades_and_market(self):
        alice = self.login('Shopper')
        uid = d.sessions[alice]['user_id']
        mydata = next(t for t in self.listen(alice) if t.tag == 'MYDATA')
        states = [part.split(',') for part in mydata.get('HFS').split('|')]
        ready = [n for n, st in enumerate(states) if st[3] == '0']
        self.assertEqual(len(ready), 1)                    # one daily bubble, not nine
        daily = d.HELP_NAMES[ready[0]]
        other = d.HELP_NAMES[(ready[0] + 1) % d.FORGE_COUNT]
        self.assertEqual(self.economy(alice, 'COLLECTHELP', f'HELP="{other}"')[0], '1')
        before = d._helps(d._account_by_id(uid))[ready[0]]
        code, roots = self.economy(alice, 'COLLECTHELP', f'HELP="{daily}"')
        self.assertEqual(code, '0')
        self.assertTrue(any(t.tag == 'MYDATA' for t in roots[1:]))
        self.assertEqual(d._helps(d._account_by_id(uid))[ready[0]], before + 1)
        self.assertEqual(self.economy(alice, 'COLLECTHELP', f'HELP="{daily}"')[0], '1')  # once a day
        # Upgrades cost gold and raise the daily amount; too little gold opens the bank.
        with d.account_lock:
            db = d._load_accounts(); acc = d._account_in_db(db, uid); acc['gold'] = 6000; d._save_accounts(db)
        code, roots = self.economy(alice, 'UPGRADEFORGE', 'HELP="SELHALF"')
        self.assertEqual(code, '0')
        params = next(t for t in roots[1:] if t.tag == 'GAMEPARAMS')
        self.assertTrue(params.get('HFUG').startswith('2,3,24,15000'))
        acc = d._account_by_id(uid)
        self.assertEqual((acc['gold'], acc['forge_levels'][0]), (1000, 2))
        self.assertEqual(self.economy(alice, 'UPGRADEFORGE', 'HELP="SELHALF"')[0], '77')
        self.assertEqual(self.economy(alice, 'BUYHELP', 'HELP="TIPAVER" AMOUNT="1" PRICE="0"')[0], '0')
        acc = d._account_by_id(uid)
        self.assertEqual(acc['gold'], 0)                     # price comes from the server table
        self.assertEqual(self.economy(alice, 'BUYHELP', 'HELP="TIPAVER" AMOUNT="10"')[0], '77')

    def test_in_match_helps_use_stock_then_gold(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('2')
        uid = d.sessions[alice]['user_id']
        with d.account_lock:
            db = d._load_accounts(); acc = d._account_in_db(db, uid)
            acc['helps'] = [0] * 12; acc['helps'][2] = 1; acc['gold'] = 2000; d._save_accounts(db)
        for _ in range(200):
            tags = self.listen(alice, ready=True) + self.listen(bob, ready=True)
            if any(t.tag == 'CMD' and t.get('CMD') == 'TIP' for t in tags):
                break
        question = next(t for t in tags if t.tag == 'TIPQUESTION')
        self.assertIn('AVERAGE:0', question.get('HELP'))      # one in stock
        self.assertIn('RANGE:2000', question.get('HELP'))     # none, but affordable
        code, roots = self.economy(alice, 'HELP', 'HELP="AVERAGE"')
        self.assertEqual(code, '0')
        result = next(t for t in roots[1:] if t.tag == 'HELP')
        self.assertTrue(result.get('RESULT').lstrip('-').isdigit())
        self.assertEqual(self.economy(alice, 'HELP', 'HELP="AVERAGE"')[0], '1')   # once per question
        code, roots = self.economy(alice, 'HELP', 'HELP="RANGE"')
        self.assertEqual(code, '0')
        answer = str(d._active_game_room(alice)['game']['question']['answer'])
        self.assertIn(answer, next(t for t in roots[1:] if t.tag == 'HELP').get('RESULT').split(','))
        acc = d._account_by_id(uid)
        self.assertEqual((acc['helps'][2], acc['gold']), (0, 0))


    def test_rejoining_a_running_match_sends_reconnect(self):
        import time as real_time
        sleep = real_time.sleep
        real_time.sleep = lambda seconds: None
        self.addCleanup(setattr, real_time, 'sleep', sleep)
        alice, bob = self.start_friendly('2')
        first = [t.tag for t in self.listen(alice, ready=True)]
        self.assertNotIn('RECONNECT', first)          # match just started (state 11)
        for _ in range(40):
            self.listen(alice, ready=True); self.listen(bob, ready=True)
        self.assertNotEqual(d._active_game_room(alice)['game']['state'], 11)
        # A page refresh logs in again and starts polling from scratch.
        d.sessions[alice]['listen_count'] = '0'
        tags = [t.tag for t in self.listen(alice)]
        self.assertIn('RECONNECT', tags)
        self.assertIn('STATE', tags)
        self.assertLess(tags.index('RECONNECT'), tags.index('STATE'))

if __name__ == '__main__':
    unittest.main()
