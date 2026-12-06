# Add `conflicts_with` to `click.Option` to reject mutually incompatible options

Many CLIs have options that make no sense together, such as `--json` with `--quiet`, or `--file` with `--stdin`. Today authors write ad-hoc checks in the command body, and the error messages differ from one CLI to the next. A declarative `conflicts_with` argument on `Option` keeps the rule next to the option it belongs to and produces a standard Click usage error.

## Usage

```python
@click.command()
@click.option("--json", "as_json", is_flag=True, conflicts_with="quiet")
@click.option("--quiet", is_flag=True)
def cli(as_json, quiet): ...
```

## Required behaviour

### Constructor and attribute

- `click.Option.__init__` accepts a new keyword argument `conflicts_with: str | Sequence[str] | None = None`. It also works through `@click.option(...)`.
- Each entry is the **Python name** of another parameter of the same command, such as `"quiet"` or `"as_json"`. Arguments can be named as well as options.
- The value is stored as `Option.conflicts_with`, always as a tuple:
  - `None` becomes `()`.
  - A string `"quiet"` becomes `("quiet",)`.
  - A sequence such as `["a", "b"]` becomes `("a", "b")`.

### Introspection

`Option.to_info_dict()` adds a `"conflicts_with"` key, holding a **list** such as `["quiet", "csv"]`, only when the option declares at least one conflict. Options without conflicts produce exactly the same dict as before.

### Validation during parsing

The check runs once all parameters of a command have been processed during argument parsing.

**Unknown names.** If a name in `conflicts_with` doesn't match any parameter of the command, raise a `ValueError` whose message contains `conflicts_with refers to unknown parameter` and the unknown name. This is a programming error, so it is raised on every parse, even when no options are given on the command line. It is not converted into a usage error.

**What counts as explicit.** A value is explicit when its `ParameterSource` is one of these:
- `COMMANDLINE`
- `ENVIRONMENT`, from an explicit `envvar` or from `auto_envvar_prefix`
- `PROMPT`

Values from `DEFAULT` or `DEFAULT_MAP` are never explicit, on either side of the rule.

**The conflict error.** If the declaring option and any parameter it names are both explicit, raise `click.UsageError` with the context attached. In standalone mode this means exit code 2 and the usual usage and error output. The message is:

```
Option {option} cannot be used together with {other}.
```

Both placeholders are the quoted parameter hints Click already uses in error messages such as "Invalid value for ...". Examples:

- `Option '--json' cannot be used together with '--quiet'.`
- `Option '--json' cannot be used together with '--csv'.`, when `conflicts_with=["quiet", "csv"]` and `--json --csv` is given.
- `Option '--name' cannot be used together with '--quiet'.`, when `--name` got its value from a prompt.
- `Option '--stdin' cannot be used together with '[PATH]'.`, for an optional argument `path`, whose hint is its bracketed metavar.

**Order and direction.** The error fires whatever order the user typed the options in. `--quiet --json` reports the same message as `--json --quiet`, naming the declaring option first. The rule is evaluated from the declaring option. Two parameters that are both explicit but have no `conflicts_with` relation between them (for example `--quiet --csv` above) succeed.

**When nothing conflicts.** Using either option alone, or neither, works normally. A `default=True` or a `default_map` value on the other parameter does not conflict, and neither does the declaring option's own default.

**Outside standalone mode.** With `standalone_mode=False`, `main()` propagates the `UsageError`.

### Resilient parsing

When `ctx.resilient_parsing` is true, skip the whole check, including the unknown-name check. This covers `make_context(..., resilient_parsing=True)` and shell completion. For example, `cli.make_context("cli", ["--json", "--quiet"], resilient_parsing=True)` succeeds with `ctx.params == {"as_json": True, "quiet": True}`, and completion still offers option names such as `--help`.

### Compatibility

Commands that don't use `conflicts_with` must behave exactly as before. That includes extra-argument errors, `to_info_dict()` output, defaults, envvars, prompts and completion.
