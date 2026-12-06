# Add a context-wide `show_envvar` setting that options inherit

Applications built around `auto_envvar_prefix` usually want every option's help to show the environment variable it reads. Today each option has to opt in with `show_envvar=True`. `show_default` does not have this problem, because it already has a context-wide switch. Adding a matching `show_envvar` setting to `Context` lets authors turn it on once, through `context_settings`, and have every option pick it up.

## Required behaviour

### `Context`

- `click.Context.__init__` accepts a new keyword argument `show_envvar: bool | None = None`. It is stored as the attribute `Context.show_envvar`.
- If the argument is `None` and the context has a parent, the value comes from `parent.show_envvar`. A context created with no parent and no value has `ctx.show_envvar is None`.
- A child context given an explicit value keeps that value instead of the parent's. For example, a parent with `True` and a child with `show_envvar=False` gives `child.show_envvar is False`.
- The setting can be passed as `context_settings={"show_envvar": True}` on a command or group. Subcommands of a group inherit it through the normal parent/child context chain.

### `Option`

- The default for `click.Option(show_envvar=...)` changes from `False` to `None`, so `click.Option(["--port"]).show_envvar is None`.
- The effective setting for an option is worked out in this order:
  1. The option's own `show_envvar`, if it is `True` or `False`. An explicit `False` hides the env var even when the context enables it. An explicit `True` shows it even when the context's setting is `False` or `None`.
  2. Otherwise, `ctx.show_envvar`, if there is a context and its value is not `None`.
  3. Otherwise, `False`.

### Help output

When the effective setting is true, the help record must look exactly as it does today with `show_envvar=True`:

- An option with an explicit `envvar="APP_PORT"` gets `[env var: APP_PORT]` in `--help`.
- `Option.get_help_record(ctx)[1]` contains `env var: APP_PORT`.
- An option with no explicit `envvar`, run with `auto_envvar_prefix="APP"`, shows its derived name, for example `[env var: APP_PORT]` for `--port`.
- This also applies inside a subcommand's `--help` when the setting comes from the group's `context_settings`.
- An option that has no env var at all, explicit or derived, shows nothing. The text `env var` must not appear.

### Error messages

- `Option.get_error_hint(ctx)` uses the effective setting. For `click.Option(["--port"], envvar="APP_PORT")` with a context created with `show_envvar=True`, it returns exactly `'--port' (env var: 'APP_PORT')`.
- With `ctx=None`, only the option's own setting counts, and `None` is treated as `False`. An option with an unset `show_envvar` returns `'--port'`.
- As today, error hints list only the explicit `envvar` values, not names derived from `auto_envvar_prefix`.
- In a full invocation, an invalid value such as `--port abc` for an `int` option with `envvar="APP_PORT"` exits with code 2. When the effective setting is true, the output contains `(env var: 'APP_PORT')`. When the option sets `show_envvar=False`, `env var` does not appear.

### Backwards compatibility

When neither the option nor any context sets the flag, behaviour is unchanged:

- `ctx.show_envvar` is `None`.
- `--help` does not mention `env var`, even with `auto_envvar_prefix` set.
- Error messages do not mention `env var`.

Existing uses of `show_envvar=True` and `show_envvar=False` on options keep working as before. `Context.to_info_dict()` output does not change.

## Example

```python
@click.group(context_settings={"show_envvar": True})
def cli(): ...

@cli.command()
@click.option("--name", envvar="APP_NAME")
@click.option("--token", envvar="APP_TOKEN", show_envvar=False)
def sub(name, token): ...
```

`cli sub --help` shows `[env var: APP_NAME]` for `--name` and no env var for `--token`.
