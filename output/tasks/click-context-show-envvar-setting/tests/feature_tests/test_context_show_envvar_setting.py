import click


def _cli(**option_attrs):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--port", type=int, envvar="APP_PORT", **option_attrs)
    def cli(port):
        click.echo(f"port={port}")

    return cli


def test_context_show_envvar_defaults_to_none():
    ctx = click.Context(click.Command("cli"))
    assert ctx.show_envvar is None


def test_context_show_envvar_inherited_from_parent():
    parent = click.Context(click.Command("cli"), show_envvar=True)
    child = click.Context(click.Command("sub"), parent=parent)
    assert child.show_envvar is True


def test_context_show_envvar_child_overrides_parent():
    parent = click.Context(click.Command("cli"), show_envvar=True)
    child = click.Context(click.Command("sub"), parent=parent, show_envvar=False)
    assert child.show_envvar is False


def test_option_show_envvar_defaults_to_none():
    assert click.Option(["--port"]).show_envvar is None


def test_context_settings_shows_explicit_envvar(runner):
    result = runner.invoke(_cli(), ["--help"])
    assert result.exit_code == 0
    assert "[env var: APP_PORT]" in result.output


def test_context_settings_shows_auto_envvar(runner):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--port")
    def cli(port):
        pass

    result = runner.invoke(cli, ["--help"], auto_envvar_prefix="APP")
    assert result.exit_code == 0
    assert "[env var: APP_PORT]" in result.output


def test_option_false_overrides_context_true(runner):
    result = runner.invoke(_cli(show_envvar=False), ["--help"])
    assert result.exit_code == 0
    assert "env var" not in result.output


def test_option_true_without_context_setting():
    opt = click.Option(["--port"], envvar="APP_PORT", show_envvar=True)
    ctx = click.Context(click.Command("cli", params=[opt]))
    assert ctx.show_envvar is None
    assert "env var: APP_PORT" in opt.get_help_record(ctx)[1]


def test_option_true_overrides_context_false():
    opt = click.Option(["--port"], envvar="APP_PORT", show_envvar=True)
    ctx = click.Context(click.Command("cli", params=[opt]), show_envvar=False)
    assert "env var: APP_PORT" in opt.get_help_record(ctx)[1]


def test_subcommand_inherits_from_group_context(runner):
    @click.group(context_settings={"show_envvar": True})
    def cli():
        pass

    @cli.command()
    @click.option("--name", envvar="APP_NAME")
    def sub(name):
        pass

    result = runner.invoke(cli, ["sub", "--help"])
    assert result.exit_code == 0
    assert "[env var: APP_NAME]" in result.output


def test_error_hint_includes_envvar_from_context(runner):
    result = runner.invoke(_cli(), ["--port", "abc"])
    assert result.exit_code == 2
    assert "(env var: 'APP_PORT')" in result.output


def test_error_hint_respects_option_false(runner):
    result = runner.invoke(_cli(show_envvar=False), ["--port", "abc"])
    assert result.exit_code == 2
    assert "env var" not in result.output


def test_get_error_hint_uses_context_setting():
    opt = click.Option(["--port"], envvar="APP_PORT")
    ctx = click.Context(click.Command("cli", params=[opt]), show_envvar=True)
    assert opt.get_error_hint(ctx) == "'--port' (env var: 'APP_PORT')"


def test_get_error_hint_without_context_treats_unset_as_false():
    opt = click.Option(["--port"], envvar="APP_PORT")
    assert opt.show_envvar is None
    assert opt.get_error_hint(None) == "'--port'"


def test_option_without_envvar_shows_nothing(runner):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--port", help="The port.")
    def cli(port):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "env var" not in result.output


def test_default_behaviour_unchanged(runner):
    @click.command()
    @click.option("--port", type=int, envvar="APP_PORT", help="The port.")
    @click.pass_context
    def cli(ctx, port):
        click.echo(f"show_envvar={ctx.show_envvar}")

    result = runner.invoke(cli, [], auto_envvar_prefix="APP")
    assert result.exit_code == 0
    assert "show_envvar=None" in result.output

    result = runner.invoke(cli, ["--help"], auto_envvar_prefix="APP")
    assert result.exit_code == 0
    assert "env var" not in result.output

    result = runner.invoke(cli, ["--port", "abc"])
    assert result.exit_code == 2
    assert "env var" not in result.output
