"""./np publish on its own retries a failed push like the daily run (12-10: one HTTP 408 and it gave up)."""
import unittest
from unittest import mock

import run


class Standalone(unittest.TestCase):
    def test_retries_then_succeeds(self):
        codes = [1, 0]
        with mock.patch.object(run, "cmd_publish", side_effect=lambda cfg: codes.pop(0)), \
                mock.patch.object(run, "wait_for_network", return_value=True):
            slept = []
            self.assertEqual(run._publish_standalone({"publish": {}}, sleep=slept.append), 0)
        self.assertEqual(slept, [600])                      # every 10 minutes, as the daily run

    def test_gives_up_when_the_budget_is_spent(self):
        with mock.patch.object(run, "cmd_publish", return_value=1), \
                mock.patch.object(run, "wait_for_network", return_value=True):
            self.assertEqual(run._publish_standalone({"publish": {"standalone_retry_minutes": 0}},
                                                     sleep=lambda s: None), 1)


if __name__ == "__main__":
    unittest.main()
