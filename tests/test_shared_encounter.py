"""Part IX regression tests using anonymous, synthetic participants."""
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fused_round as f
import encounter
import skill_check


def scripted(*values):
    stream=iter(values)
    return f.using_dice(lambda sides:next(stream))


def event(target, hooks=None):
    return f.resolve_strike(f.Attacker('a',attack_bonus=30),target,
                            f.Strike('b'),f.STANCES['Guarded'],hooks)


class Shared(unittest.TestCase):
    def test_anatomy_and_clock(self):
        b=f.Defender('b',hp=101,no_head=True,no_neck=True)
        with scripted(20,19,3,1,4,6,5):
            result=event(b)
        self.assertEqual(result['crit_table']['location_rolls_d10'],[1,4,6])
        self.assertTrue(b.incapacitated)
        with scripted(7,3):
            self.assertFalse(event(b)['defense_rolled'])
        self.assertTrue(b.begin_own_turn())
        self.assertTrue(b.incapacitated)
        b.end_own_turn()
        self.assertFalse(b.incapacitated)

    def test_nonlethal_strike_keeps_rider_and_fury_packets_separate(self):
        for nonlethal_fury in (True, False):
            target = f.Defender('b', hp=30, dr=2, all_out=True)
            hooks = f.StrikeHooks(nonlethal_base=True, nonlethal_fury=nonlethal_fury,
                                  riders=lambda: [dict(applied=3)])
            with scripted(15, 8, 4):
                result = event(target, hooks)
            base = result['damage_after_dr']
            self.assertEqual(target.nonlethal, base + (4 if nonlethal_fury else 0))
            self.assertEqual(result['nonlethal_damage'], target.nonlethal)
            self.assertEqual(target.hp, 27 if nonlethal_fury else 23)

    def test_interrupt(self):
        b=f.Defender('b')
        b.begin_own_turn()
        b.apply_critical_turn_loss()
        b.end_own_turn()
        self.assertTrue(b.begin_own_turn())
        b.end_own_turn()
        self.assertFalse(b.incapacitated)

    def test_limbs_and_immunity(self):
        for n,expected in [(50,'wound'),(51,'crippled')]:
            self.assertEqual(f.critical_consequence('Leg',6,n,101,False)['effect'],expected)
        b=f.Defender('b',hp=8,max_hp=12)
        with scripted(20,18,3,9,6):
            event(b)
        self.assertEqual(b.crippled,['Leg'])
        self.assertFalse(b.incapacitated)
        self.assertEqual(f.critical_consequence('Head',5,20,30,True)['effect'],'none')
        with scripted(20,1,1,1):
            self.assertTrue(event(f.Defender('b',critical_immune=True))['defended'])

    def test_seed_and_cleanup(self):
        with scripted(4,6):
            self.assertEqual(f.roll_die(6),4)
            with self.assertRaises(RuntimeError):
                with f.seeded(2):
                    f.roll_die(20)
                    raise RuntimeError()
            self.assertEqual(f.roll_die(6),6)
        with skill_check.using_dice(lambda sides:8):
            self.assertTrue(skill_check.check_35e('test',9,1)['success'])

    def test_hooks_are_local(self):
        b=f.Defender('b',hp=50)
        def change(x,t):
            t.ac=14
            return x
        h=f.StrikeHooks(before=change,rating=lambda:2,damage=lambda n,r:(n+3,r))
        with scripted(10,4,4,4,2):
            self.assertEqual(event(b,h)['damage_dealt'],5)
        self.assertEqual((b.ac,b.defense_value,b.hp),(10,10,45))
        with scripted(10):
            self.assertEqual(event(b,f.StrikeHooks(phase_miss=lambda:True))['result'],'phase')

    def test_resume_and_expiry(self):
        turns=[dict(attacker=dict(name='a'),targets=['b']),
               dict(attacker=dict(name='b'),targets=['a']),
               dict(attacker=dict(name='a'),targets=['b'])]
        data=dict(seed=17,state=[dict(name='a',incapacitated=True,hp=100),
                                dict(name='b',hp=100)],turns=turns)
        # The Python roster rollback; test_encounter_kernel runs the same on the kernel.
        run=lambda d: encounter.resolve_encounter(d, python=True)
        whole=run(data)
        first=run(dict(data,turns=turns[:1]))
        self.assertTrue(first['events'][0]['turn_skipped'])
        self.assertFalse(first['events'][0]['dice'])
        rest=run(dict(json.loads(json.dumps(first)),turns=turns[1:]))
        self.assertEqual(whole['events'],first['events']+rest['events'])
        self.assertEqual(whole['state'],rest['state'])
        self.assertEqual(run(data),whole)

    def test_stance(self):
        b=f.Defender('b')
        b.begin_own_turn()
        b.declare_stance('Defensive')
        b.end_own_turn()
        self.assertEqual(b.defense_value,12)
        b.begin_own_turn()
        self.assertEqual(b.defense_value,10)

    def test_validation(self):
        with self.assertRaises(ValueError):
            encounter.resolve_encounter(dict(state=[dict(name='a')]*2,turns=[]),python=True)

    def test_factory_and_shared_skill_stream(self):
        # Hooks stay a fused_round primitive: the encounter runner runs on the
        # roster turn, which cannot call Python callbacks, and refuses them.
        def choose(actor, target, strike):
            skill_check.check_35e("fixture", 10)
            return f.StrikeHooks()
        data=dict(seed=19,attacker=dict(name='a'),targets=[dict(name='b')])
        first=f.resolve_round(data,hooks=choose)
        self.assertEqual(first,f.resolve_round(data,hooks=choose))
        self.assertIn('initial_d20',first['strike_log'][0])
        encounter_data=dict(seed=19,state=[dict(name='a'),dict(name='b')],
                            turns=[dict(attacker=dict(name='a'),targets=['b'])])
        for python in (True, False):
            with self.assertRaisesRegex(NotImplementedError,'hooks'):
                encounter.resolve_encounter(encounter_data,hooks=choose,python=python)

    def test_critical_persists_in_json(self):
        data=dict(attacker=dict(name='a',attack_bonus=30),targets=[dict(name='b',hp=101)])
        with scripted(20,20,2,5,6):
            result=f.resolve_round(data)
        state=json.loads(json.dumps(result['defenders']['b']))
        self.assertTrue(state['incapacitated'])
        self.assertEqual(state['max_hp'],101)
        skipped=f.resolve_round(dict(attacker=dict(name='b'),attacker_state=state,targets=[]))
        self.assertTrue(skipped['turn_skipped'])
        self.assertFalse(skipped['attacker_state']['incapacitated'])
