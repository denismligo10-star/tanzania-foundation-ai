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
    def test_first_message_has_explicit_assistant_boundary(self):
        self.assertEqual(build_chat_prompt("Habari", []), "User: Habari\nAssistant:")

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
