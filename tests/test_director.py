import time
import unittest
from types import SimpleNamespace

from personal_ai.director import apply_pace, anchor_steady, preserves, direct, rule_tag


class SlowProvider:
    name = "openrouter"

    def reply(self, *_args):
        time.sleep(30)  # free-tier queue hang
        return SimpleNamespace(text="[happy] too late")


class FastProvider:
    name = "openrouter"

    def reply(self, *_args):
        return SimpleNamespace(
            text="[calm] Hello there. [excited] We won! [sighs] Bye now.")


class BrokenProvider:
    name = "openrouter"

    def reply(self, *_args):
        raise RuntimeError("queue down")


class DirectorTests(unittest.TestCase):
    def test_slow_provider_falls_back_fast(self):
        start = time.monotonic()
        out = direct("Hello, how are you today?", SlowProvider(),
                     timeout=0.3)
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(out, "[warm and natural, steady and natural, same voice and tuning throughout] Hello, how are you today?")

    def test_broken_provider_falls_back_instantly(self):
        out = direct("I am sorry I missed it.", BrokenProvider(),
                     timeout=0.3)
        self.assertEqual(out, "[quietly emotional, steady and natural, same voice and tuning throughout] I am sorry I missed it.")

    def test_one_steady_tone_no_mid_text_switches(self):
        out = direct("Hello there. We won! Bye now.", FastProvider(),
                     timeout=2)
        # One steady tone; the provider's mid-text switch drops, its
        # sigh cue stays softened with a return to the same tuning.
        self.assertNotIn("excited", out)
        self.assertTrue(out.startswith("[calm, steady and natural"))
        self.assertIn("[soft sigh] [same steady natural voice] Bye now.", out)
        self.assertIn("Hello there. We won!", out)

    def test_rule_tag_preserves_user_tags_steadily(self):
        out = rule_tag("[happy] Great news! [sad] But I miss you. Really?")
        self.assertTrue(out.startswith(
            "[happy, steady and natural, same voice and tuning throughout]"))
        self.assertIn("[sad, in the same steady natural voice] But", out)
        self.assertIn("Great news!", out)

    def test_no_provider_is_instant_local(self):
        start = time.monotonic()
        out = direct("See you tomorrow morning.")
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(out, "[warm and natural, steady and natural, same voice and tuning throughout] See you tomorrow morning.")


    def test_cues_softened_in_place_with_return_to_tuning(self):
        out = rule_tag("I am sorry [long break] I missed it "
                       "[chuckling] really [quick pause] listen")
        self.assertIn("[long pause] [same steady natural voice] I missed", out)
        self.assertIn("[soft chuckle] [same steady natural voice] really", out)
        self.assertIn("[short pause] [same steady natural voice] listen", out)
        self.assertTrue(out.startswith("[quietly emotional, steady"))

    def test_every_tag_matches_steady_voice(self):
        out = anchor_steady("Hello [shouting] listen [excited] now")
        self.assertTrue(out.startswith("[steady and natural"))
        self.assertIn("[firmly, in the same steady natural voice]", out)
        self.assertIn("[excited, in the same steady natural voice]", out)

    def test_anchor_plain_untouched_and_idempotent(self):
        self.assertEqual(anchor_steady("Plain words only."),
                         "Plain words only.")
        once = anchor_steady("[warm] Hi [sighing] there [long pause] bye")
        self.assertEqual(anchor_steady(once), once)


if __name__ == "__main__":
    unittest.main()

class PunctuationDistributionTests(unittest.TestCase):
    def test_commas_pause_stop_distributed_not_clustered(self):
        out = rule_tag(
            "Well I don’t know if you truly mean to make me angry or "
            "not but you still haven’t done what I asked you to do "
            "that was supposed to make me happy")
        self.assertIn("Well, I don’t know", out)
        self.assertIn("or not, [short pause]", out)
        self.assertTrue(out.endswith("make me happy."))
        # Inserted cue sits mid-message, not clustered with tone tag.
        self.assertGreater(out.index("[short pause]"), 60)

    def test_question_mark_and_short_phrase_untouched(self):
        self.assertTrue(rule_tag("Why do you love getting me angry")
                        .endswith("angry?"))
        self.assertIn("fish and chips.", rule_tag("fish and chips"))

    def test_existing_punctuation_and_words_preserved(self):
        out = rule_tag("Hello, how are you today?")
        self.assertIn("Hello, how are you today?", out)
        self.assertNotIn(",,", out)

    def test_tags_spread_across_long_message(self):
        out = rule_tag(
            "I am sorry I missed your call yesterday. I was busy all "
            "day and I could not answer because my phone was dead and "
            "I only saw your message this morning when I woke up")
        positions = [m.start() for m in __import__("re").finditer(
            r"\[(?:short pause|pause|soft sigh)\]", out)]
        self.assertGreaterEqual(len(positions), 2)
        self.assertGreater(positions[-1] - positions[0], 40)


class PaceTests(unittest.TestCase):
    TEXT = ("Well I do not know if you truly mean to make me angry "
            "or not but you still have not done what I asked and that "
            "was supposed to make me happy because I waited a long "
            "time and I told you many times before today")

    def test_calm_slow_distributes_pauses_and_breaths(self):
        out = apply_pace(self.TEXT, -3)
        self.assertIn("very calm and gentle", out)
        self.assertGreaterEqual(out.count("[long pause]") + out.count("[deep breath]"), 2)
        self.assertTrue(preserves(self.TEXT, out))

    def test_fast_fluent_thins_pauses(self):
        tagged = "[warm] Hello there [long pause] my friend [pause] how are you [long pause] today now"
        out = apply_pace(tagged, 3)
        self.assertIn("speaking fast and smoothly", out)
        self.assertNotIn("[long pause]", out)
        self.assertLess(out.count("[short pause]"), 3)

    def test_natural_unchanged_and_words_preserved(self):
        self.assertEqual(apply_pace(self.TEXT, 0), self.TEXT)
        for pace in (-2, -0.5, 0.5, 2):
            self.assertTrue(preserves(self.TEXT, apply_pace(self.TEXT, pace)))
