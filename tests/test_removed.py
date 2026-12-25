"""Commands that are gone, and the two default bars."""
import pytest

from conftest import patch_everywhere

from mtg_utils import cli


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr("sys.argv", ["mana_model.py", *argv])
    with pytest.raises(SystemExit) as e:
        cli.main()
    return e.value.code, capsys.readouterr().err


@pytest.mark.parametrize("cmd,argv,instead", [
    ("write", ["deck.txt", "--adds=Opt", "--out=new.txt"], "pass deck.txt"),
    ("fetch", ["deck.txt"], "`verify`"),
    ("selftest", [], "`pytest`"),
    ("skeleton", ["deck.txt"], "`verify` shows the curve"),
    ("contention", ["deck.txt", "--decks=a,b"], "nothing replaces it"),
])
def test_a_removed_command_names_its_replacement(monkeypatch, capsys, cmd,
                                                 argv, instead):
    code, err = _run(monkeypatch, capsys, cmd, *argv)
    assert code == 2
    assert f"`{cmd}` was removed: " in err and instead in err


@pytest.mark.parametrize("cmd,extra,want", [
    ("ceiling", [], 20.0), ("floor", [], 50.0),
    ("ceiling", ["--bar=0"], 0.0), ("floor", ["--bar=0"], 0.0),
])
def test_each_report_has_its_own_bar(monkeypatch, tmp_path, cmd, extra, want):
    """One shared default held `ceiling` at 50%, where it found nothing."""
    deck = tmp_path / "deck.txt"
    deck.write_text("Cmdr\n\n1 Island\n", encoding="utf-8")
    seen = []
    patch_everywhere(monkeypatch, "scry_fetch", lambda *a, **kw: ({}, []))
    patch_everywhere(monkeypatch, f"report_{cmd}",
                     lambda *a, **kw: seen.append(kw["threshold"]))
    monkeypatch.setattr("sys.argv", ["mana_model.py", cmd, str(deck), *extra])
    cli.main()
    assert seen == [want]
