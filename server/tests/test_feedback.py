"""Feedback form: storing, emailing, retrying and limits. Run from server/: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as server  # noqa: E402
from models import Feedback, db  # noqa: E402


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        server._feedback_times.clear()
        with server.app.app_context():
            db.session.query(Feedback).delete()
            db.session.commit()
        for target, name, value in [
            (server, "FEEDBACK_EMAIL", "owner@example.com"),
            (server, "RESEND_API_KEY", "test-key"),
        ]:
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Email in the request itself, so tests don't race the background thread
        thread = mock.patch.object(server.threading, "Thread", side_effect=lambda target, daemon: mock.Mock(start=target))
        thread.start()
        self.addCleanup(thread.stop)
        post = mock.patch.object(server.requests, "post", return_value=mock.Mock(ok=True))
        self.post = post.start()
        self.addCleanup(post.stop)

    def send(self, **data):
        return server.app.test_client().post("/api/feedback", json=data)

    def stored(self):
        with server.app.app_context():
            return [(f.message, f.emailed) for f in db.session.query(Feedback).order_by(Feedback.created_at)]

    def test_emails_the_owner_with_a_reply_address(self):
        self.assertEqual(self.send(message=" Hi ", email="a@b.co", platform="ios").json, {"status": "ok"})
        mail = self.post.call_args.kwargs["json"]
        self.assertEqual((mail["to"], mail["reply_to"]), (["owner@example.com"], "a@b.co"))
        self.assertIn("Hi", mail["text"])
        self.assertEqual(self.stored(), [("Hi", True)])

    def test_a_failed_email_is_kept_and_sent_with_the_next_one(self):
        self.post.return_value = mock.Mock(ok=False, status_code=500)
        self.assertEqual(self.send(message="one").status_code, 200)
        self.assertEqual(self.stored(), [("one", False)])
        self.post.return_value = mock.Mock(ok=True)
        self.send(message="two")
        self.assertEqual(self.stored(), [("one", True), ("two", True)])

    def test_stored_when_email_is_not_set_up(self):
        with mock.patch.object(server, "RESEND_API_KEY", ""):
            self.assertEqual(self.send(message="hi").status_code, 200)
        self.post.assert_not_called()
        self.assertEqual(self.stored(), [("hi", False)])

    def test_rejects_bad_input(self):
        for data in [{}, {"message": "  "}, {"message": "x" * 4001}, {"message": "x", "email": "a@b.co, c@d.co"},
                     {"message": "x", "email": "nope"}]:
            self.assertEqual(self.send(**data).status_code, 400, data)
        self.assertEqual(server.app.test_client().post("/api/feedback", json=["x"]).status_code, 400)
        self.assertEqual(self.stored(), [])

    def test_limits(self):
        codes = [self.send(message="x").status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])
        server._feedback_times.clear()
        with mock.patch.object(server, "FEEDBACK_DAILY_MAX", 5):
            self.assertEqual(self.send(message="x").status_code, 429)


if __name__ == "__main__":
    unittest.main()
