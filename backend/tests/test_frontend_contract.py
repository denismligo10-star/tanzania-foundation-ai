import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")


class FrontendContractTests(unittest.TestCase):
    def test_boot_is_after_lexical_history_state(self):
        self.assertGreater(APP.rindex("\nstartNewChat();"), APP.index("const chatSearchInput ="))
        self.assertGreater(APP.rindex("\nstartNewChat();"), APP.index("let showArchivedChats ="))
        self.assertNotIn('loadTheme();\nrenderHistory();\nstartNewChat();', APP)

    def test_projects_control_follows_archive_inside_sidebar(self):
        archive = HTML.index('id="archiveFilter"')
        projects = HTML.index('id="projectsToggle"')
        sidebar_end = HTML.index('</aside>', HTML.index('<aside class="sidebar"'))
        self.assertGreater(projects, archive)
        self.assertLess(projects, sidebar_end)

    def test_workspace_resize_supports_pointer_keyboard_and_persistence(self):
        self.assertIn('id="rightPanelResize"', HTML)
        for feature in ['pointerdown', 'pointermove', 'pointerup', 'keydown', 'tfai_right_panel_width']:
            self.assertIn(feature, APP)

    def test_chat_api_payload_and_response_contract(self):
        for token in ['fetch(`${API_URL}/chat`', 'message: text,', 'history:', 'data.reply || data.response']:
            self.assertIn(token, APP)

    def test_conversation_language_is_selected_sent_and_persisted(self):
        for token in [
            'id="conversationLanguage"',
            'language: getConversationLanguage()',
            'language: chat.language === "en" ? "en" : "sw"',
            'activeChat.language = language',
            'tfai_default_conversation_language'
        ]:
            self.assertIn(token, HTML + APP)

    def test_voice_input_and_output_are_wired(self):
        self.assertIn('window.SpeechRecognition || window.webkitSpeechRecognition', APP)
        self.assertIn('voiceReplyRequested = true;', APP)
        self.assertIn('speakAssistantReply(answer)', APP)


if __name__ == "__main__":
    unittest.main()
