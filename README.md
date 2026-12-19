# logrotategen

Write a logrotate config for your logs, check it with `logrotate -d`, then print it.

If you were searching for it: **how do I write a logrotate config for my app's logs**.

```
pipx install git+https://github.com/bugshunter666/logrotategen
```

There is no PyPI package. The repository and its GitHub release are the only source; the name
`logrotategen` is unclaimed on PyPI, not ours.

```
$ logrotategen --path '/var/log/app/*.log' --daily --rotate 14 --compress --postrotate 'systemctl reload app'
logrotategen 0.1.0
  app  daily, keep 14, compress on, skip empty

VALIDATED
  logrotate -d accepted the config without errors.

=== /etc/logrotate.d/app ===
/var/log/app/*.log {
    daily
    rotate 14
    compress
    notifempty
    sharedscripts
    postrotate
        systemctl reload app
    endscript
}

INSTALL
  1. sudo cp app /etc/logrotate.d/app
  2. sudo logrotate -d /etc/logrotate.d/app   # dry run, prints what would happen
  3. sudo logrotate -f /etc/logrotate.d/app   # rotate once now, to prove it works
```

## Why this exists

A logrotate config looks simple and fails quietly. `rotate 4` silently deletes a week of
logs. `compress` without `delaycompress` breaks programs that still hold the old file open.
A missing `postrotate` means nginx keeps writing to the rotated file. A glob that matches
nothing is accepted without complaint. The result is a disk filling up, or logs vanishing,
weeks later.

`logrotategen` writes the file from explicit choices, runs `logrotate -d` on it, and prints it
only if logrotate accepts it. If `logrotate` is not on the machine, it prints **NOT VALIDATED**
at the top instead of pretending the check happened.

That banner matters: without the binary present, nothing has checked the config's syntax at
all. It is text generated from your choices, not a checked file. Run `logrotate -d` on it
yourself, on a machine that has logrotate, before you deploy it.

## Use it

```
logrotategen --path '/var/log/app/*.log' --daily --rotate 14 --compress
logrotategen --path /var/log/app.log --size 100M --rotate 5 --copytruncate
logrotategen --path /var/log/app.log --weekly --create '0640 www-data adm' --missingok
logrotategen --path /var/log/app.log --daily --json
```

Options: `--path` (repeatable), `--name`, one of `--hourly/--daily/--weekly/--monthly` or
`--size`, `--rotate N`, `--compress`, `--delaycompress`, `--missingok`, `--notifempty`
(default) or `--rotate-empty`, `--create 'MODE USER GROUP'`, `--copytruncate`,
`--postrotate 'command'`, `--out DIR`, `--json`.

Exit codes: `0` generated and validated, `1` generated but `logrotate -d` rejected it,
`3` the input is incomplete or contradictory. When logrotate is not installed the exit code is
`0` with the NOT VALIDATED banner at the top, because nothing failed, nothing was checked either.

## What it refuses, and why

It will not invent a required value:

- no rotation trigger given (neither a frequency nor a size)
- a relative log path, or a path ending in `/`
- `--size` that is not a number with an optional K/M/G suffix
- `--rotate 0`, which would delete the current log
- `--delaycompress` without `--compress`
- `--create` with a malformed mode or a half-filled user/group
- two frequencies at once
- a `--path` that matches nothing, unless you pass `--missingok`

Each of these is an error that names the value, because a plausible default is what makes a
generated config worse than the one you copied.

## Limits, honestly

- `logrotate -d` checks the syntax and simulates one run. It cannot tell you that your
  `postrotate` command is wrong, or that the program will keep writing to the old file.
- Without logrotate installed, the config is checked by nothing at all. The tool says so at
  the top of its output; do not read "generated" as "verified".
- It writes one file for the paths you give it. Multiple independent jobs belong in separate
  runs, one config each.
- It does not manage `journald`, which rotates its own logs.
- Nothing is installed. `--out DIR` writes the file; the install commands are printed for you
  to run.
- Defaults that are not required are shown in the header line (`keep 7`, `compress off`,
  `skip empty`) so nothing is silent.

## Development

```
git clone https://github.com/bugshunter666/logrotategen
cd logrotategen
python3 -m unittest discover -s tests
```

The tests use a real `logrotate` when it is installed and skip that one check when it is not;
the rest run with a stub binary on PATH. No root is needed and nothing is rotated.

## License

MIT
