"""Severn RAG smoke tests (repurposed path)."""
import unittest
from rag.configurations import RetrievalConfig, build_all_configurations
class TestSevernRag(unittest.TestCase):
    def test_four_configurations(self):
        self.assertEqual(len(list(RetrievalConfig)),4)
        self.assertIsNotNone(build_all_configurations)
if __name__=="__main__": unittest.main()
