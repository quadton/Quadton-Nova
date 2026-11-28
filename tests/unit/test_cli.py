import pytest

from nova.cli import build_parser


def test_ask_parses_request_and_options():
    argv = ["ask", "do it", "--dir", "a", "--dir", "b", "--conversation", "c"]
    args = build_parser().parse_args(argv)
    assert args.request == "do it"
    assert args.dir == ["a", "b"]
    assert args.conversation == "c"


def test_memory_add_parses_kind():
    args = build_parser().parse_args(["memory", "add", "likes tea", "--kind", "preference"])
    assert (args.action, args.value, args.kind) == ("add", "likes tea", "preference")


def test_unknown_memory_kind_is_rejected():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["memory", "add", "x", "--kind", "nonsense"])


def test_a_command_is_required():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])
