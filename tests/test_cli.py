import json

from schedule_hub.cli import main


def test_add_json_and_yes_then_week(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SCHEDULE_DATA", str(tmp_path / "s.json"))
    monkeypatch.setenv("SCHEDULE_TODAY", "2026-12-14")
    assert main(["add", "orchestra", "on", "fridays", "16:00-18:00", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "add"
    assert main(["add", "orchestra on fridays 16:00-18:00", "--yes"]) == 0
    capsys.readouterr()
    main(["week"])
    out = capsys.readouterr().out
    assert "16:00–18:00  Orchestra" in out and "Fri 18.12." in out
