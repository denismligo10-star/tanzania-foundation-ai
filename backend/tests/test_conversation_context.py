import unittest
from types import SimpleNamespace

from conversation_context import (
    build_chat_prompt,
    encode_bounded_prompt,
    is_contextual_follow_up,
)


class FakeTokenizer:
    def encode(self, text):
        return SimpleNamespace(ids=list(range(len(text.split()))))


class ConversationContextTests(unittest.TestCase):
    def test_first_message_has_explicit_assistant_boundary_and_swahili_policy(self):
        prompt = build_chat_prompt("Habari", [], "sw")
        self.assertIn("Jibu kwa Kiswahili pekee", prompt)
        self.assertIn("User: Habari", prompt)
        self.assertTrue(prompt.endswith("Assistant:"))

    def test_english_policy_is_explicit_and_kept_with_history(self):
        history = [
            SimpleNamespace(role="user", content="What is AI?"),
            SimpleNamespace(role="assistant", content="AI is a field of computing."),
        ]
        prompt = build_chat_prompt("Explain more", history, "en")
        self.assertIn("Respond in English only", prompt)
        self.assertIn("User: What is AI?", prompt)
        self.assertTrue(prompt.endswith("Assistant:"))

    def test_single_history_turn_keeps_selected_language_policy(self):
        history = [SimpleNamespace(role="user", content="What is Tanzania?")]
        english_prompt = build_chat_prompt("Explain more", history, "en")
        swahili_prompt = build_chat_prompt("Eleza zaidi", history, "sw")
        self.assertIn("Respond in English only", english_prompt)
        self.assertIn("User: What is Tanzania?", english_prompt)
        self.assertIn("User: Explain more", english_prompt)
        self.assertIn("Jibu kwa Kiswahili pekee", swahili_prompt)
        self.assertIn("User: Eleza zaidi", swahili_prompt)
        self.assertTrue(english_prompt.endswith("Assistant:"))
        self.assertTrue(swahili_prompt.endswith("Assistant:"))

    def test_unknown_language_falls_back_to_swahili(self):
        prompt = build_chat_prompt("Habari", [], "fr")
        self.assertIn("Jibu kwa Kiswahili pekee", prompt)

    def test_second_question_contains_first_exchange(self):
        history = [
            SimpleNamespace(role="user", content="Mji mkuu wa Tanzania ni upi?"),
            SimpleNamespace(role="assistant", content="Dodoma."),
        ]
        prompt = build_chat_prompt("Una watu wangapi?", history)
        self.assertIn("User: Mji mkuu wa Tanzania ni upi?", prompt)
        self.assertIn("Assistant: Dodoma.", prompt)
        self.assertTrue(prompt.endswith("Assistant:"))

    def test_swahili_follow_up_is_anchored(self):
        history = [
            SimpleNamespace(role="user", content="Eleza AI."),
            SimpleNamespace(role="assistant", content="AI ni teknolojia..."),
        ]
        prompt = build_chat_prompt("Eleza zaidi", history)
        self.assertIn("immediately preceding conversation", prompt)
        self.assertIn("use the earlier details", prompt)
        self.assertIn("User: Eleza zaidi", prompt)

    def test_english_follow_up_is_anchored(self):
        self.assertTrue(is_contextual_follow_up("Explain more, please"))
        self.assertTrue(is_contextual_follow_up("give an example"))
        self.assertFalse(is_contextual_follow_up("What is photosynthesis?"))

    def test_system_turns_are_not_sent_to_model_prompt(self):
        history = [
            SimpleNamespace(role="system", content="secret"),
            SimpleNamespace(role="user", content="Question"),
        ]
        prompt = build_chat_prompt("Follow up", history)
        self.assertNotIn("secret", prompt)

    def test_prompt_tokens_are_bounded_and_keep_newest_tokens(self):
        ids = encode_bounded_prompt(FakeTokenizer(), "one two three four five", 4)
        self.assertEqual(ids, [2, 3, 4])


if __name__ == "__main__":
    unittest.main()
