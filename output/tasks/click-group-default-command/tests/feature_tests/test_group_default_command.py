import pytest

import click


def _make_cli(**group_attrs):
    @click.group(default_command="status", **group_attrs)
    @click.option("--verbose", is_flag=True)
    @click.pass_context
    def cli(ctx, verbose):
        click.echo(f"cli verbose={verbose} sub={ctx.invoked_subcommand}")

    @cli.command(help="Show the status.")
    @click.option("--count", default=3)
    def status(count):
        click.echo(f"status count={count}")
        return count

    @cli.command(help="Push changes.")
    def push():
        click.echo("push")
        return "pushed"

    return cli


def test_default_command_attribute():
    group = click.Group("cli", default_command="status")
    assert group.default_command == "status"
    assert click.Group("cli").default_command is None


def test_no_args_runs_default(runner):
    result = runner.invoke(_make_cli())
    assert result.exit_code == 0, result.output
    assert "status count=3" in result.output


def test_group_callback_runs_first_and_sees_invoked_subcommand(runner):
    result = runner.invoke(_make_cli())
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines == ["cli verbose=False sub=status", "status count=3"]


def test_group_options_parsed_then_default_runs(runner):
    result = runner.invoke(_make_cli(), ["--verbose"])
    assert result.exit_code == 0, result.output
    assert "cli verbose=True sub=status" in result.output
    assert "status count=3" in result.output


def test_explicit_subcommand_dispatched(runner):
    result = runner.invoke(_make_cli(), ["push"])
    assert result.exit_code == 0, result.output
    assert "cli verbose=False sub=push" in result.output
    assert "push" in result.output.splitlines()
    assert "status" not in result.output.replace("sub=push", "")


def test_unknown_token_raises_no_such_command(runner):
    result = runner.invoke(_make_cli(), ["bogus"])
    assert result.exit_code == 2
    assert "No such command 'bogus'" in result.output
    assert "status count" not in result.output


def test_unknown_token_exception_type():
    cli = _make_cli()

    with pytest.raises(click.NoSuchCommand):
        cli.main(["bogus"], standalone_mode=False)


def test_default_command_return_value_standalone_false():
    cli = _make_cli()
    assert cli.main([], standalone_mode=False) == 3


def test_result_callback_receives_default_return_value(runner):
    cli = _make_cli()

    @cli.result_callback()
    def process(value, verbose):
        click.echo(f"result={value!r}")

    result = runner.invoke(cli)
    assert result.exit_code == 0, result.output
    assert "result=3" in result.output


def test_usage_shows_optional_command(runner):
    result = runner.invoke(_make_cli(), ["--help"])
    assert result.exit_code == 0, result.output
    assert "[COMMAND] [ARGS]..." in result.output


def test_help_marks_default_command(runner):
    result = runner.invoke(_make_cli(), ["--help"])
    assert result.exit_code == 0, result.output
    assert "Show the status. (default)" in result.output
    assert "Push changes. (default)" not in result.output


def test_help_marks_default_command_without_help(runner):
    @click.group(default_command="run")
    def cli():
        pass

    @cli.command()
    def run():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert any(
        line.split() == ["run", "(default)"] for line in result.output.splitlines()
    )


def test_chain_raises_type_error():
    with pytest.raises(TypeError, match=r"not supported with 'chain=True'"):
        click.Group("cli", chain=True, default_command="status")


def test_unresolvable_default_raises_runtime_error():
    @click.group(default_command="missing")
    def cli():
        pass

    with pytest.raises(RuntimeError, match="Default command 'missing'"):
        cli.main([], standalone_mode=False)


def test_no_args_is_help_defaults_false():
    assert click.Group("cli", default_command="status").no_args_is_help is False


def test_explicit_no_args_is_help_still_shows_help(runner):
    result = runner.invoke(_make_cli(no_args_is_help=True))
    assert result.exit_code == 2
    assert "Usage:" in result.output
    assert "status count" not in result.output


def test_command_collection_source_default(runner):
    source = click.Group("source")

    @source.command()
    def status():
        click.echo("from source")

    cli = click.CommandCollection(sources=[source], default_command="status")
    result = runner.invoke(cli)
    assert result.exit_code == 0, result.output
    assert "from source" in result.output


def test_to_info_dict_includes_default_command():
    cli = _make_cli()

    with click.Context(cli) as ctx:
        info = cli.to_info_dict(ctx)

    assert info["default_command"] == "status"
