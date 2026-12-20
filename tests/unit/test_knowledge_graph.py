"""Severn knowledge-graph smoke tests (repurposed path)."""
import json, unittest
from pathlib import Path
class TestSevernGraph(unittest.TestCase):
    def test_seed_counts(self):
        seed=json.loads(Path("knowledge_graph/seed.json").read_text())
        nodes=seed.get("nodes",[]); edges=seed.get("edges",[])
        self.assertGreaterEqual(len(nodes),50); self.assertGreaterEqual(len(edges),100)
if __name__=="__main__": unittest.main()
