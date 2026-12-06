import pytest

import click


def _make_cli(**option_attrs):
    @click.command()
    @click.option("--json", "as_json", is_flag=True, conflicts_with="quiet")
    @click.option("--quiet", is_flag=True, **option_attrs)
    def cli(as_json, quiet):
        click.echo(f"json={as_json} quiet={quiet}")

    return cli


@pytest.mark.parametrize(
    ("value", "expect"),
    [(None, ()), ("quiet", ("quiet",)), (["a", "b"], ("a", "b"))],
)
def test_conflicts_with_stored_as_tuple(value, expect):
    opt = click.Option(["--json"], is_flag=True, conflicts_with=value)
    assert opt.conflicts_with == expect


def test_both_on_command_line_is_usage_error(runner):
    result = runner.invoke(_make_cli(), ["--json", "--quiet"])
    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert "Option '--json' cannot be used together with '--quiet'." in result.output


def test_both_raise_usage_error_outside_standalone():
    with pytest.raises(click.UsageError, match="cannot be used together with"):
        _make_cli().main(["--json", "--quiet"], standalone_mode=False)


@pytest.mark.parametrize(
    ("args", "expect"),
    [
        (["--json"], "json=True quiet=False"),
        (["--quiet"], "json=False quiet=True"),
        ([], "json=False quiet=False"),
    ],
)
def test_either_alone_succeeds(runner, args, expect):
    result = runner.invoke(_make_cli(), args)
    assert result.exit_code == 0, result.output
    assert result.output.strip() == expect


def test_reversed_order_still_errors(runner):
    result = runner.invoke(_make_cli(), ["--quiet", "--json"])
    assert result.exit_code == 2
    assert "Option '--json' cannot be used together with '--quiet'." in result.output


def test_envvar_counts_as_explicit(runner):
    cli = _make_cli(envvar="APP_QUIET")
    result = runner.invoke(cli, ["--json"], env={"APP_QUIET": "1"})
    assert result.exit_code == 2
    assert "cannot be used together with" in result.output


def test_auto_envvar_prefix_counts_as_explicit(runner):
    result = runner.invoke(
        _make_cli(), ["--json"], env={"APP_QUIET": "1"}, auto_envvar_prefix="APP"
    )
    assert result.exit_code == 2
    assert "cannot be used together with" in result.output


def test_default_map_does_not_conflict(runner):
    result = runner.invoke(_make_cli(), ["--json"], default_map={"quiet": True})
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "json=True quiet=True"


def test_default_does_not_conflict(runner):
    result = runner.invoke(_make_cli(default=True), ["--json"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "json=True quiet=True"


def test_declaring_option_from_default_does_not_conflict(runner):
    @click.command()
    @click.option("--level", default=1, conflicts_with="quiet")
    @click.option("--quiet", is_flag=True)
    def cli(level, quiet):
        click.echo(f"level={level} quiet={quiet}")

    result = runner.invoke(cli, ["--quiet"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "level=1 quiet=True"


def test_prompt_counts_as_explicit(runner):
    @click.command()
    @click.option("--name", prompt=True, conflicts_with="quiet")
    @click.option("--quiet", is_flag=True)
    def cli(name, quiet):
        click.echo(f"name={name}")

    result = runner.invoke(cli, ["--quiet"], input="bob\n")
    assert result.exit_code == 2
    assert "Option '--name' cannot be used together with '--quiet'." in result.output


def test_conflict_with_argument(runner):
    @click.command()
    @click.option("--stdin", "use_stdin", is_flag=True, conflicts_with="path")
    @click.argument("path", required=False)
    def cli(use_stdin, path):
        click.echo(f"stdin={use_stdin} path={path}")

    result = runner.invoke(cli, ["--stdin", "data.txt"])
    assert result.exit_code == 2
    assert "Option '--stdin' cannot be used together with '[PATH]'." in result.output

    result = runner.invoke(cli, ["data.txt"])
    assert result.exit_code == 0, result.output


def test_multiple_names(runner):
    @click.command()
    @click.option("--json", "as_json", is_flag=True, conflicts_with=["quiet", "csv"])
    @click.option("--quiet", is_flag=True)
    @click.option("--csv", is_flag=True)
    def cli(as_json, quiet, csv):
        click.echo("ok")

    result = runner.invoke(cli, ["--json", "--csv"])
    assert result.exit_code == 2
    assert "Option '--json' cannot be used together with '--csv'." in result.output

    result = runner.invoke(cli, ["--quiet", "--csv"])
    assert result.exit_code == 0, result.output


def test_unknown_name_raises_value_error(runner):
    @click.command()
    @click.option("--json", "as_json", is_flag=True, conflicts_with="missing")
    def cli(as_json):
        pass

    result = runner.invoke(cli, [])
    assert isinstance(result.exception, ValueError)
    assert "conflicts_with refers to unknown parameter" in str(result.exception)
    assert "missing" in str(result.exception)


def test_resilient_parsing_skips_check():
    from click.shell_completion import ShellComplete

    cli = _make_cli()
    ctx = cli.make_context("cli", ["--json", "--quiet"], resilient_parsing=True)
    assert ctx.params == {"as_json": True, "quiet": True}

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    values = [item.value for item in comp.get_completions(["--json", "--quiet"], "-")]
    assert "--help" in values


def test_to_info_dict_includes_conflicts_with():
    opt = click.Option(["--json"], is_flag=True, conflicts_with=("quiet", "csv"))
    assert opt.to_info_dict()["conflicts_with"] == ["quiet", "csv"]
