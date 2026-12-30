import time
import unittest
from types import SimpleNamespace

from personal_ai.director import anchor_steady, direct, rule_tag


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
