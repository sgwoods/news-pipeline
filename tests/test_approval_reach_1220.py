"""12-20: the release-window job 20261220-122525 waited from 12:25 past 19:00. The phone link never went out
(no phone_sent, no phone_check in the job file), but the runner still showed only the short 90 s Mac dialog every
20 minutes, as if the phone had it; Steven, at the Mac: "I dont see a dialog". An approval must always reach him:
no phone link today -> the long dialog, and the reason is in the job file and on the home page's Needs you."""
import datetime as dt
import json

from pipeline import home, ntfy, runner

from tests.test_runner import Base

NOON = dt.datetime(2026, 12, 20, 12, 25)
KEY = lambda: b"k" * 32  # noqa: E731


class FailingPhone:
    def __init__(self, result=False, works=False):
        self.result, self.works, self.sent = result, works, []

    def send(self, jid, nonce, title, summary):
        self.sent.append(jid)
        if self.works:
            return True
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def poll(self, ids):
        return {}


class Reach(Base):
    def make4(self, ph, seconds, now=NOON):
        return runner.Runner(self.root, self.dev, self.local, now=lambda: now,
                             ask=lambda j, s, *a: seconds.append(a) or "timeout", notify=None,
                             busy=lambda: False, sent_today=lambda: True, key=KEY,
                             phone=runner.Phone(ph.send, ph.poll, kind="ntfy"))

    def test_send_refused_gives_the_long_dialog_and_says_why(self):
        ph, seconds = FailingPhone(result=False), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.assertEqual(self.make4(ph, seconds).run_job(p), "waiting")
        self.assertEqual(seconds, [()])                      # ask(job, summary): the default DIALOG_SHOWN, not 90 s
        w = runner.qdir(self.root, "waiting") / p.name
        j = json.loads(w.read_text())
        self.assertNotIn("phone_sent", j)
        self.assertTrue(j["phone_check"]["result"].startswith("phone link not sent: "))
        self.assertIn("refused", j["phone_check"]["result"])

    def test_send_that_raises_keeps_the_reason(self):
        ph, seconds = FailingPhone(result=RuntimeError("ntfy answered HTTP 429 (rate limited)")), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        self.assertEqual(seconds, [()])
        j = json.loads((runner.qdir(self.root, "waiting") / p.name).read_text())
        self.assertIn("HTTP 429", j["phone_check"]["result"])

    def test_reprompt_after_failure_is_long_again_and_retries_the_send(self):
        ph, seconds = FailingPhone(), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        w = runner.qdir(self.root, "waiting") / p.name
        self.assertEqual(self.make4(ph, seconds, NOON + dt.timedelta(minutes=1)).run_job(w), "waiting")
        self.assertEqual(len(seconds), 1)                    # ticking between prompts is unchanged
        self.make4(ph, seconds, NOON + dt.timedelta(minutes=21)).run_job(w)
        self.assertEqual(seconds, [(), ()])
        self.assertEqual(len(ph.sent), 3)                    # the send is tried again on each tick

    def test_once_the_send_works_the_dialog_is_short_again(self):
        ph, seconds = FailingPhone(), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        w = runner.qdir(self.root, "waiting") / p.name
        ph.works = True
        self.make4(ph, seconds, NOON + dt.timedelta(minutes=21)).run_job(w)
        self.assertEqual(seconds, [(), (runner.PHONE_DIALOG,)])
        j = json.loads(w.read_text())
        self.assertEqual(j["phone_sent"], "2026-12-20")
        self.assertEqual(j["phone_check"]["result"], "no answer yet")

    def test_yesterdays_link_does_not_count(self):
        ph, seconds = FailingPhone(), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        raw = json.loads(p.read_text())
        p.write_text(json.dumps({**raw, "phone_sent": "2026-12-19"}))
        self.make4(ph, seconds).run_job(p)
        self.assertEqual(seconds, [()])

    def test_fields_survive_the_move_to_waiting(self):
        ph, seconds = FailingPhone(works=True), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        j = json.loads((runner.qdir(self.root, "waiting") / p.name).read_text())
        self.assertEqual((j["phone_sent"], j["phone_check"]["result"]), ("2026-12-20", "no answer yet"))
        self.assertEqual(seconds, [(runner.PHONE_DIALOG,)])

    def test_needs_you_says_the_phone_has_nothing(self):
        ph, seconds = FailingPhone(result=RuntimeError("ConnectError: timed out")), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        texts = [n["text"] for n in home.needs(self.root, {}, "2026-12-20") if "Approval waiting" in n["text"]]
        self.assertEqual(len(texts), 1)
        self.assertIn("phone link not sent: RuntimeError: ConnectError: timed out", texts[0])

    def test_needs_you_is_plain_when_the_link_went_out(self):
        ph, seconds = FailingPhone(works=True), []
        p = self.queue("release-window", {"reason": "Sunday push 2"})
        self.make4(ph, seconds).run_job(p)
        texts = [n["text"] for n in home.needs(self.root, {}, "2026-12-20") if "Approval waiting" in n["text"]]
        self.assertEqual(texts, ["Approval waiting: release-window (j-release-window)"])


class NtfyReasons(Base):
    def test_no_topics_is_a_reason_not_a_silent_false(self):
        from unittest import mock
        with mock.patch.object(ntfy, "topics", return_value=("", "")):
            with self.assertRaises(RuntimeError) as c:
                ntfy.send_approval("j1", "ab" * 10, "release-window x", "s")
        self.assertIn("ntfy-setup", str(c.exception))

    def test_failure_reason_never_names_the_topic(self):
        from unittest import mock

        def post(url, payload):
            raise RuntimeError(f"bad request to {url}/{payload['topic']}")
        with mock.patch.object(ntfy, "topics", return_value=("aib-secret-topic", "aib-secret-reply")):
            with self.assertRaises(RuntimeError) as c:
                ntfy.send_approval("j1", "ab" * 10, "release-window x", "s", post=post)
        self.assertNotIn("aib-secret", str(c.exception))
        self.assertIn("<topic>", str(c.exception))


if __name__ == "__main__":
    import unittest
    unittest.main()
