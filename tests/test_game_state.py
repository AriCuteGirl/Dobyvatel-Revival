import json
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import dobyvatel_server as d


def parse(tags):
    return list(ET.fromstring('<R>' + ''.join(tags) + '</R>'))


def play(room, humans, *, max_steps=4000, human_answers_right=True):
    """Drive a match like real clients: answer commands, then acknowledge."""
    states = []; room['gameover_seen'] = set()
    for _ in range(max_steps):
        game = room['game']
        states.append(game['view']['state']['ST'])
        if game['state'] == 16 and game['phase'] == 1:
            return states
        for cid in humans:
            slot = d._friendly_slot(room, cid)
            for tag in parse(d._friendly_game_tags(room, cid)):
                if tag.tag == 'GAMEOVER': room['gameover_seen'].add(cid)
                if tag.tag != 'CMD' or not game['players'][slot]['cmd']:
                    continue
                if tag.get('CMD') == 'SELECT':
                    d._game_select(room, slot, d._area_bits(int(tag.get('AVAILABLE'), 16))[0])
                elif tag.get('CMD') == 'TIP':
                    d._game_tip(room, slot, game['question']['answer'])
                elif tag.get('CMD') == 'ANSWER':
                    good = game['mc_good']
                    d._game_answer(room, slot, good if human_answers_right else good % 4 + 1)
        for slot in d._slots(game):
            if game['players'][slot]['cmd'] and d._friendly_is_bot(room, slot):
                game['players'][slot]['cmd_due'] = 1.0
        d._game_tick(room)
        for cid in humans:
            d._game_ready(room, cid)
    raise AssertionError('match did not finish: ' + ' '.join(states[-20:]))


class GameStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_data, self.old_accounts = d.DATA_DIR, d.ACCOUNTS_FILE
        d.DATA_DIR = self.temp.name
        d.ACCOUNTS_FILE = str(Path(self.temp.name) / 'accounts.json')
        d.sessions.clear(); d.friendly_rooms.clear()
        self.cid = 'human'
        d.sessions[self.cid] = {
            'name': 'Tester', 'user_id': '1', 'screen': 'MAP_WD',
            'generation': '0', 'sent_generation': '0', 'listen_count': '1'
        }

    def tearDown(self):
        d.DATA_DIR, d.ACCOUNTS_FILE = self.old_data, self.old_accounts
        self.temp.cleanup()

    def make_room(self, rules, humans=('human',), n=3):
        for cid in humans:
            d.sessions.setdefault(cid, {'name': cid, 'user_id': str(len(d.sessions) + 1),
                                        'screen': 'MAP_WD', 'generation': '0'})
        slots = [{'kind': 'human', 'cid': cid} for cid in humans]
        slots += [{'kind': 'bot'} for _ in range(n - len(slots))]
        room = {'id': '7', 'rules': rules, 'members': list(humans), 'slots': slots,
                'generation': 0}
        d._friendly_game_setup(room)
        return room

    def state_tag(self, room, cid='human'):
        return next(t for t in parse(d._friendly_game_tags(room, cid)) if t.tag == 'STATE')

    def test_friendly_rules_map_to_long_and_short_campaigns(self):
        self.assertEqual(d._room_rule({'rules': '1'}), 0)
        self.assertEqual(d._room_rule({'rules': '2'}), 1)
        players = next(t for t in parse(d._friendly_game_tags(self.make_room('2'), 'human'))
                       if t.tag == 'PLAYERS')
        self.assertEqual(players.get('RULES'), '1,0')

    def test_short_campaign_reaches_war_and_gameover(self):
        room = self.make_room('2')
        states = play(room, ['human'])
        self.assertNotIn('1,0,1', states)  # blitz has no castle picker
        self.assertEqual(sum(1 for s in states if s == '1,0,3'), 3)
        phases = [s.split(',')[0] for s in states]
        for state in ('11', '1', '3', '4', '15', '16'):
            self.assertIn(state, phases)
        self.assertNotIn('2', phases)
        war_rounds = {int(s.split(',')[1]) for s in states if s.startswith('4,')}
        self.assertLessEqual(max(war_rounds), 4)
        self.assertEqual(room['game']['warorder'][:9], '123231312')

    def test_long_campaign_has_spreading_war_and_six_rounds(self):
        room = self.make_room('1')
        states = play(room, ['human'])
        phases = [s.split(',')[0] for s in states]
        for state in ('1', '2', '4', '15'):
            self.assertIn(state, phases)
        self.assertTrue(any(s.startswith('4,1,') for s in states))
        self.assertEqual(room['game']['warorder'], d.LONG_ORDER)
        self.assertLessEqual(max(int(s.split(',')[1]) for s in states if s.startswith('4,')), 6)

    def test_two_humans_play_war_in_both_campaigns(self):
        for rules in ('1', '2'):
            d.sessions.clear()
            room = self.make_room(rules, ('alice', 'bob'))
            states = play(room, ['alice', 'bob'], human_answers_right=False)
            self.assertTrue(any(s.startswith('4,') for s in states), rules)
            self.assertEqual(room['game']['state'], 16)
            self.assertTrue(room['game']['game_recorded'])
            self.assertEqual(room['gameover_seen'], {'alice', 'bob'})

    def test_war_attack_sends_mc_question_to_both_sides(self):
        room = self.make_room('2')
        game = room['game']
        for _ in range(2000):
            if game['state'] == 4 and game['phase'] == 5: break
            for tag in parse(d._friendly_game_tags(room, 'human')):
                if tag.tag == 'CMD' and game['players'][1]['cmd']:
                    if tag.get('CMD') == 'SELECT':
                        d._game_select(room, 1, 0)
                    elif tag.get('CMD') == 'TIP':
                        d._game_tip(room, 1, game['question']['answer'])
                    else:
                        d._game_answer(room, 1, game['mc_good'])
            for slot in (2, 3):
                if game['players'][slot]['cmd']: game['players'][slot]['cmd_due'] = 1.0
            d._game_tick(room); d._game_ready(room, 'human')
        self.assertEqual((game['state'], game['phase']), (4, 5))
        question = [t for t in parse([game['view']['extra']]) if t.tag == 'QUESTION']
        self.assertEqual(len(question), 1)
        self.assertTrue(all(question[0].get(f'OP{n}') for n in range(1, 5)))
        cmds = game['view']['cmds']
        self.assertIn('CMD="ANSWER"', cmds[game['offender']])
        self.assertIn(f'OPPONENT="{game["defender"]}"', cmds[game['offender']])
        self.assertIn('CMD="ANSWER"', cmds[game['defender']])
        self.assertEqual(self.state_tag(room).get('CP').count(','), 2)
        self.assertEqual(self.state_tag(room).get('WO')[:9], '123231312')

    def test_state_encoding_matches_flash_parser(self):
        room = self.make_room('2')
        initial = self.state_tag(room)
        self.assertEqual(initial.get('ST'), '11,1,0')
        self.assertEqual(initial.get('B'), '000000')
        self.assertEqual(len(initial.get('A')), 30)
        game = room['game']
        game['players'][1].update({'base': 2, 'basestate': 1, 'points': 1000})
        game['areas'][2].update({'owner': 1, 'value': 1000, 'base': True})
        game['areas'][4].update({'owner': 1, 'value': 400, 'fortress': True})
        game['areas'][5].update({'owner': 3, 'value': 200})
        d._emit(room)
        state = self.state_tag(room)
        self.assertEqual(state.get('B'), '420000')
        self.assertEqual(state.get('A')[2:10], '1100a143')

    def test_available_areas_follow_map_neighbours(self):
        game = d._new_match(1)
        game['state'] = 1
        game['areas'][7]['owner'] = 2
        free_for_base = d._area_bits(d._available_areas(game, 1))
        self.assertNotIn(7, free_for_base)
        for neighbour in d.CZ_NEIGHBOURS[7]:
            self.assertNotIn(neighbour, free_for_base)
        game['state'] = 3
        game['areas'][1]['owner'] = 1
        self.assertEqual(d._area_bits(d._available_areas(game, 1)), [2, 4])
        for area, near in d.CZ_NEIGHBOURS.items():
            for other in near:
                self.assertIn(area, d.CZ_NEIGHBOURS[other])

    def test_abandoned_human_command_completes_after_timeout(self):
        room = self.make_room('1')
        d._game_ready(room, 'human'); d._game_ready(room, 'human')
        game = room['game']
        self.assertEqual(game['players'][1]['cmd'], 'SELECT')
        game['players'][1]['cmd_due'] = 1.0
        d._game_tick(room)
        self.assertEqual(game['players'][1]['cmd'], '')
        self.assertGreater(game['players'][1]['selection'], 0)

    def test_mc_question_bank(self):
        questions = d._load_mc_questions()
        self.assertGreaterEqual(len(questions), 90)
        self.assertTrue(all(len(set(q['answers'])) == 4 for q in questions))
        game = {}
        seen = {d._select_mc_question(game)['id'] for _ in range(12)}
        self.assertEqual(len(seen), 12)

    def test_question_bank_is_external_and_avoids_recent_ids(self):
        questions = d._load_questions()
        self.assertGreaterEqual(len(questions), 223)
        game = {'question_history': [q['id'] for q in questions[:8]]}
        selected = d._select_question(game)
        self.assertNotIn(selected['id'], {q['id'] for q in questions[:8]})
        self.assertIsInstance(selected['answer'], int)
        self.assertEqual(selected['type'], 'tip')

    def test_2026_czech_questions_are_dated_and_source_tagged(self):
        current = [q for q in d._load_questions()
                   if str(q.get('id', '')).startswith('cz2026-')]
        self.assertEqual(len(current), 23)
        self.assertTrue(all(q.get('as_of') for q in current))
        self.assertTrue(all(str(q.get('source_url', '')).startswith('https://')
                            for q in current))
        minimum_wage = next(q for q in current if q['id'] == 'cz2026-001')
        self.assertEqual(minimum_wage['answer'], 22400)

    def test_nonpolitical_question_tranche_is_broad_and_current(self):
        fun = [q for q in d._load_questions()
               if str(q.get('id', '')).startswith('fun2026-')]
        self.assertEqual(len(fun), 40)
        self.assertTrue(all(q.get('topic') == 'nonpolitical' for q in fun))
        self.assertGreaterEqual(len({q['category'] for q in fun}), 3)
        self.assertTrue(any(q.get('as_of') == 'MS 2026' for q in fun))

    def test_history_math_and_cue_sport_tranches(self):
        questions = d._load_questions()
        for prefix in ('history-', 'math-', 'cuesport-'):
            tranche = [q for q in questions if str(q.get('id', '')).startswith(prefix)]
            self.assertEqual(len(tranche), 20, prefix)
            self.assertTrue(all(q.get('topic') == 'nonpolitical' for q in tranche))
        maximum = next(q for q in questions if q['id'] == 'cuesport-008')
        self.assertEqual(maximum['answer'], 147)

    def test_poker_and_blackjack_question_tranches(self):
        questions = d._load_questions()
        for prefix in ('poker-', 'blackjack-'):
            tranche = [q for q in questions if str(q.get('id', '')).startswith(prefix)]
            self.assertEqual(len(tranche), 20, prefix)
            self.assertTrue(all(q.get('source_url') for q in tranche))


    def test_four_player_matches_run_both_campaigns(self):
        for rules in ('1', '2'):
            d.sessions.clear()
            room = self.make_room(rules, ('alice', 'bob'), n=4)
            game = room['game']
            self.assertEqual(game['n'], 4)
            states = play(room, ['alice', 'bob'], human_answers_right=False)
            phases = [s.split(',')[0] for s in states]
            for state in ('1', '3', '4', '15'):
                self.assertIn(state, phases, rules)
            self.assertEqual(len(game['warorder']), 24 if rules == '1' else 16)
            self.assertEqual(sum(1 for a in game['areas'][1:] if a['base']) +
                             sum(1 for p in game['players'][1:] if p['passive']), 4)
            tag = self.state_tag(room, 'alice')
            self.assertEqual(tag.get('HC'), '1234')
            self.assertEqual(len(tag.get('PTS').split(',')), 4)
            self.assertEqual(len(tag.get('SEL')), 8)
            players = next(t for t in parse(d._friendly_game_tags(room, 'alice'))
                           if t.tag == 'PLAYERS')
            self.assertEqual(len(players.get('YOU').split(',')), 4)
            self.assertIsNotNone(players.get('P4'))

    def test_phone_client_keeps_matches_at_three_players(self):
        settings = dict(d._settings(), match_players=4)
        with mock.patch.object(d, '_settings', return_value=settings):
            d.sessions['web'] = {'legacy_client': False}
            d.sessions['phone'] = {'legacy_client': True}
            self.addCleanup(d.sessions.pop, 'web', None)
            self.addCleanup(d.sessions.pop, 'phone', None)
            self.assertEqual(d._match_players(['web']), 4)
            self.assertEqual(d._match_players(['web', 'phone']), 3)

    def test_four_player_blitz_last_round_is_ordered_by_points(self):
        room = self.make_room('2', n=4)
        game = room['game']
        for slot, points in zip(range(1, 5), (500, 2000, 1000, 1500)):
            game['players'][slot]['points'] = points
        game['state'] = 4
        self.assertEqual(d._rotation_player(game, 4, 1), 2)
        self.assertEqual(game['rounds'][3], '2431')
        self.assertEqual(game['warorder'][12:], '2431')


class BuildingProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_data, self.old_accounts = d.DATA_DIR, d.ACCOUNTS_FILE
        d.DATA_DIR = self.temp.name
        d.ACCOUNTS_FILE = str(Path(self.temp.name) / 'accounts.json')

    def tearDown(self):
        d.DATA_DIR, d.ACCOUNTS_FILE = self.old_data, self.old_accounts
        self.temp.cleanup()

    def test_unlocked_account_sends_intact_building_unlock_flags(self):
        db = {'next_id': 1, 'accounts': {}}
        account = d._new_account(db, 'Builder', 'secret')
        d._save_accounts(db)
        xml = ET.fromstring(d.player_data({'user_id': str(account['id']),
                                           'name': 'Builder'}))
        self.assertEqual(xml.get('CASTLELEVEL'), '1,0')
        self.assertEqual(xml.get('XPPACK'), '0,1,0,100')
        self.assertEqual(xml.get('ULS').split(','), ['1'] * 21)
        self.assertEqual(len(xml.get('HFS').split('|')), 9)
        self.assertEqual(xml.get('FH').split(','), ['0'] * 12)
        self.assertEqual(xml.get('SOLDIERS'), '1')

    def test_locked_account_keeps_progression_locked(self):
        db = {'next_id': 1, 'accounts': {}}
        account = d._new_account(db, 'Locked', 'secret')
        account['buildings_unlocked'] = False
        d._save_accounts(db)
        xml = ET.fromstring(d.player_data({'user_id': str(account['id']),
                                           'name': 'Locked'}))
        self.assertEqual(xml.get('ULS').split(','), ['0'] * 21)



    def test_friendly_room_questions_follow_chosen_categories(self):
        game = d._new_match(1); game['qcats'] = d._parse_qcats('8')
        for _ in range(20):
            self.assertEqual(d._select_question(game).get('category'), 8)
            self.assertEqual(d._select_mc_question(game).get('category'), 8)
        game['qcats'] = d._parse_qcats('')
        cats = {d._select_question(game).get('category') for _ in range(80)}
        self.assertGreater(len(cats), 1)


if __name__ == '__main__':
    unittest.main()
