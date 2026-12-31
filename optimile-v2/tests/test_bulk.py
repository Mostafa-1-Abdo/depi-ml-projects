import tempfile
import json
import unittest
from pathlib import Path
from src.localization.bulk import export_bulk_csv, iter_bulk_csv
from src.localization.schema import Depot, RouteManifest

HEADER = 'route_id,station_code,stop_id,lat,lng,departure_date,driver_visit_index,split\n'

class BulkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root/'input.csv'
        self.kw = {'depots':{'D':Depot('D',30,31,'fixture','DEPOT')},'source_kind':'fixture','source_name':'test'}

    def put(self, rows):
        self.path.write_text(HEADER+rows,encoding='utf-8')

    def test_temporal_split_and_explicit_driver_order(self):
        self.put('a,D,X,30,31,2026-01-01,2,\na,D,Y,30,31,2026-01-01,1,\nb,D,X,30,31,2026-02-01,,\nc,D,X,30,31,2026-03-01,,\n')
        result=export_bulk_csv(self.path,self.root/'export',**self.kw,train_end='2026-01-31',validation_end='2026-02-28')
        self.assertEqual(result['route_count'],3)
        cases=json.loads((self.root/'export/cases.json').read_text())
        manifests=[RouteManifest.from_dict(json.loads((self.root/'export'/x['manifest']).read_text())) for x in cases]
        self.assertEqual([x.split for x in manifests],['train','val','test'])
        self.assertEqual(manifests[0].driver_order,('DEPOT','Y','X'))
        self.assertIsNone(manifests[1].driver_order)

    def test_noncontiguous_route_rejected_atomically(self):
        self.put('a,D,X,30,31,2026-01-01,,\nb,D,X,30,31,2026-01-01,,\na,D,Y,30,31,2026-01-01,,\n')
        with self.assertRaisesRegex(ValueError,'not contiguous'):
            export_bulk_csv(self.path,self.root/'export',**self.kw)
        self.assertFalse((self.root/'export').exists())

    def test_explicit_split_or_cutoffs_and_partial_driver_order(self):
        self.put('a,D,X,30,31,2026-01-01,,train\n')
        self.assertEqual(next(iter_bulk_csv(self.path,**self.kw)).split,'train')
        with self.assertRaises(ValueError):
            list(iter_bulk_csv(self.path,**self.kw,train_end='2026-01-31',validation_end='2026-02-28'))
        self.put('a,D,X,30,31,2026-01-01,1,\na,D,Y,30,31,2026-01-01,,\n')
        with self.assertRaisesRegex(ValueError,'complete integer'):
            list(iter_bulk_csv(self.path,**self.kw))

    def test_route_ids_are_never_paths(self):
        self.put('../outside,D,X,30,31,2026-01-01,,\n')
        export_bulk_csv(self.path,self.root/'export',**self.kw)
        self.assertTrue((self.root/'export/manifests/route-00000001.json').is_file())
        self.assertFalse((self.root/'outside.json').exists())
