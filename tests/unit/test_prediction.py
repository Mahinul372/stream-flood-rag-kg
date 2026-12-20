"""Severn prediction smoke tests (repurposed path)."""
import unittest
from prediction import LABEL_NAMES, evaluate_label_gate, persistence_score
class TestSevernPrediction(unittest.TestCase):
    def test_labels(self):
        self.assertTrue(any("bankfull" in n for n in LABEL_NAMES))
    def test_gate_and_baseline(self):
        self.assertIsNotNone(evaluate_label_gate)
        self.assertIsNotNone(persistence_score)
if __name__=="__main__": unittest.main()
