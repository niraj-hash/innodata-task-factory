# Complete boolean values for `BOOL`-typed options and arguments

## Motivation

A non-flag boolean option such as `--cache BOOLEAN` accepts values like `true`, `false`, `yes`, `no`, `on`, `off`, `1` and `0`. Pressing TAB after it currently suggests nothing. `Choice` parameters already complete their values through `ParamType.shell_complete`. Boolean parameters should offer the same completion.

## Required behaviour

Override `shell_complete` on `click.types.BoolParamType`, the class of the `click.BOOL` instance, with the standard `ParamType` signature:

```python
def shell_complete(
    self, ctx: Context, param: Parameter, incomplete: str
) -> list[CompletionItem]: ...
```

It returns a list of `click.shell_completion.CompletionItem` objects. Every item has the default type `"plain"`, and its `value` is the suggested string.

### Which values are suggested

- **Empty input.** When `incomplete` is the empty string, return exactly `true` then `false`, in that order.
- **Non-empty input.** Lower-case `incomplete`. Keep every candidate from this ordered list that starts with it, preserving the list order:

  `true`, `false`, `yes`, `no`, `on`, `off`, `1`, `0`

- **Case.** Matching is case-insensitive. `Y` gives `["yes"]` and `TR` gives `["true"]`. The suggestions themselves are always the lower-case spellings above.
- **Single letters.** The single-letter states `t`, `f`, `y` and `n` are accepted by the type, but they are never suggested. For example, `t` gives `["true"]`, not `["t", "true"]`.
- **No match.** Input that matches no candidate returns an empty list. `fa` gives `["false"]`, `fax` gives `[]`, and `x` gives `[]`.

Expected results for non-empty input:

| incomplete | suggestions        |
|------------|--------------------|
| `t`        | `["true"]`         |
| `f`        | `["false"]`        |
| `y`        | `["yes"]`          |
| `n`        | `["no"]`           |
| `o`        | `["on", "off"]`    |
| `of`       | `["off"]`          |
| `1`        | `["1"]`            |
| `0`        | `["0"]`            |

### Through the completion machinery

This must work end to end through `ShellComplete.get_completions(args, incomplete)` in the following cases.

**Option value.** Take a command with `click.Option(["--cache"], type=click.BOOL)`. Completing after `["--cache"]` with `""` yields `true`, `false`. The prefix and case rules above apply in the same way.

**Positional argument.** Take a command with `click.Argument(["value"], type=click.BOOL)`. Completing with `""` yields `true`, `false`, and completing with `o` yields `on`, `off`.

**Bash output.** `BashComplete.format_completion` renders the empty-input suggestions for `--cache` as `plain,true` and `plain,false`.

### Existing behaviour that must keep working

- **Custom callbacks.** A `shell_complete` callback given to the parameter still takes precedence over the type's completion. Such a callback may call `param.type.shell_complete(ctx, param, incomplete)` itself. For example, a callback that upper-cases those results yields `["TRUE", "FALSE"]` for `""`.
- **Flag options.** Flag options (`is_flag=True`) still take no value. With a `--verbose` flag followed by a `BOOL` argument, completing `y` after `["--verbose"]` completes the argument and yields `["yes"]`.
- **Parsing and conversion.** All other parsing, conversion and completion behaviour is unchanged.

### Example

```python
import click

ctx = click.Context(click.Command("cli"))
param = click.Option(["--cache"], type=click.BOOL)

[c.value for c in click.BOOL.shell_complete(ctx, param, "")]   # ["true", "false"]
[c.value for c in click.BOOL.shell_complete(ctx, param, "O")]  # ["on", "off"]
```
