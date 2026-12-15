from __future__ import annotations

from src.grading.config import GradingConfig
from src.grading.llm import StructuredLLM
from src.grading.prompts import RUBRIC_PROMPT
from src.grading.schemas import Rubric
from src.llm_correction.client import DeepSeekClient


def test_grading_uses_deepseek_json_client_and_system_message(monkeypatch, tmp_path):
    sent = []

    def fake_complete_json(self, messages):
        sent.append((self.model, self.max_tokens, self.temperature, messages))
        return {"criteria": [], "notes": "ok"}

    monkeypatch.setattr(DeepSeekClient, "complete_json", fake_complete_json)
    config = GradingConfig(
        model="deepseek-flash",
        api_key="test-key",
        temperature=0.0,
        max_output_tokens=4096,
        max_retries=0,
        min_interval=0,
        max_calls=2,
        offline=False,
        llm_cache_dir=tmp_path / "llm",
        rubric_cache_dir=tmp_path / "rubrics",
    )

    llm = StructuredLLM(config)
    result = llm.predict(
        Rubric,
        RUBRIC_PROMPT,
        system="system instructions",
        question="Q",
        max_score="2",
        context="reference",
    )

    assert result.notes == "ok"
    model, max_tokens, temperature, messages = sent[0]
    assert (model, max_tokens, temperature) == ("deepseek-flash", 4096, 0.0)
    assert messages[0]["role"] == "system"
    assert "system instructions" in messages[0]["content"]
    assert "json object" in messages[0]["content"]
    assert '"criteria"' in messages[0]["content"] and '"notes"' in messages[0]["content"]
    assert messages[1] == {
        "role": "user",
        "content": "Câu hỏi:\nQ\n\nĐiểm tối đa của câu: 2\n\nTài liệu tham khảo (mỗi đoạn mở đầu bằng [chunk_id] và loại tài liệu):\n<nguon_tham_khao>\nreference\n</nguon_tham_khao>\n\nHãy soạn barem chấm cho câu hỏi trên.",
    }


def test_grading_config_reads_deepseek_environment(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-flash")
    monkeypatch.setenv("DEEPSEEK_CONNECT_TIMEOUT", "12")
    monkeypatch.setenv("DEEPSEEK_READ_TIMEOUT", "45")
    monkeypatch.setenv("DEEPSEEK_JOB_TIMEOUT", "80")
    monkeypatch.setenv("DEEPSEEK_MAX_CONTEXT_TOKENS", "64000")

    config = GradingConfig()

    assert config.api_key == "test-key"
    assert config.model == "deepseek-flash"
    assert (config.connect_timeout, config.read_timeout, config.job_timeout) == (12, 45, 80)
    assert config.max_context_tokens == 64000
