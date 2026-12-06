from datetime import timedelta

import pytest

import click


def _timeout_cli(**kwargs):
    @click.command()
    @click.option("--timeout", type=click.Duration(), **kwargs)
    def cli(timeout):
        click.echo(repr(timeout))

    return cli


def test_seconds_unit(runner):
    result = runner.invoke(_timeout_cli(), ["--timeout", "90s"])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(seconds=90)!r}\n"


@pytest.mark.parametrize("value", ["1h30m", "30m1h"])
def test_segments_in_any_order(value):
    assert click.Duration().convert(value, None, None) == timedelta(minutes=90)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("45", timedelta(seconds=45)), ("2.5", timedelta(seconds=2.5))],
)
def test_bare_number_is_seconds(value, expected):
    assert click.Duration().convert(value, None, None) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.5h", timedelta(minutes=90)),
        ("250ms", timedelta(milliseconds=250)),
        ("1m5s", timedelta(seconds=65)),
        ("2w1d", timedelta(days=15)),
    ],
)
def test_decimal_and_all_units(value, expected):
    assert click.Duration().convert(value, None, None) == expected


@pytest.mark.parametrize("value", ["1H", "1h30M", "250MS"])
def test_units_case_insensitive(value):
    expected = click.Duration().convert(value.lower(), None, None)
    assert click.Duration().convert(value, None, None) == expected


def test_surrounding_whitespace_stripped():
    assert click.Duration().convert("  2d \n", None, None) == timedelta(days=2)


@pytest.mark.parametrize("value", ["abc", "-5s", "1h1h", "", "1x", "1h 30m", "h"])
def test_invalid_values(runner, value):
    result = runner.invoke(_timeout_cli(), ["--timeout", value])
    assert result.exit_code == 2
    assert f"{value!r} is not a valid duration." in result.output


def test_invalid_value_raises_bad_parameter():
    with pytest.raises(click.BadParameter, match="is not a valid duration."):
        click.Duration().convert("1d1d", None, None)


def test_overflow_is_invalid():
    with pytest.raises(click.BadParameter, match="is not a valid duration."):
        click.Duration().convert("9" * 20 + "w", None, None)


def test_timedelta_passes_through():
    value = timedelta(minutes=5)
    assert click.Duration().convert(value, None, None) is value


def test_timedelta_default(runner):
    cli = _timeout_cli(default=timedelta(minutes=5), show_default=True)
    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(minutes=5)!r}\n"

    result = runner.invoke(cli, ["--help"])
    assert "default: 0:05:00" in result.output


def test_string_default(runner):
    result = runner.invoke(_timeout_cli(default="2h"), [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(hours=2)!r}\n"


def test_envvar(runner):
    cli = _timeout_cli(envvar="TIMEOUT")
    result = runner.invoke(cli, [], env={"TIMEOUT": "1h30m"})
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(minutes=90)!r}\n"


def test_default_map(runner):
    result = runner.invoke(
        _timeout_cli(), [], default_map={"timeout": "10m"}, prog_name="cli"
    )
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(minutes=10)!r}\n"


def test_prompt(runner):
    @click.command()
    def cli():
        value = click.prompt("Timeout", type=click.Duration())
        click.echo(repr(value))

    result = runner.invoke(cli, input="nope\n3m\n")
    assert result.exit_code == 0, result.output
    assert "'nope' is not a valid duration." in result.output
    assert result.output.endswith(f"{timedelta(minutes=3)!r}\n")


def test_help_metavar_and_repr(runner):
    result = runner.invoke(_timeout_cli(), ["--help"])
    assert "--timeout DURATION" in result.output
    assert click.Duration.name == "duration"
    assert repr(click.Duration()) == "DURATION"


def test_to_info_dict():
    assert click.Duration().to_info_dict() == {
        "param_type": "Duration",
        "name": "duration",
    }
