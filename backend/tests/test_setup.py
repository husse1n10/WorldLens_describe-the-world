"""Setup checks use only temporary files; device trust stores are untouched."""

import runpy
import shutil
import sys
from pathlib import Path

import pytest
from cryptography import x509

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def test_certificate_has_lan_ip_and_never_overwrites_keys(tmp_path, monkeypatch):
    directory = tmp_path / "scripts"
    directory.mkdir()
    script = directory / "create_dev_certificate.py"
    shutil.copyfile(SCRIPTS / script.name, script)
    monkeypatch.setattr(sys, "argv", [str(script), "--host", "192.168.1.20"])
    runpy.run_path(str(script), run_name="__main__")
    certificate = x509.load_pem_x509_certificate((tmp_path / "certs/server.crt").read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.168.1.20" in [str(value) for value in names.get_values_for_type(x509.IPAddress)]
    before = (tmp_path / "certs/server.key").read_bytes()
    with pytest.raises(SystemExit, match="already exist"):
        runpy.run_path(str(script), run_name="__main__")
    assert (tmp_path / "certs/server.key").read_bytes() == before


def test_configuration_is_local_and_preserves_existing_settings(tmp_path):
    directory = tmp_path / "scripts"
    directory.mkdir()
    script = directory / "setup_env.py"
    shutil.copyfile(SCRIPTS / script.name, script)
    shutil.copyfile(SCRIPTS.parent / ".env.example", tmp_path / ".env.example")
    runpy.run_path(str(script), run_name="__main__")
    content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "AI_MODE=local" in content and "DATABASE_URL=sqlite:///world.db" in content
    assert "GENERATE_WITH_SETUP_SCRIPT" not in content
    with pytest.raises(SystemExit, match="already exists"):
        runpy.run_path(str(script), run_name="__main__")
    assert (tmp_path / ".env").read_text(encoding="utf-8") == content
