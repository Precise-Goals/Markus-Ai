import threading
import time
import unittest
from unittest.mock import patch

import httpx

import settings
from Core import llama_server
from Core.brain_engine import SPOKEN, MarkusBrain, NoAnswer, _tokens
from Core.llama_server import EngineError
from features.persona import MOOD_RULE, MOODS
from tests import test_engine


class BrainTest(unittest.TestCase):
    use = test_engine.EngineTest.use

    def setUp(self):
        settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.use()
        for name, value in (("model_list", "[tiny]\n"), ("pick", "tiny")):
            patcher = patch.object(llama_server, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.brain = MarkusBrain()
        self.addCleanup(self.brain.close)

    def sent(self, text="hello", context=""):
        """The messages the model would get."""
        with patch.object(self.brain, "_stream", return_value=iter(["[neutral] ", "Yes."])) as stream:
            list(self.brain.answer(text, context))
            self.brain.turns.pop()
        return stream.call_args.args[0]

    def test_streams_the_answer(self):
        self.assertEqual("".join(self.brain.answer("hello")), "Hi there.")

    def test_the_mood_comes_before_the_words(self):
        events = []
        for piece in self.brain.answer("hello", on_mood=events.append):
            events.append(piece)
        self.assertEqual(events, ["happy", "Hi ", "there."])

    def test_a_new_name_works_from_the_next_sentence(self):
        self.assertIn("You are Markus,", self.sent()[0]["content"])
        settings.update(ai_name="Luna")
        self.assertIn("You are Luna,", self.sent()[0]["content"])

    def test_asks_for_an_answer_in_the_language_of_the_message(self):
        self.assertIn("in Devanagari", self.sent("कहानी सुनाओ")[-1]["content"])
        self.assertIn("Hindi, written in Latin letters", self.sent("Kahani sunao!")[-1]["content"])
        for english in ("Tell me a joke.", "What is the main reason?", "He is a mere child, go to him"):
            self.assertIn("in English", self.sent(english)[-1]["content"])
        list(self.brain.answer("hello"))
        self.assertEqual(self.brain.turns[-1][0]["content"], "hello")  # the note is not kept

    def test_problems_are_not_silent(self):
        for said, reason in (("fail", "out of video memory"), ("break", "out of video memory"),
                             ("nothing", "gave no answer"), ("only a mood", "gave no answer")):
            with self.assertRaisesRegex(EngineError, reason):
                list(self.brain.answer(said))

    def test_survives_an_engine_that_was_closed(self):
        list(self.brain.answer("hello"))
        engine = llama_server.connect()
        connect = llama_server.connect

        def stale_first():
            llama_server.connect = connect
            llama_server._kill(engine.pid)
            return engine

        with patch.object(llama_server, "connect", stale_first):
            self.assertTrue("".join(self.brain.answer("hello")).endswith("Hi there."))

    def test_gives_up_after_the_second_crash(self):
        with self.assertRaisesRegex(EngineError, "stopped in the middle"):
            list(self.brain.answer("die"))

    def test_never_says_the_same_words_twice(self):
        words = []
        with self.assertRaisesRegex(EngineError, "stopped in the middle"):
            for piece in self.brain.answer("die halfway"):
                words.append(piece)
        self.assertEqual(words, ["Hi "])

    def test_asks_again_when_the_model_was_lost(self):
        with patch.object(self.brain, "_ask", side_effect=[NoAnswer("nothing"), iter(["[sad] ", "Hi."])]):
            self.assertEqual("".join(self.brain.answer("hello")), "Hi.")

    def test_a_slow_model_is_named_as_the_reason(self):
        self.brain._client.timeout = httpx.Timeout(0.3)
        with self.assertRaisesRegex(EngineError, "took too long"):
            list(self.brain.answer("wait"))

    def test_closing_while_it_thinks_starts_nothing_new(self):
        problems = []

        def ask():
            try:
                list(self.brain.answer("wait"))
            except EngineError as e:
                problems.append(e)

        thinking = threading.Thread(target=ask)
        thinking.start()
        while not llama_server.STATE_FILE.exists():
            time.sleep(0.05)
        time.sleep(0.5)
        self.brain.close()
        thinking.join(5)
        self.assertEqual((len(problems), llama_server.STATE_FILE.exists()), (1, False))

    def test_an_interrupted_answer_is_remembered(self):
        answer = self.brain.answer("hello")
        next(answer)
        answer.close()
        self.assertEqual(self.brain.turns[-1][1]["content"], "Hi ")

    def test_words_are_kept_when_the_mood_is_missing(self):
        for text, mood, words in (("[happy]Hello.", ["happy"], "Hello."), ("Hello there.", [], "Hello there."),
                                  ("Pick item [1] or two.", [], "Pick item [1] or two."), ("[silly] Hi.", [], "Hi.")):
            moods = []
            self.assertEqual("".join(self.brain._without_mood(iter(text), moods.append)), words)
            self.assertEqual(moods, mood)

    def test_every_mood_is_allowed(self):
        for mood in MOODS:
            self.assertIn(f'"{mood}"', SPOKEN)
        self.assertIn(MOOD_RULE, self.sent()[0]["content"])

    def test_follow_up_questions_have_context(self):
        for number in range(8):
            self.brain.note(f"question {number}", f"answer {number}")
        messages = self.sent("and then?")
        self.assertEqual([m["role"] for m in messages], ["system", *["user", "assistant"] * 6, "user"])
        self.assertEqual(messages[1]["content"], "question 2")
        list(self.brain.answer("hello"))
        self.assertEqual(self.brain.turns[-1][1]["content"], "Hi there.")

    def test_long_conversations_are_trimmed(self):
        for number in range(6):
            self.brain.note(f"{number}", "क" * 1300)
        messages = self.sent()
        self.assertEqual(len(messages), 1 + 2 * 2 + 1)
        self.assertEqual(messages[1]["content"][0], "4")

    def test_everything_together_fits_the_model(self):
        for context in (2048, 4096):
            settings.update(context=context, facts=[f"{n}" + "क" * 150 for n in range(20)], persona_notes="क" * 300)
            self.brain.turns = []
            for _ in range(6):
                self.brain.note("क" * 300, "क" * 300)
            messages = self.sent("मेरा सवाल", "ख" * 5000)
            self.assertLess(sum(_tokens(m["content"]) for m in messages) + 384, context)
            self.assertIn("मेरा सवाल", messages[-1]["content"])
            self.assertIn("19क", messages[0]["content"])  # the newest fact stays
            self.assertLess(_tokens(self.sent("ग" * 9000)[-1]["content"]), context)

    def test_background_comes_with_the_question(self):
        rules, question = self.sent("who is Bruno?", "[Personal Memory]: Bruno is a cat")
        self.assertNotIn("Bruno", rules["content"])
        self.assertIn("Bruno is a cat\nwho is Bruno?", question["content"])

    def bodies(self, ask, **models):
        """What really goes to the engine."""
        with patch.object(llama_server, "pick", side_effect=lambda purpose: models.get(purpose, "tiny")), \
                patch.object(self.brain._client, "stream", wraps=self.brain._client.stream) as post:
            ask()
        return [call.kwargs["json"] for call in post.call_args_list]

    def test_a_picture_goes_to_the_model_that_can_see(self):
        def ask():
            self.assertEqual("".join(self.brain.answer("what is this?", picture=b"jpeg")), "Hi there.")

        body, = self.bodies(ask, vision="eyes")
        self.assertEqual(body["model"], "eyes")
        self.assertNotIn("id_slot", body)  # another model has its own places
        self.assertEqual(body["messages"][-1]["content"], [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,anBlZw=="}},
            {"type": "text", "text": "what is this?\n(Answer in English.)"},
        ])
        self.assertEqual(self.brain.turns[-1][0]["content"], "what is this?")

    def test_one_model_for_both_keeps_the_conversation(self):
        talk, look, choose = self.bodies(lambda: (
            list(self.brain.answer("hello")),
            list(self.brain.answer("what is this?", picture=b"jpeg")),
            self.brain.choose_tool("open notepad"),
        ))
        self.assertEqual([body["model"] for body in (talk, look, choose)], ["tiny"] * 3)
        self.assertEqual([body["id_slot"] for body in (talk, look, choose)], [0, 1, 1])

    def test_the_model_never_thinks_in_silence(self):
        for body in self.bodies(lambda: (list(self.brain.answer("hello")), self.brain.choose_tool("hello"))):
            self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
