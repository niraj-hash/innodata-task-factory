import pytest

import click
from click.shell_completion import ShellComplete


def _get_completions(cli, args, incomplete):
    comp = ShellComplete(cli, {}, cli.name, "_CLICK_COMPLETE")
    return comp.get_completions(args, incomplete)


def _get_words(cli, args, incomplete):
    return [c.value for c in _get_completions(cli, args, incomplete)]


def _bool_option_cli(**kwargs):
    return click.Command(
        "cli", params=[click.Option(["--cache"], type=click.BOOL, **kwargs)]
    )


def _type_complete(incomplete):
    cli = _bool_option_cli()
    ctx = click.Context(cli)
    param = cli.params[0]
    return click.BOOL.shell_complete(ctx, param, incomplete)


def test_items_are_plain_completion_items():
    from click.shell_completion import CompletionItem

    items = _type_complete("")
    assert items
    assert all(isinstance(item, CompletionItem) for item in items)
    assert all(item.type == "plain" for item in items)


def test_empty_incomplete_suggests_true_false():
    assert [c.value for c in _type_complete("")] == ["true", "false"]


def test_option_value_empty_incomplete():
    assert _get_words(_bool_option_cli(), ["--cache"], "") == ["true", "false"]


@pytest.mark.parametrize(
    ("incomplete", "expect"),
    [
        ("t", ["true"]),
        ("f", ["false"]),
        ("y", ["yes"]),
        ("n", ["no"]),
        ("o", ["on", "off"]),
        ("of", ["off"]),
        ("1", ["1"]),
        ("0", ["0"]),
    ],
)
def test_prefix_matches(incomplete, expect):
    assert _get_words(_bool_option_cli(), ["--cache"], incomplete) == expect


@pytest.mark.parametrize(("incomplete", "expect"), [("Y", ["yes"]), ("TR", ["true"])])
def test_case_insensitive(incomplete, expect):
    assert _get_words(_bool_option_cli(), ["--cache"], incomplete) == expect


def test_single_letter_states_not_suggested():
    words = [c.value for c in _type_complete("t")]
    assert "t" not in words
    assert words == ["true"]


def test_no_match_returns_empty_list():
    # Suggestions narrow to nothing once the typed value stops matching.
    cli = _bool_option_cli()
    assert _get_words(cli, ["--cache"], "fa") == ["false"]
    assert _get_words(cli, ["--cache"], "fax") == []
    assert _type_complete("x") == []


def test_boolean_argument_completion():
    cli = click.Command("cli", params=[click.Argument(["value"], type=click.BOOL)])
    assert _get_words(cli, [], "") == ["true", "false"]
    assert _get_words(cli, [], "o") == ["on", "off"]


def test_custom_shell_complete_takes_precedence():
    def custom(ctx, param, incomplete):
        items = param.type.shell_complete(ctx, param, incomplete)
        return [c.value.upper() for c in items]

    cli = _bool_option_cli(shell_complete=custom)
    assert _get_words(cli, ["--cache"], "") == ["TRUE", "FALSE"]


def test_flag_option_does_not_consume_value_completion():
    cli = click.Command(
        "cli",
        params=[
            click.Option(["--verbose"], is_flag=True),
            click.Argument(["value"], type=click.BOOL),
        ],
    )
    # The flag takes no value, so the next token completes the argument.
    assert _get_words(cli, ["--verbose"], "y") == ["yes"]


def test_bash_formatting():
    from click.shell_completion import BashComplete

    cli = _bool_option_cli()
    comp = BashComplete(cli, {}, "cli", "_CLI_COMPLETE")
    items = comp.get_completions(["--cache"], "")
    assert [comp.format_completion(item) for item in items] == [
        "plain,true",
        "plain,false",
    ]
