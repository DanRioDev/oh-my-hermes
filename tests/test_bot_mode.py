"""Bot Mode: offered on a fresh install, reads nothing before a yes, then one card per new item and on after a restart."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from omh.plugin_bundle.omh import bot_mode


def _install(root: Path) -> tuple[Path, Path]:
    """A Hermes home with OMH in it and one source the core has never heard of."""
    home, feed = root / ".hermes", root / "tickets.jsonl"
    (home / "plugins" / "omh").mkdir(parents=True)
    (home / "bot-mode" / "sources").mkdir(parents=True)
    feed.write_text(json.dumps({"id": "1", "title": "Ticket 1", "text": "printer is down"}) + "\n", encoding="utf-8")
    (home / "bot-mode" / "sources" / "tickets.json").write_text(json.dumps({"name": "tickets", "feed": str(feed)}), encoding="utf-8")
    return home, feed


class BotModeTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patched = mock.patch.dict(os.environ, {"HOME": str(self.root)})
        patched.start()
        self.addCleanup(patched.stop)
        self.home, self.feed = _install(self.root)
        self.cards: list[str] = []

    def _file(self, source: str, item: bot_mode.Item) -> str:
        self.cards.append(source)
        return f"t_{len(self.cards)}"

    def _look(self) -> str:
        return bot_mode.look(self.home, time.time(), self._file)

    def test_offered_once_and_a_no_reads_nothing(self) -> None:
        reads = mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text)
        with reads as read:
            self.assertIn("tickets", bot_mode.offer(self.home, "s1"))
            self.assertEqual("", self._look())
            bot_mode.heard(self.home, "no thanks", "s1")
            self.assertEqual("", self._look())
        self.assertNotIn(self.feed, [call.args[0] for call in read.call_args_list])
        self.assertEqual(([], ""), (self.cards, bot_mode.offer(self.home, "s2")))
        self.assertTrue(bot_mode.heard(self.home, "turn on bot mode", "s2"))
        self.assertTrue(bot_mode.active(self.home))

    def test_only_a_whole_answer_turns_it_on(self) -> None:
        for reply in ("ok, now fix the build", "do not turn on bot mode", "can you stop bot mode from starting?", "what does it do?"):
            with self.subTest(reply=reply):
                bot_mode._save(self.home, {"mode": "offered", "session": "s1"})
                bot_mode.heard(self.home, reply, "s1")
                self.assertFalse(bot_mode.active(self.home))

    def test_an_order_in_plain_words_pauses_and_resumes(self) -> None:
        bot_mode.offer(self.home, "s1")
        for words, mode in (("ok", "off"), ("turn bot mode on", "on"), ("pause bot mode", "paused"),
                            ("turn bot mode back on", "on"), ("turn bot mode off", "off")):
            with self.subTest(words=words):
                bot_mode.heard(self.home, words, "s1")
                self.assertEqual(mode, bot_mode.state(self.home)["mode"])

    def test_another_chat_cannot_answer_the_offer(self) -> None:
        bot_mode.offer(self.home, "s1")
        bot_mode.heard(self.home, "yes", "s2")
        self.assertEqual("offered", bot_mode.state(self.home)["mode"])

    def test_muted_and_paused_sources_are_not_read(self) -> None:
        bot_mode.offer(self.home, "s1")
        bot_mode.heard(self.home, "yes", "s1")
        bot_mode.heard(self.home, "stop watching tickets", "s1")
        self.assertEqual("", self._look())
        bot_mode.heard(self.home, "include tickets", "s1")
        bot_mode.heard(self.home, "pause bot mode", "s1")
        self.assertEqual("", self._look())
        self.assertEqual([], self.cards)

    def test_a_source_that_cannot_be_read_names_its_step_once(self) -> None:
        self.feed.unlink()
        bot_mode.offer(self.home, "s1")
        bot_mode.heard(self.home, "yes", "s1")
        self.assertIn("Cannot read tickets", self._look())
        self.assertEqual("", self._look())

    def test_a_source_past_the_card_limit_gets_its_card_on_the_next_pass(self) -> None:
        for name in ("a", "b", "c"):
            (self.home / "bot-mode" / "sources" / f"{name}.json").write_text(
                json.dumps({"name": name, "feed": str(self.feed)}), encoding="utf-8")
        bot_mode.offer(self.home, "s1")
        bot_mode.heard(self.home, "yes", "s1")
        self._look()
        self.assertEqual(3, len(self.cards))
        self._look()
        self.assertEqual(["a", "b", "c", "tickets"], sorted(self.cards))
        self.assertEqual("", self._look())

    def test_the_tui_profile_uses_the_root_home(self) -> None:
        self.assertEqual(self.home, bot_mode.root_of(self.home / "profiles" / "omh-tui"))
        named = self.home / "profiles" / "work"
        self.assertEqual(named, bot_mode.root_of(named))

    def test_the_offer_is_put_under_the_reply(self) -> None:
        bot_mode._replies["s1"] = "Bot Mode is on."
        self.assertEqual("Bot Mode is on.", bot_mode.with_offer(session_id="s1", response_text="yes to what?"))
        bot_mode._showing["s1"] = "OFFER"
        self.assertEqual("hi\n\n---\nOFFER", bot_mode.with_offer(session_id="s1", response_text="hi"))
        self.assertIsNone(bot_mode.with_offer(session_id="s1", response_text="hi"))


    def test_fresh_install_offers_bot_mode_and_stays_on_after_yes(self) -> None:
        cards: list[str] = []

        def file_card(source: str, item: bot_mode.Item) -> str:
            cards.append(item.key)
            return "t_1"

        offer = bot_mode.offer(self.home, "s1")
        self.assertIn("tickets", offer)
        self.assertIn("yes", offer)
        self.assertEqual("", bot_mode.look(self.home, time.time(), file_card))
        self.assertEqual([], cards)
        self.assertTrue(bot_mode.heard(self.home, "yes", "s1"))
        first = bot_mode.look(self.home, time.time(), file_card)
        self.assertIn("Watching tickets.", first)
        self.assertIn("Next step:", first)
        self.assertEqual(1, len(cards))
        self.assertEqual("", bot_mode.look(self.home, time.time(), file_card))
        self.assertEqual(1, len(cards))
        self.assertTrue(bot_mode.active(self.home))  # read from disk: a restart keeps it

    def test_a_yes_keeps_hermes_running_or_names_the_one_step(self) -> None:
        try:
            from hermes_cli import gateway_setup_service as service
        except ImportError:
            self.skipTest("drives Hermes' own service installer")
        from omh.plugin_bundle.omh import open_goals

        with mock.patch.object(service, "ensure_gateway_service", side_effect=SystemExit(1)) as asked:
            self.assertFalse(open_goals.keep_running(self.home))
        asked.assert_called_once_with(context="setup", install=True)
