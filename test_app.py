import io
import json
import os
import tempfile
import tkinter as tk
import unittest
import urllib.error
from unittest.mock import patch

from app import (
    ClipboardSolverApp,
    ClipboardWatcher,
    SYSTEM_PROMPT,
    call_chat_api,
    load_saved_config,
    save_config,
    validate_config,
)


class ClipboardWatcherTests(unittest.TestCase):
    def test_start_ignores_existing_clipboard_content(self) -> None:
        watcher = ClipboardWatcher()
        watcher.start("secret-api-key-already-in-clipboard")
        self.assertIsNone(watcher.poll("secret-api-key-already-in-clipboard"))

    def test_solve_and_prevent_self_trigger_loop_with_crlf(self) -> None:
        watcher = ClipboardWatcher()
        clipboard = ["initial"]
        watcher.start(clipboard[0])

        # User copies a question.
        clipboard[0] = "1 + 1 = ?"
        queued = watcher.poll(clipboard[0])
        self.assertEqual(queued, "1 + 1 = ?")
        # Busy while in-flight.
        self.assertIsNone(watcher.poll("1 + 1 = ?"))

        # AI finishes and writes answer back to clipboard.
        wrote = watcher.finish(
            source_text=queued,
            answer="2\n(Giải thích ngắn)",
            current_clipboard=clipboard[0],
            write_fn=lambda text: clipboard.__setitem__(0, text),
        )
        self.assertTrue(wrote)
        self.assertEqual(clipboard[0], "2\n(Giải thích ngắn)")

        # Simulate Windows returning CRLF for the same answer; must NOT retrigger.
        self.assertIsNone(watcher.poll("2\r\n(Giải thích ngắn)"))

        # User copies a second question -> triggers normally.
        self.assertEqual(watcher.poll("2 + 2 = ?"), "2 + 2 = ?")

    def test_does_not_clobber_newer_copy_made_while_in_flight(self) -> None:
        watcher = ClipboardWatcher()
        clipboard = ["old"]
        watcher.start(clipboard[0])

        q1 = watcher.poll("question 1")
        self.assertEqual(q1, "question 1")

        # User copies question 2 before AI returns answer for question 1.
        clipboard[0] = "question 2"
        wrote = watcher.finish(
            source_text=q1,
            answer="answer 1",
            current_clipboard=clipboard[0],
            write_fn=lambda text: clipboard.__setitem__(0, text),
        )
        self.assertFalse(wrote)
        self.assertEqual(clipboard[0], "question 2")
        self.assertEqual(watcher.poll(clipboard[0]), "question 2")

    def test_skips_oversized_clipboard_text(self) -> None:
        watcher = ClipboardWatcher(max_chars=10)
        watcher.start("ok")
        with self.assertRaises(ValueError):
            watcher.poll("x" * 11)
        self.assertFalse(watcher.in_flight)

    def test_history_keeps_last_30_turns_and_supports_clear(self) -> None:
        watcher = ClipboardWatcher()
        clipboard = ["init"]
        watcher.start(clipboard[0])

        for i in range(1, 33):
            q = f"q{i}"
            clipboard[0] = q
            self.assertEqual(watcher.poll(q), q)
            self.assertTrue(
                watcher.finish(
                    q, f"a{i}", clipboard[0], lambda t: clipboard.__setitem__(0, t)
                )
            )

        self.assertEqual(watcher.history_turns, 30)
        self.assertEqual(watcher.history[0], {"role": "user", "content": "q3"})
        self.assertEqual(watcher.history[-1], {"role": "assistant", "content": "a32"})

        # Clearing while a request is in-flight must keep history empty after it finishes.
        clipboard[0] = "q33"
        self.assertEqual(watcher.poll("q33"), "q33")
        watcher.clear_history()
        self.assertTrue(
            watcher.finish(
                "q33", "a33", clipboard[0], lambda t: clipboard.__setitem__(0, t)
            )
        )
        self.assertEqual(watcher.history_turns, 0)


class ApiHelperTests(unittest.TestCase):
    def test_validate_config_allows_localhost_without_key(self) -> None:
        url, key, model = validate_config(
            "http://localhost:11434/v1/chat/completions", "", "llama3"
        )
        self.assertEqual(key, "")
        self.assertEqual(model, "llama3")
        self.assertTrue(url.startswith("http://localhost"))

        with self.assertRaises(ValueError):
            validate_config("https://api.openai.com/v1/chat/completions", "", "gpt-4o-mini")

    def test_call_chat_api_parses_solution(self) -> None:
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        body = json.dumps(
            {"choices": [{"message": {"content": "  x = 2  "}}]}
        ).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp(body)) as mock_open:
            answer = call_chat_api(
                "https://api.openai.com/v1/chat/completions",
                "sk-test",
                "gpt-4o-mini",
                "Giải x + 1 = 3",
            )
        self.assertEqual(answer, "x = 2")
        req = mock_open.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-test")

    def test_call_chat_api_extracts_gemini_list_error_message(self) -> None:
        err_body = json.dumps(
            [{"error": {"code": 404, "message": "Model not found"}}]
        ).encode("utf-8")
        http_err = urllib.error.HTTPError(
            url="https://example.com",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=io.BytesIO(err_body),
        )
        with patch("urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(RuntimeError) as ctx:
                call_chat_api(
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    "AIza-test",
                    "gemini-3.5-flash-lite",
                    "test",
                )
        self.assertEqual(str(ctx.exception), "Lỗi API (404): Model not found")

    def test_call_chat_api_includes_history_in_order(self) -> None:
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        body = json.dumps(
            {"choices": [{"message": {"content": "đã sửa"}}]}
        ).encode("utf-8")
        history = [
            {"role": "user", "content": "viết code"},
            {"role": "assistant", "content": "print(x)"},
        ]
        with patch("urllib.request.urlopen", return_value=FakeResp(body)) as mock_open:
            answer = call_chat_api(
                "https://api.openai.com/v1/chat/completions",
                "sk-test",
                "gpt-4o-mini",
                "NameError: name 'x' is not defined",
                history=history,
            )
        self.assertEqual(answer, "đã sửa")
        sent = json.loads(mock_open.call_args.args[0].data.decode("utf-8"))
        self.assertEqual([m["role"] for m in sent["messages"]], ["system", "user", "assistant", "user"])
        self.assertEqual(sent["messages"][0]["content"], SYSTEM_PROMPT)
        self.assertEqual(sent["messages"][1]["content"], "viết code")
        self.assertEqual(sent["messages"][-1]["content"], "NameError: name 'x' is not defined")


class ConfigPersistenceTests(unittest.TestCase):
    def test_save_and_load_config_handles_missing_and_corrupt_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "nested", "config.json")
            self.assertEqual(load_saved_config(cfg_path), {})

            save_config(
                cfg_path,
                "Gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                "gemini-3.5-flash",
                "AIza-saved-key",
            )
            loaded = load_saved_config(cfg_path)
            self.assertEqual(loaded["api_key"], "AIza-saved-key")
            self.assertEqual(loaded["model"], "gemini-3.5-flash")

            with open(cfg_path, "w", encoding="utf-8") as fh:
                fh.write("{bad json")
            self.assertEqual(load_saved_config(cfg_path), {})

    def test_app_restores_saved_api_key_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            r1 = tk.Tk()
            r1.withdraw()
            app1 = ClipboardSolverApp(r1, config_path=cfg_path, enable_tray=False)
            app1.provider_var.set("OpenAI")
            app1.url_var.set("https://api.openai.com/v1/chat/completions")
            app1.model_var.set("gpt-4o-mini")
            app1.key_var.set("sk-persisted-key")
            app1._on_close()

            r2 = tk.Tk()
            r2.withdraw()
            app2 = ClipboardSolverApp(r2, config_path=cfg_path, enable_tray=False)
            self.assertEqual(app2.provider_var.get(), "OpenAI")
            self.assertEqual(app2.model_var.get(), "gpt-4o-mini")
            self.assertEqual(app2.key_var.get(), "sk-persisted-key")
            app2._on_close()


class StabilityTests(unittest.TestCase):
    def test_timeout_error_produces_clean_message(self) -> None:
        with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(RuntimeError) as ctx:
                call_chat_api(
                    "https://api.openai.com/v1/chat/completions",
                    "sk-test",
                    "gpt-4o-mini",
                    "hello",
                )
        self.assertIn("timeout", str(ctx.exception).lower())

    def test_transient_503_retries_and_succeeds(self) -> None:
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        err_503 = urllib.error.HTTPError(
            url="https://example.com",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=io.BytesIO(b'{"error":{"message":"high demand"}}'),
        )
        ok_body = json.dumps({"choices": [{"message": {"content": "ok-after-retry"}}]}).encode("utf-8")

        with (
            patch("urllib.request.urlopen", side_effect=[err_503, FakeResp(ok_body)]) as mock_open,
            patch("app.time.sleep") as mock_sleep,
        ):
            answer = call_chat_api(
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                "AIza-test",
                "gemini-3.5-flash-lite",
                "test",
            )
        self.assertEqual(answer, "ok-after-retry")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)

    def test_non_transient_404_does_not_retry(self) -> None:
        err_404 = urllib.error.HTTPError(
            url="https://example.com",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=io.BytesIO(b'{"error":{"message":"missing model"}}'),
        )
        with (
            patch("urllib.request.urlopen", side_effect=err_404) as mock_open,
            patch("app.time.sleep") as mock_sleep,
        ):
            with self.assertRaises(RuntimeError):
                call_chat_api(
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    "AIza-test",
                    "bad-model",
                    "test",
                )
        self.assertEqual(mock_open.call_count, 1)
        self.assertEqual(mock_sleep.call_count, 0)

    def test_retry_button_resends_failed_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            fake_clipboard = ["initial"]
            root = tk.Tk()
            root.withdraw()
            ui = ClipboardSolverApp(root, config_path=cfg_path, enable_tray=False)
            ui.key_var.set("AIza-test")

            def fake_write(val: str) -> None:
                fake_clipboard[0] = val
                root.after(10, root.quit)

            ui.watcher.start("initial")
            fake_clipboard[0] = "Sap xep A B C D"
            self.assertEqual(ui.watcher.poll(fake_clipboard[0]), "Sap xep A B C D")
            ui._on_solve_done("Sap xep A B C D", None, "Lỗi API (503): high demand")
            self.assertEqual(str(ui.retry_btn.cget("state")), "normal")

            with (
                patch.object(ui, "_read_clipboard", side_effect=lambda: fake_clipboard[0]),
                patch.object(ui, "_write_clipboard", side_effect=fake_write),
                patch("app.call_chat_api", return_value="C D A B") as mock_api,
            ):
                safety = root.after(2000, root.quit)
                ui.retry_last()
                root.mainloop()
                root.after_cancel(safety)

            self.assertEqual(mock_api.call_count, 1)
            self.assertEqual(fake_clipboard[0], "C D A B")
            self.assertEqual(str(ui.retry_btn.cget("state")), "disabled")
            ui._on_close()

    def test_clipboard_write_error_keeps_history_clean_and_shows_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            root = tk.Tk()
            root.withdraw()
            ui = ClipboardSolverApp(root, config_path=cfg_path, enable_tray=False)
            ui.watcher.start("init")
            self.assertEqual(ui.watcher.poll("1 + 1 = ?"), "1 + 1 = ?")

            with (
                patch.object(ui, "_read_clipboard", return_value="1 + 1 = ?"),
                patch.object(ui, "_write_clipboard", side_effect=tk.TclError("busy")),
            ):
                ui._on_solve_done("1 + 1 = ?", "2", None)

            self.assertFalse(ui.watcher.in_flight)
            self.assertEqual(ui.watcher.history_turns, 0)
            self.assertIn("Không ghi được clipboard", ui.status_var.get())
            self.assertIn("2", ui.log_box.get("1.0", tk.END))
            ui._on_close()

    def test_worker_after_close_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            root = tk.Tk()
            root.withdraw()
            ui = ClipboardSolverApp(root, config_path=cfg_path, enable_tray=False)
            ui._on_close()
            with patch("app.call_chat_api", return_value="ok"):
                ui._solve_worker("q", "https://api.openai.com/v1/chat/completions", "sk", "m", [])

    def test_end_to_end_mainloop_poll_worker_and_clipboard_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            fake_clipboard = ["initial"]
            root = tk.Tk()
            root.withdraw()
            ui = ClipboardSolverApp(root, config_path=cfg_path, enable_tray=False)
            ui.key_var.set("sk-test")

            def fake_read() -> str:
                return fake_clipboard[0]

            def fake_write(val: str) -> None:
                fake_clipboard[0] = val
                root.after(10, root.quit)

            with (
                patch.object(ui, "_read_clipboard", side_effect=fake_read),
                patch.object(ui, "_write_clipboard", side_effect=fake_write),
                patch("app.call_chat_api", return_value="print(42)") as mock_api,
            ):
                ui.toggle()
                fake_clipboard[0] = "In ra so 42"
                safety = root.after(2000, root.quit)
                root.mainloop()
                root.after_cancel(safety)

                # Stop quitting early once solved check runs.
                self.assertEqual(mock_api.call_count, 1)
                self.assertEqual(fake_clipboard[0], "print(42)")
                self.assertEqual(ui.watcher.history_turns, 1)
                self.assertEqual(ui.clear_btn.cget("text"), "Xóa nhớ (1/30)")
                ui._on_close()


class TrayTests(unittest.TestCase):
    def test_tray_hide_show_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            root = tk.Tk()
            ui = ClipboardSolverApp(root, config_path=cfg_path, enable_tray=True)
            self.assertIsNotNone(ui.tray)
            self.assertEqual(str(ui.hide_btn.cget("state")), "normal")

            ui.hide_to_tray()
            root.update_idletasks()
            self.assertEqual(root.state(), "withdrawn")

            ui.show_from_tray()
            root.update_idletasks()
            self.assertEqual(root.state(), "normal")

            if ui.tray is not None:
                ui.tray.update_tip("Clipboard AI Solver - Test")
            ui._on_close()
            self.assertIsNone(ui.tray)


if __name__ == "__main__":
    unittest.main()
