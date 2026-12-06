# Add `Group(default_command=...)` to run a subcommand when none is given

Tools like `git stash` or `pip cache` run a sensible default action when called without a subcommand. With Click today, an author has to enable `invoke_without_command` and call `ctx.invoke` on the default command by hand. That loses the command's own parameter-default handling and the group's result-callback semantics. A first-class option should make this a one-liner:

```python
@click.group(default_command="status")
def cli():
    ...

@cli.command(help="Show the status.")
@click.option("--count", default=3)
def status(count):
    ...
```

Running `cli` with no subcommand should behave as if `cli status` had been typed.

## Required behaviour

### Constructor and attribute

- Add a keyword parameter `default_command: str | None = None` to `click.Group`.
- Store it on the instance as `group.default_command`. It is `None` when not given.
- It must also work through `@click.group(default_command=...)` and through `click.CommandCollection(sources=[...], default_command=...)`.
- Passing `default_command` together with `chain=True` raises `TypeError` when the group is constructed. The message must contain `not supported with 'chain=True'`.

### Interaction with existing options

- **`no_args_is_help`:** when it is not passed explicitly, it defaults to `False` if `default_command` is set. Otherwise the current default stays (the opposite of `invoke_without_command`).
- **Explicit `no_args_is_help=True`:** this still wins. Calling the group with no arguments shows the help/usage (output contains `Usage:`) and exits with code 2, without running the default command.
- **Usage line:** when `subcommand_metavar` is not given and a default command is set, the usage line shows the subcommand as optional, using `[COMMAND] [ARGS]...`.
- **`invoke_without_command`:** if both are set, the default command takes precedence.

### Invocation with no subcommand

When the group is invoked and no subcommand token remains after the group's own options are parsed (for example `cli` or `cli --verbose`):

1. **Lookup:** the default command is looked up by name with the group's normal command lookup (`get_command`), so a `CommandCollection` finds commands in its sources.
2. **Missing command:** if the name cannot be resolved, raise `RuntimeError` with a message containing `Default command '<name>'`. For example: `Default command 'missing' is not a registered subcommand of the group 'cli'.`
3. **Group callback first:** set `ctx.invoked_subcommand` to the default command's name, then run the group's callback. The group callback can therefore see the default command's name.
4. **Default command second:** invoke the default command in its own sub-context with no arguments, so its parameter defaults apply (for example `--count` gets `3`).
5. **Return value:** the default command's return value goes through the group's result callback, if one is registered, exactly as for an explicitly named subcommand. With `standalone_mode=False`, `main()` returns that value.

### Existing dispatch must not change

- An explicitly named subcommand (`cli push`) is dispatched as before. The default command does not run, and `ctx.invoked_subcommand` is the named command.
- An unknown first token (`cli bogus`) still raises `click.NoSuchCommand`. The output contains `No such command 'bogus'` and the exit code is 2 in standalone mode. There is no fallback to the default command.

### Help output

- In the group's "Commands" help section, the default command's row has ` (default)` appended to its short help. The word `default` must be translatable. For example, a row reads `status  Show the status. (default)`.
- If the default command has no help text, the row shows only `(default)` after the command name, with no stray leading space.
- Other commands' rows are unchanged.

### `to_info_dict()`

- `Group.to_info_dict(ctx)` includes a `"default_command"` key with the name when a default command is set.
- When it is not set, the key is omitted, so existing info-dict output stays the same.

All other existing `Group`, `CommandCollection`, chain-mode, and `invoke_without_command` behaviour must keep working unchanged.
