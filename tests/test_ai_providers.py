"""A camada de IA (Fase 79): provedores locais, o Claude so por opcao explicita, o teste de conexao.

Nada aqui fala com servidor ou CLI de verdade: o `urlopen` e o `subprocess.run` sao
trocados por falsos que gravam o que receberam. O que se confere e o contrato com cada
provedor (rota, corpo, argumentos), o que cada falha diz para a pessoa e a regra de que a
nuvem nao vira padrao.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor import cli
from pgn_live_editor.services import ai_providers
from pgn_live_editor.services.ai_providers import (
    AI_SETTINGS_FILE,
    AiAnswer,
    AiError,
    AiSettings,
    ClaudeCli,
    LocalServer,
    check_connection,
    extract_json,
    load_ai_settings,
    make_provider,
    save_ai_settings,
)
from pgn_live_editor.services.project_service import app_data_dir


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    """O `urlopen`: grava o pedido e devolve o corpo dado, ou levanta a falha dada."""

    def __init__(self, payload: object = None, *, raw: bytes | None = None, error: BaseException | None = None):
        self.raw = raw if raw is not None else json.dumps(payload).encode("utf-8")
        self.error = error
        self.requests: list[tuple[str, dict | None, float]] = []

    def __call__(self, request, timeout):
        body = json.loads(request.data) if request.data else None
        self.requests.append((request.full_url, body, timeout))
        if self.error is not None:
            raise self.error
        return _Response(self.raw)


def chat(content: str | None, finish_reason: str = "stop") -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}


def server(opener: FakeOpener, model: str = "modelo-x", url: str = "http://localhost:9999/") -> LocalServer:
    return LocalServer("ollama", url, model, timeout_s=7, max_tokens=321, opener=opener)


class FakeRun:
    """O `subprocess.run` da CLI do Claude."""

    def __init__(self, stdout: str = "", *, returncode: int = 0, stderr: str = "", error: BaseException | None = None):
        self.result = subprocess.CompletedProcess([], returncode, stdout, stderr)
        self.error = error
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.error is not None:
            raise self.error
        return self.result


def claude_json(result: str, *, is_error: bool = False) -> str:
    return json.dumps({"type": "result", "subtype": "success", "is_error": is_error, "result": result})


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.path = app_data_dir() / AI_SETTINGS_FILE
        self.path.unlink(missing_ok=True)
        self.addCleanup(self.path.unlink, missing_ok=True)

    def test_the_default_is_the_local_ollama_model(self):
        settings = load_ai_settings()
        self.assertEqual(
            ("ollama", "gemma4:e2b-it-qat", "sonnet"), (settings.provider, settings.model, settings.claude_model)
        )

    def test_a_cloud_provider_written_by_hand_falls_back_to_the_local_default(self):
        self.path.write_text(json.dumps({"provider": "claude", "model": "opus", "timeout_s": 30}), encoding="utf-8")
        with self.assertLogs(ai_providers.logger, "WARNING") as logs:
            settings = load_ai_settings()
        self.assertEqual(("ollama", "gemma4:e2b-it-qat", 30), (settings.provider, settings.model, settings.timeout_s))
        self.assertIn("--provedor", logs.output[0])

    def test_zero_or_negative_limits_fall_back_to_the_defaults(self):
        settings = AiSettings.from_dict({"timeout_s": 0, "max_tokens": -5})
        self.assertEqual((180, 1024), (settings.timeout_s, settings.max_tokens))
        kept = AiSettings.from_dict({"timeout_s": 1, "max_tokens": 1})
        self.assertEqual((1, 1), (kept.timeout_s, kept.max_tokens))

    def test_a_local_choice_is_saved_and_read_back(self):
        save_ai_settings(AiSettings(provider="lmstudio", model="m-local", lmstudio_url="http://outra:1"))
        settings = load_ai_settings()
        self.assertEqual(("lmstudio", "m-local"), (settings.provider, settings.model))
        self.assertEqual("http://outra:1", settings.url_for("lmstudio"))
        self.assertEqual("http://localhost:11434", settings.url_for("ollama"))

    def test_the_cloud_is_never_saved_as_the_default(self):
        with self.assertRaises(ValueError):
            save_ai_settings(AiSettings(provider="claude"))
        self.assertFalse(self.path.exists())


class LocalServerTests(unittest.TestCase):
    def test_the_question_goes_to_the_openai_style_chat_route(self):
        opener = FakeOpener(chat('{"ok": true}'))
        answer = server(opener).ask("sistema", "pergunta")
        self.assertEqual(AiAnswer("ollama", "modelo-x", '{"ok": true}', answer.seconds), answer)
        url, body, timeout = opener.requests[0]
        self.assertEqual("http://localhost:9999/v1/chat/completions", url)
        self.assertEqual(7, timeout)
        self.assertEqual(
            {
                "model": "modelo-x",
                "messages": [{"role": "system", "content": "sistema"}, {"role": "user", "content": "pergunta"}],
                "temperature": 0,
                "max_tokens": 321,
                "stream": False,
            },
            body,
        )

    def test_the_reasoning_setting_goes_to_the_server_only_when_set(self):
        opener = FakeOpener(chat("x"))
        LocalServer("lmstudio", "http://l:1", "m", timeout_s=1, max_tokens=1, reasoning="none", opener=opener).ask(
            "s", "p"
        )
        server(opener).ask("s", "p")
        self.assertEqual("none", opener.requests[0][1]["reasoning_effort"])
        self.assertNotIn("reasoning_effort", opener.requests[1][1])

    def test_models_lists_the_ids_and_skips_malformed_entries(self):
        opener = FakeOpener({"data": [{"id": "a"}, {"nome": "b"}, "c", {"id": "d"}]})
        self.assertEqual(["a", "d"], server(opener).models())
        self.assertEqual(("http://localhost:9999/v1/models", None), opener.requests[0][:2])

    def test_a_model_that_spent_the_answer_thinking_says_so(self):
        with self.assertRaisesRegex(AiError, "321 tokens da resposta pensando"):
            server(FakeOpener(chat("", "length"))).ask("s", "p")

    def test_an_empty_answer_is_an_error(self):
        for content in (None, "  \n"):
            with self.assertRaisesRegex(AiError, "resposta vazia"):
                server(FakeOpener(chat(content))).ask("s", "p")

    def test_without_a_model_it_asks_for_one_before_calling(self):
        opener = FakeOpener(chat("x"))
        with self.assertRaisesRegex(AiError, "--modelo"):
            server(opener, model="").ask("s", "p")
        self.assertEqual([], opener.requests)

    def test_each_failure_says_what_happened(self):
        http = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b"model not found"))  # type: ignore[arg-type]
        cases = [
            (
                FakeOpener(error=urllib.error.URLError("recusada")),
                r"não respondeu em http://localhost:9999 \(recusada\)",
            ),
            (FakeOpener(error=http), r"recusou o pedido \(HTTP 404\): model not found"),
            (FakeOpener(error=TimeoutError()), "não respondeu em 7 s"),
            (FakeOpener(raw=b"<html>"), "não é JSON"),
            (FakeOpener([1, 2]), "fora do formato"),
            (FakeOpener({"choices": []}), "sem a mensagem"),
        ]
        for opener, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(AiError, message):
                server(opener).ask("s", "p")


class ClaudeCliTests(unittest.TestCase):
    def claude(self, run: FakeRun, model: str = "sonnet") -> ClaudeCli:
        return ClaudeCli(model, timeout_s=9, executable="C:/bin/claude.exe", run=run)

    def test_the_cli_runs_without_tools_mcp_or_saved_session_in_a_scratch_folder(self):
        run = FakeRun(claude_json('{"ok": true}'))
        answer = self.claude(run).ask("sistema", "pergunta")
        self.assertEqual(("claude", "sonnet", '{"ok": true}'), (answer.provider, answer.model, answer.text))
        argv, kwargs = run.calls[0]
        self.assertEqual(
            [
                "C:/bin/claude.exe",
                "-p",
                "--output-format",
                "json",
                "--model",
                "sonnet",
                "--tools",
                "",
                "--strict-mcp-config",
                "--no-session-persistence",
                "--system-prompt",
                "sistema",
            ],
            argv,
        )
        self.assertEqual(("pergunta", 9), (kwargs["input"], kwargs["timeout"]))
        self.assertNotEqual(Path(os.getcwd()).resolve(), Path(kwargs["cwd"]).resolve())
        self.assertIn("pgn-live-editor-ia-", kwargs["cwd"])
        self.assertFalse(Path(kwargs["cwd"]).exists())

    def test_each_failure_says_what_happened(self):
        cases = [
            (FakeRun(claude_json("limite atingido", is_error=True)), "não respondeu: limite atingido"),
            (FakeRun(claude_json("parcial"), returncode=1), "não respondeu: parcial"),
            (FakeRun("nada de json", stderr="sem login"), "falhou: sem login"),
            (FakeRun("", returncode=3), "falhou: código de saída 3"),
            (FakeRun(claude_json("  ")), "resposta vazia"),
            (FakeRun(error=subprocess.TimeoutExpired("claude", 9)), "não respondeu em 9 s"),
            (FakeRun(error=FileNotFoundError("sumiu")), "Não deu para rodar a CLI do Claude: sumiu"),
        ]
        for run, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(AiError, message):
                self.claude(run).ask("s", "p")

    def test_without_the_cli_on_the_path_it_says_so(self):
        run = FakeRun(claude_json("x"))
        with mock.patch.object(ai_providers, "which_executable", return_value=""):
            with self.assertRaisesRegex(AiError, "não está no PATH"):
                ClaudeCli("sonnet", timeout_s=9, run=run).ask("s", "p")
        self.assertEqual([], run.calls)

    def test_it_is_the_cloud_and_the_locals_are_not(self):
        self.assertTrue(ClaudeCli("sonnet", timeout_s=1).cloud)
        self.assertFalse(server(FakeOpener()).cloud)


class MakeProviderTests(unittest.TestCase):
    settings = AiSettings(provider="ollama", model="m-ollama", claude_model="haiku", lmstudio_url="http://lm:1")

    def test_the_saved_model_is_used_only_for_the_saved_provider(self):
        ollama = make_provider("ollama", self.settings)
        lmstudio = make_provider("lmstudio", self.settings)
        assert isinstance(ollama, LocalServer) and isinstance(lmstudio, LocalServer)
        self.assertEqual(("m-ollama", "http://localhost:11434"), (ollama.model, ollama.url))
        self.assertEqual(("", "http://lm:1"), (lmstudio.model, lmstudio.url))
        self.assertEqual("outro", make_provider("ollama", self.settings, "outro").model)

    def test_the_local_reasoning_setting_reaches_the_server(self):
        default = make_provider("ollama", self.settings)
        kept = make_provider("lmstudio", AiSettings(local_reasoning=""))
        assert isinstance(default, LocalServer) and isinstance(kept, LocalServer)
        self.assertEqual(("none", ""), (default.reasoning, kept.reasoning))
        self.assertEqual("low", AiSettings.from_dict({"local_reasoning": "low"}).local_reasoning)

    def test_claude_uses_its_own_saved_model_unless_one_is_given(self):
        self.assertEqual("haiku", make_provider("claude", self.settings).model)
        self.assertEqual("opus", make_provider("claude", self.settings, "opus").model)

    def test_an_unknown_provider_is_an_error(self):
        with self.assertRaisesRegex(AiError, "desconhecido: codex"):
            make_provider("codex", self.settings)


class ExtractJsonTests(unittest.TestCase):
    def test_the_object_comes_out_of_fences_and_prose(self):
        for text in ('{"san": "e4"}', '```json\n{"san": "e4"}\n```', 'Claro! {"san": "e4"} Espero ter ajudado.'):
            with self.subTest(text=text):
                self.assertEqual({"san": "e4"}, extract_json(text))

    def test_what_is_not_an_object_is_an_error(self):
        for text in ("e4", "[1, 2]", '{"san": }', "} {"):
            with self.subTest(text=text), self.assertRaises(AiError):
                extract_json(text)


class FakeProvider:
    def __init__(self, name="ollama", model="m", text='{"ok": true}', *, cloud=False, error: AiError | None = None):
        self.name, self.model, self.cloud, self.text, self.error = name, model, cloud, text, error
        self.asked: list[tuple[str, str]] = []

    def ask(self, system, prompt):
        self.asked.append((system, prompt))
        if self.error is not None:
            raise self.error
        return AiAnswer(self.name, self.model, self.text, 1.25)

    def models(self):
        return ["m1", "m2"]


class CheckConnectionTests(unittest.TestCase):
    def test_the_check_asks_for_a_fixed_json_and_wants_it_back(self):
        provider = FakeProvider(text='```json\n{"ok": true}\n```')
        self.assertEqual(1.25, check_connection(provider).seconds)
        self.assertEqual([(ai_providers.CHECK_SYSTEM, ai_providers.CHECK_PROMPT)], provider.asked)

    def test_any_other_answer_fails_the_check(self):
        for text in ('{"ok": false}', '{"ok": "true"}', '{"resposta": 1}'):
            with self.subTest(text=text), self.assertRaisesRegex(AiError, "não o JSON pedido"):
                check_connection(FakeProvider(text=text))


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class IaCommandTests(unittest.TestCase):
    def setUp(self):
        self.path = app_data_dir() / AI_SETTINGS_FILE
        self.path.unlink(missing_ok=True)
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.made: list[tuple[str, str]] = []
        self.provider = FakeProvider()
        patcher = mock.patch.object(ai_providers, "make_provider", side_effect=self._make)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _make(self, name, settings, model=""):
        self.made.append((name, model))
        self.provider.name = name
        self.provider.model = model or "padrao"
        self.provider.cloud = name == "claude"
        return self.provider

    def test_ia_goes_to_the_command_line(self):
        self.assertTrue(cli.is_cli_call(["ia"]))

    def test_the_check_uses_the_saved_local_provider_and_says_nothing_about_the_cloud(self):
        code, out, err = run_cli("ia", "testar")
        self.assertEqual(0, code)
        self.assertEqual([("ollama", "")], self.made)
        self.assertEqual("Ollama (padrao) respondeu em 1.2 s: conexão ok\n", out)
        self.assertEqual("", err)

    def test_the_cloud_is_announced_before_the_question_goes_out(self):
        code, out, err = run_cli("ia", "testar", "--provedor", "claude", "--modelo", "haiku", "--json")
        self.assertEqual(0, code)
        self.assertIn("Vai para a nuvem (Claude, modelo haiku)", err)
        payload = json.loads(out)
        self.assertEqual(
            {"provedor": "claude", "modelo": "haiku", "nuvem": True, "ok": True, "segundos": 1.2},
            {key: payload[key] for key in ("provedor", "modelo", "nuvem", "ok", "segundos")},
        )

    def test_a_failed_check_exits_with_one_and_says_why(self):
        self.provider.error = AiError("O Ollama não respondeu")
        code, out, err = run_cli("ia", "testar")
        self.assertEqual((1, ""), (code, out))
        self.assertEqual("erro: O Ollama não respondeu\n", err)
        code, out, _err = run_cli("ia", "testar", "--json")
        self.assertEqual(1, code)
        self.assertEqual((False, "O Ollama não respondeu"), (json.loads(out)["ok"], json.loads(out)["erro"]))

    def test_save_keeps_a_local_provider_that_passed(self):
        code, out, _err = run_cli("ia", "testar", "--provedor", "lmstudio", "--modelo", "m-lm", "--salvar")
        self.assertEqual(0, code)
        self.assertIn("LM Studio (m-lm) gravado como padrão", out)
        settings = load_ai_settings()
        self.assertEqual(("lmstudio", "m-lm"), (settings.provider, settings.model))

    def test_a_failed_check_saves_nothing(self):
        self.provider.error = AiError("fora do ar")
        self.assertEqual(1, run_cli("ia", "testar", "--provedor", "lmstudio", "--modelo", "m", "--salvar")[0])
        self.assertFalse(self.path.exists())

    def test_save_refuses_the_cloud_and_the_listing_before_asking_anything(self):
        for argv in (("ia", "testar", "--provedor", "claude", "--salvar"), ("ia", "modelos", "--salvar")):
            with self.subTest(argv=argv):
                code, _out, err = run_cli(*argv)
                self.assertEqual(2, code)
                self.assertIn("a nuvem não vira padrão", err)
        self.assertEqual([], self.made)
        self.assertFalse(self.path.exists())

    def test_models_lists_what_the_provider_has(self):
        code, out, err = run_cli("ia", "modelos", "--provedor", "claude")
        self.assertEqual((0, ""), (code, err))
        self.assertEqual("m1\nm2\n2 modelo(s) em Claude\n", out)
        self.assertEqual([], self.provider.asked)


if __name__ == "__main__":
    unittest.main()
