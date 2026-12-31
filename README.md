# logrotategen

Writes a logrotate config for your logs, checks it with logrotate -d, then prints it.

```
pipx install logrotategen
```

- Generates the config from the retention you ask for, and validates it before you install it.
- Shows the exact file it would write, so you can review it before it goes into /etc/logrotate.d.

## Example

```
logrotategen 0.1.1
  app  daily, keep 14, compress on, skip empty

VALIDATED
  logrotate -d accepted the config without errors.

=== /etc/logrotate.d/app ===
/tmp/lrtest/app.log {
    daily
    rotate 14
    compress
    notifempty
}

INSTALL
  1. sudo cp app /etc/logrotate.d/app
  2. sudo logrotate -d /etc/logrotate.d/app   # dry run, prints what would happen
  3. sudo logrotate -f /etc/logrotate.d/app   # rotate once now, to prove it works
```

MIT. Source and issues: https://github.com/bugshunter666/logrotategen
