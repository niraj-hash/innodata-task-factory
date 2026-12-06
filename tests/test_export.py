from factory.export import scan_for_secrets


def test_scan_finds_key_without_returning_it(tmp_path, monkeypatch):
    fake = "sk-ant-" + "x" * 40
    (tmp_path / "a.log").write_text(f"token={fake}\n")
    (tmp_path / "b.txt").write_text("nothing here\n")
    findings = scan_for_secrets(tmp_path)
    assert findings == ["a.log: Anthropic key"]
    assert all(fake not in f for f in findings)


def test_scan_finds_exact_env_value(tmp_path, monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "plain-looking-value-1234567890")
    (tmp_path / "c.json").write_text('{"x": "plain-looking-value-1234567890"}')
    assert scan_for_secrets(tmp_path) == ["c.json: value of a secret environment variable"]
