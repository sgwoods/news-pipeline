"""Outlet names from sources.yaml when the host belongs to one source (12-18: the chart of the day credited
theneuron.ai as "Theneuron")."""
import unittest

from pipeline import stages


class Registry(unittest.TestCase):
    def setUp(self):
        self.saved = stages._REGISTRY_NAMES
        stages._REGISTRY_NAMES = {"theneuron.ai": "The Neuron", "techcrunch.com": "TechCrunch AI"}

    def tearDown(self):
        stages._REGISTRY_NAMES = self.saved

    def test_registry_name_beats_the_domain(self):
        self.assertEqual(stages.outlet_name("https://www.theneuron.ai/news/mistral-5-nano-flash-powerful-ai-lower-costs/"),
                         "The Neuron")

    def test_fixed_names_still_first(self):
        self.assertEqual(stages.outlet_name("https://techcrunch.com/2026/12/17/x/"), "TechCrunch")

    def test_unknown_host_falls_back(self):
        self.assertEqual(stages.outlet_name("https://mistral.ai/news/mistral-5/"), "Mistral")


if __name__ == "__main__":
    unittest.main()
