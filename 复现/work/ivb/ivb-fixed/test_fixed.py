import csv
import json
from pathlib import Path
import tempfile
import unittest

from analyze_fixed import physical_audit, semantic_compare, semantic_index
from analyze_diagnostics import Run, tracker_vehicle_mapping, interference_rows


class FixtureRun:
    def __init__(self, directory, candidates, generated=()):
        self.path = Path(directory); self.path.mkdir(parents=True)
        self.meta = {'configured_vehicles': {'veh1': 'NR-V2X', 'veh2': 'DSRC'}}
        self.write('interference.csv', candidates)
        if generated: self.write('generated_messages.csv', generated)

    def write(self, name, entries):
        with (self.path / name).open('w') as f:
            writer = csv.DictWriter(f, fieldnames=list(entries[0]))
            writer.writeheader(); writer.writerows(entries)

    def active(self, tx, rx, t): return True
    def vehicle(self, node): return {'1': 'veh1', '2': 'veh2'}.get(node)
    def frequent_links(self): return set()
    def frequent_receivers(self): return set()
    def geom(self, tx, rx, t): return None


def candidate(time='1000', message='2:1:100', physical='1', included='1', rx='veh1'):
    return dict(time_ns=time, direction='DSRC-to-NR', tx='veh2', rx=rx,
        duration_ns='100', message_id=message, message_attempt='0', physical_id=physical,
        payload_hash='900', included=included)


class FixedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)

    def tearDown(self): self.tmp.cleanup()

    def test_csma_jitter_matches_by_generation_but_other_messages_do_not(self):
        b = FixtureRun(self.root / 'B', [candidate()])
        c = FixtureRun(self.root / 'C', [candidate(time='2000', included='0'),
            candidate(time='1000', message='2:1:101', physical='2')])
        data = semantic_compare(b, c)
        self.assertEqual(data['coverage']['matched'], 1)
        self.assertEqual(data['coverage']['C_unmatched_tagged'], 1)
        self.assertEqual(data['coverage']['exact_time'], 0)
        self.assertEqual(data['timing']['max_abs_ns'], 1000)
        self.assertEqual(data['metrics'][0]['dr_all_matched'], 1)

    def test_logical_identity_does_not_claim_equal_payload(self):
        b = FixtureRun(self.root / 'B', [candidate()],
            [dict(message_id='2:1:100', application_hash='1')])
        c = FixtureRun(self.root / 'C', [candidate()],
            [dict(message_id='2:1:100', application_hash='2')])
        data = semantic_compare(b, c)
        self.assertEqual(data['coverage']['matched'], 1)
        self.assertEqual(data['coverage']['same_application_payload'], 0)
        self.assertEqual(next(m for m in data['metrics'] if m['subset']=='same_application_payload')['matched'], 0)

    def test_repeated_injection_is_rejected_not_deduplicated(self):
        run = FixtureRun(self.root / 'run', [candidate(), candidate()])
        with self.assertRaisesRegex(ValueError, 'Repeated physical'):
            semantic_index(run)

    def test_ambiguous_attempt_is_rejected(self):
        run = FixtureRun(self.root / 'run', [candidate(), candidate(physical='2')])
        with self.assertRaisesRegex(ValueError, 'Ambiguous logical'):
            semantic_index(run)

    def test_dispatch_is_checked_against_configured_receiver_population(self):
        run = FixtureRun(self.root / 'run', [candidate()])
        run.write('dispatch.csv', [dict(time_ns='1000', direction='DSRC-to-NR', tx_node='2',
            physical_id='1', message_id='2:1:100', message_attempt='0', duration_ns='100')])
        self.assertEqual(physical_audit(run)['max_copies_per_transmission_receiver'], 1)
        with self.assertRaisesRegex(ValueError, 'Missing/extra'):
            physical_audit(run, {'veh1':'NR-V2X', 'veh3':'NR-V2X', 'veh2':'DSRC'})

    def test_enter_and_exit_boundaries(self):
        run=Run.__new__(Run)
        run.by_vehicle={'veh1':{'time_ns':'10'},'veh2':{'time_ns':'0'}}
        run.exits={'veh1':20}
        self.assertFalse(run.active('veh1','veh2',9))
        self.assertTrue(run.active('veh1','veh2',10))
        self.assertTrue(run.active('veh1','veh2',19))
        self.assertFalse(run.active('veh1','veh2',20))

    def test_tracker_slots_follow_recorded_nodes_not_numeric_vehicle_order(self):
        configured = {'veh1':'NR-V2X','veh3':'NR-V2X','veh2':'DSRC','veh4':'DSRC'}
        nodes = [dict(node=str(n), vehicle=v, technology=configured[v]) for n,v in
                 ((3,'veh3'),(4,'veh1'),(5,'veh4'),(6,'veh2'))]
        mapping = tracker_vehicle_mapping(nodes, configured)
        self.assertEqual(mapping, {'veh1':'veh3','veh3':'veh1','veh2':'veh4','veh4':'veh2'})
        run = FixtureRun(self.root / 'mapped', [candidate()])
        raw = (run.path / 'interference.csv').read_bytes()
        run.tracker_vehicle_labels = mapping
        row = next(interference_rows(run))
        self.assertEqual((row['tx'],row['rx']), ('veh4','veh3'))
        self.assertEqual((run.path / 'interference.csv').read_bytes(), raw)

    def test_reordered_partial_population_is_not_guessed(self):
        with self.assertRaisesRegex(ValueError, 'partial'):
            tracker_vehicle_mapping([dict(node='3',vehicle='veh3',technology='NR-V2X')],
                                    {'veh1':'NR-V2X','veh3':'NR-V2X'})

    def test_receiver_group_uses_same_technology_links(self):
        run=Run.__new__(Run);run.exits={}
        run.by_vehicle={f'veh{i}':{'time_ns':'0','technology':'NR' if i<4 else 'DSRC'} for i in range(1,5)}
        run.geometry={('veh1','veh2'):[(i,{'classification':kind}) for i,kind in
            enumerate(('NLOSv','LOS','NLOSv','LOS'),1)],
            ('veh4','veh3'):[(i,{'classification':'NLOSv'}) for i in range(1,5)]}
        self.assertEqual(run.frequent_receivers(.1),{'veh2'})
        self.assertEqual(run.frequent_receivers(.6),set())


if __name__ == '__main__': unittest.main()
