"""Configuration precedence and safe, classified transport errors."""

import os

import pytest
import requests

from src.hunyuan_ocr.client import HunyuanOCRClient
from src.hunyuan_ocr.config import APIConfig
from src.hunyuan_ocr.errors import OCRError


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("HUNYUAN_OCR_"):
            monkeypatch.delenv(key)


def test_dotenv_and_environment_precedence_without_global_mutation(
    tmp_path, monkeypatch
):
    path = tmp_path / ".env"
    path.write_text(
        'HUNYUAN_OCR_API_URL=https://colab.example/ocr\nHUNYUAN_OCR_API_TOKEN="literal-${TOKEN}"\nHUNYUAN_OCR_API_TIMEOUT=90.5\n'
    )
    before = dict(os.environ)
    config = APIConfig.from_env(path)
    assert (
        config.url == "https://colab.example/ocr" and config.token == "literal-${TOKEN}"
    )
    assert config.timeout == 90.5 and config.file_field == "image"
    assert dict(os.environ) == before
    assert config.token not in repr(config)
    assert config.token not in str(HunyuanOCRClient(config).describe())
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://other.example/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TIMEOUT", "42")
    assert APIConfig.from_env(path).url == "https://other.example/ocr"
    assert APIConfig.from_env(path).timeout == 42


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://host/ocr",
        "https://",
        "https://user:token@host/ocr",
        "https://host/ocr?token=secret",
        "https://host/ocr#secret",
        "https://host:bad/ocr",
        "https://host/\nocr",
    ],
)
def test_invalid_urls_rejected_without_echoing_secret(url):
    with pytest.raises(ValueError) as caught:
        APIConfig(url, "secret-token")
    assert "secret-token" not in str(caught.value)


@pytest.mark.parametrize("timeout", [True, 0, -1, float("nan"), float("inf"), "30"])
def test_invalid_timeouts(timeout):
    with pytest.raises(ValueError):
        APIConfig("https://host/ocr", "key", timeout)


def test_missing_and_invalid_dotenv(tmp_path):
    with pytest.raises(ValueError):
        APIConfig.from_env(tmp_path / "absent")
    for value in ("nan", "inf", "-1", "0", "nonsense"):
        path = tmp_path / ".env"
        path.write_text(
            f"HUNYUAN_OCR_API_URL=https://host/ocr\nHUNYUAN_OCR_API_TOKEN=key\nHUNYUAN_OCR_API_TIMEOUT={value}\n"
        )
        with pytest.raises(ValueError):
            APIConfig.from_env(path)


@pytest.mark.parametrize("field", [None, "", "bad\r\nfield", "with space"])
def test_invalid_multipart_field_is_configuration_error(field):
    with pytest.raises(ValueError):
        APIConfig("https://host/ocr", "key", file_field=field)


@pytest.mark.parametrize(
    "exception,code",
    [
        (requests.ConnectTimeout, "API_TIMEOUT"),
        (requests.ReadTimeout, "API_TIMEOUT"),
        (requests.ConnectionError, "API_CONNECTION_ERROR"),
        (requests.RequestException, "API_TRANSPORT_ERROR"),
    ],
)
def test_transport_errors_are_classified_without_leaking_credentials(
    monkeypatch, exception, code
):
    def fail(*args, **kwargs):
        raise exception("secret-token, private URL and payload must not be persisted")

    monkeypatch.setattr(requests, "post", fail)
    with pytest.raises(OCRError) as caught:
        HunyuanOCRClient(APIConfig("https://host/ocr", "secret-token")).recognize(
            b"png"
        )
    assert caught.value.code == code and "secret-token" not in str(caught.value)
