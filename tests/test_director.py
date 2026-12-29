import time
import unittest
from types import SimpleNamespace

from personal_ai.director import direct, rule_tag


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
        self.assertEqual(out, "[warm and natural] Hello, how are you today?")

    def test_broken_provider_falls_back_instantly(self):
        out = direct("I am sorry I missed it.", BrokenProvider(),
                     timeout=0.3)
        self.assertEqual(out, "[quietly emotional] I am sorry I missed it.")

    def test_one_steady_tone_no_mid_text_switches(self):
        out = direct("Hello there. We won! Bye now.", FastProvider(),
                     timeout=2)
        self.assertEqual(out.count("["), 1)
        self.assertTrue(out.startswith("[calm] "))
        self.assertIn("Hello there. We won! Bye now.", out)

    def test_rule_tag_single_tag_and_strips_old_tags(self):
        out = rule_tag("[happy] Great news! [sad] But I miss you. Really?")
        self.assertEqual(out.count("["), 1)
        self.assertTrue(out.startswith("["))
        self.assertIn("Great news! But I miss you. Really?", out)

    def test_no_provider_is_instant_local(self):
        start = time.monotonic()
        out = direct("See you tomorrow morning.")
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(out, "[warm and natural] See you tomorrow morning.")


if __name__ == "__main__":
    unittest.main()
