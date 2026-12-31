import json,tempfile,unittest
from pathlib import Path
import numpy as np
from src.simulation.generate import generate_dataset
from src.simulation.road_graph import haversine_m,speed_kmh
from src.localization.schema import RouteManifest,TravelMatrix

class SimulationTests(unittest.TestCase):
    def test_physical_speed_and_haversine(self):
        self.assertAlmostEqual(haversine_m((0,0),(0,1)),111195,delta=2)
        self.assertEqual(speed_kmh('primary','30'),30)
        self.assertEqual(speed_kmh('residential','50'),22)
    def test_small_connected_test_graph_reproducible_and_labeled(self):
        coords=np.array([(30+i*.005,31+j*.005) for i in range(6) for j in range(6)])
        rows=[];cols=[];cost=[]
        for i in range(len(coords)):
            for j in range(len(coords)):
                if i!=j and np.linalg.norm(coords[i]-coords[j])<.0051:
                    rows.append(i);cols.append(j);cost.append(90.)
        graph={'coords':coords,'rows':np.array(rows),'cols':np.array(cols),'base_seconds':np.array(cost)}
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/'a';b=Path(d)/'b'
            meta=generate_dataset(graph,a,routes=16,min_stops=3,max_stops=5,seed=4,osm_source='unit fixture')
            generate_dataset(graph,b,routes=16,min_stops=3,max_stops=5,seed=4,osm_source='unit fixture')
            self.assertEqual(meta['route_split_counts'],{'train':8,'val':4,'test':4})
            cases=json.loads((a/'cases.json').read_text())
            self.assertEqual(len(cases),16)
            for row in cases:
                manifest=RouteManifest.from_dict(json.loads((a/row['manifest']).read_text()))
                matrix=TravelMatrix.from_dict(json.loads((a/row['matrix']).read_text())).aligned(manifest.node_ids)
                self.assertEqual(manifest.source_kind,'simulation');self.assertEqual(matrix.source_kind,'simulation')
                self.assertTrue(np.isfinite(matrix.values).all())
                self.assertEqual((a/row['matrix']).read_bytes(),(b/row['matrix']).read_bytes())
            self.assertTrue((a/'packages.jsonl').is_file())
