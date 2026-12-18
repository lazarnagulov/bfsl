import pytest

from bfsl import __version__
from bfsl.cli import build_parser, main


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_generate_defaults():
    args = build_parser().parse_args(["generate", "spec.bfsl"])
    assert (args.spec, args.target, args.output) == ("spec.bfsl", "c", "build")


def test_command_is_required():
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
