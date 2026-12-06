# Add a `click.Duration` parameter type for human-friendly durations

CLI authors often take timeouts, retention periods or intervals, such as `--timeout 1h30m`. Today each project either writes its own fragile parser or makes users pass raw seconds. A built-in parameter type would give consistent parsing and consistent error messages across Click applications.

## Public API

Add a new parameter type class `Duration` in `click.types` and export it as `click.Duration`, next to `click.DateTime`.

- `click.Duration()` takes no constructor arguments.
- It subclasses `ParamType` and converts values into `datetime.timedelta`.
- The class attribute `name` is `"duration"`, so the default metavar in help output is `DURATION`. For example, `--timeout DURATION`.
- `repr(click.Duration())` is `"DURATION"`.
- `click.Duration().to_info_dict()` returns exactly `{"param_type": "Duration", "name": "duration"}`.
- `convert(value, param, ctx)` follows the standard `ParamType.convert` signature and returns a `timedelta`. It must work when `param` and `ctx` are `None`.

## Conversion rules

1. A value that is already a `timedelta` is returned unchanged. It must be the same object, not a copy.
2. Any other value is converted with `str()`, and surrounding whitespace is stripped. For example, `"  2d \n"` becomes 2 days.
3. A string that is only an integer or a decimal number is a number of seconds. For example, `"45"` is 45 seconds and `"2.5"` is 2.5 seconds.
4. Otherwise the string must consist of one or more `<number><unit>` segments with nothing between them.
   - The number is an integer or a decimal such as `1.5`.
   - The unit is one of the following, matched case-insensitively:

     | Unit | Meaning |
     |------|---------|
     | `w` | weeks |
     | `d` | days |
     | `h` | hours |
     | `m` | minutes |
     | `s` | seconds |
     | `ms` | milliseconds |

   - `ms` means milliseconds. So `250ms` is 250 milliseconds, while `1m5s` is 65 seconds.
5. Segments may appear in any order, so `30m1h` equals `1h30m`. A unit that appears more than once makes the value invalid. Examples are `1h1h` and `1d1d`.

Examples:

| Input | Result |
|-------|--------|
| `90s` | 90 seconds |
| `1.5h` | 90 minutes |
| `2w1d` | 15 days |
| `1H`, `1h30M`, `250MS` | same as their lowercase forms |

## Errors

Any value that does not follow the rules above fails through `self.fail(...)` and raises `click.BadParameter`. The message is:

`{value!r} is not a valid duration.`

The `repr` is of the value exactly as it was given, before stripping. This covers:

- unknown text, such as `abc`
- negative values, such as `-5s`
- the empty string, which gives `'' is not a valid duration.`
- unknown units, such as `1x`
- separators between segments, such as `1h 30m`
- a unit with no number, such as `h`
- repeated units

A value whose magnitude is too large for `timedelta`, such as `"99999999999999999999w"`, must raise the same `BadParameter` message instead of letting an `OverflowError` escape.

On the command line, an invalid value produces Click's usual usage error with exit code 2. The output contains, for example, `'abc' is not a valid duration.`

## Integration with existing features

The type must work with Click's existing machinery without special-casing elsewhere:

- **Defaults:** a `timedelta` default, such as `default=timedelta(minutes=5)`, is passed through unchanged. With `show_default=True` the help shows `default: 0:05:00`, which is the `str()` of the timedelta. A string default such as `"2h"` is parsed.
- **Environment variables:** values from `envvar=`, such as `TIMEOUT=1h30m`, are parsed.
- **Default map:** `default_map` values, such as `{"timeout": "10m"}`, are parsed.
- **Prompts:** `click.prompt("Timeout", type=click.Duration())` shows the error `'nope' is not a valid duration.` on invalid input and asks again. Valid input returns a `timedelta`.

Existing types and behaviour must keep working unchanged.

Example:

```python
@click.command()
@click.option("--timeout", type=click.Duration(), default="5m")
def cli(timeout):
    click.echo(timeout.total_seconds())
```
