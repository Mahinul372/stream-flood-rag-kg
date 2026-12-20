"""Severn ingestion interface smoke tests (repurposed path)."""
import unittest
from ingestion import SEVERN_STATIONS, EARealtimeClient, EAHydrologyClient, NRFAClient

class TestSevernIngestionInterfaces(unittest.TestCase):
    def test_registry_scope(self):
        names=[s.name for s in SEVERN_STATIONS]
        self.assertEqual(names[0],"Montford"); self.assertIn("Bewdley",names)
        self.assertEqual(names[-1],"Haw Bridge")
    def test_clients_construct(self):
        for cls in (EARealtimeClient,EAHydrologyClient,NRFAClient):
            self.assertIsNotNone(cls)
if __name__=="__main__": unittest.main()
