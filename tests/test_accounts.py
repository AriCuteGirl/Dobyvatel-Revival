import json
import xml.etree.ElementTree as ET, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import dobyvatel_server as server

class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        server.DATA_DIR = self.tmp.name
        server.ACCOUNTS_FILE = str(Path(self.tmp.name) / 'accounts.json')
        self.old_settings_file = server.SETTINGS_FILE
        server.SETTINGS_FILE = str(Path(self.tmp.name) / 'settings.json')
    def tearDown(self):
        server.SETTINGS_FILE = self.old_settings_file
        self.tmp.cleanup()

    def test_password_is_hashed_and_verified(self):
        db = {'next_id': 1, 'accounts': {}}
        account = server._new_account(db, 'Ari', 'castle123')
        server._save_accounts(db)
        stored = json.loads(Path(server.ACCOUNTS_FILE).read_text())['accounts']['ari']
        self.assertNotIn('password', stored)
        self.assertTrue(server._password_ok(stored, 'castle123'))
        self.assertFalse(server._password_ok(stored, 'wrong'))
        self.assertEqual(account['id'], 1)

    def test_account_roundtrip(self):
        db = {'next_id': 1, 'accounts': {}}
        server._new_account(db, 'Player', 'secret')
        server._save_accounts(db)
        self.assertEqual(server._load_accounts()['accounts']['player']['username'], 'Player')

    def test_login_ticket_survives_reconnects_and_rejects_tampering(self):
        db = {'next_id': 1, 'accounts': {}}
        account = server._new_account(db, 'Player', 'secret')
        server._save_accounts(db)
        data = server._login_payload(account, '127.0.0.1', 18080)['data']
        self.assertEqual(data['server']['httpport'], 18080)
        tag = ET.Element('LOGIN', UID=data['userid'], NAME=data['username'],
                         GUID=data['guid'], TIME=data['time'], SIGN=data['sign'])
        self.assertEqual(server._login_account(tag)['id'], 1)
        self.assertEqual(server._login_account(tag)['id'], 1)  # replayed reconnect
        server._login_secret_cache.clear()  # restart: key is read back from disk
        self.assertEqual(server._login_account(tag)['id'], 1)
        tag.set('SIGN', '0' * 32)
        self.assertIsNone(server._login_account(tag))
        old = int(data['time']) - server.LOGIN_TICKET_TTL - 1
        tag.set('TIME', str(old))
        tag.set('SIGN', server._login_sign(1, data['guid'], 'Player', old))
        self.assertIsNone(server._login_account(tag))

    def test_settings_apply_to_new_account_and_reload_live(self):
        Path(server.SETTINGS_FILE).write_text(json.dumps({
            'start_gold': 4321, 'season_id': 'autumn', 'season_name': 'Autumn Pass'}))
        account = server._new_account({'next_id': 1, 'accounts': {}}, 'Pup', 'secret')
        self.assertEqual(account['gold'], 4321)
        self.assertEqual(account['season_id'], 'autumn')
        Path(server.SETTINGS_FILE).write_text(json.dumps({'start_gold': 9876}))
        newer = server._new_account({'next_id': 1, 'accounts': {}}, 'Pup2', 'secret')
        self.assertEqual(newer['gold'], 9876)

    def test_retired_season_configuration_does_not_grant_rewards(self):
        Path(server.SETTINGS_FILE).write_text(json.dumps({
            'season_enabled': True, 'season_id': 'test-season',
            'season_name': 'Test Pass', 'season_xp_per_game': 60,
            'season_xp_per_tier': 100, 'season_tiers': 20}))
        account = server._new_account({'next_id': 1, 'accounts': {}}, 'Pup', 'secret')
        account['powerups'] = 0
        self.assertEqual(server._award_season_game(account), [])
        self.assertEqual(server._award_season_game(account), [])
        self.assertEqual(account['season_xp'], 0)
        self.assertEqual(account['season_tier'], 0)
        self.assertEqual(account['powerups'], 0)

    def test_match_rewards_start_at_level_one_and_reward_wins(self):
        db = {'next_id': 1, 'accounts': {}}
        account = server._new_account(db, 'Winner', 'secret')
        server._save_accounts(db)
        session = {'user_id': str(account['id']), 'game_recorded': '0'}
        server.record_game_complete(session, won=True)
        stored = server._load_accounts()['accounts']['winner']
        self.assertEqual(stored['xp'], 100)
        self.assertEqual(stored['level'], 2)
        self.assertEqual(stored['gold'], 1250)
        self.assertEqual(session['last_match_xp'], '100')
        self.assertEqual(session['last_match_gold'], '250')
        server.record_game_complete(session, won=True)
        self.assertEqual(server._load_accounts()['accounts']['winner']['gold'], 1250)

    def test_castle_tax_collects_once_per_day_and_persists(self):
        db = {'next_id': 1, 'accounts': {}}
        account = server._new_account(db, 'TaxPup', 'secret')
        server._save_accounts(db)
        reward, gold = server._collect_tax(str(account['id']), now=100_000)
        self.assertEqual((reward, gold), (1000, 2000))
        reward, gold = server._collect_tax(str(account['id']), now=100_001)
        self.assertEqual((reward, gold), (0, 2000))
        stored = server._load_accounts()['accounts']['taxpup']
        self.assertEqual(stored['last_tax_collect'], 100_000)
        self.assertEqual(server._tax_state(stored, now=186_400), (1000, 0))

if __name__ == '__main__': unittest.main()
