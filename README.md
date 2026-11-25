# Pushterator

A tester for **push_swap**, with the interface of [42pal](https://github.com/Blaeste/42pal): the moving 42PAL
logo, the cards, the colors. It builds your project on a copy, checks the Makefile and the norm, runs
push_swap (and your checker) on hundreds of cases, scores the benchmarks of 100 and 500 numbers, looks for
leaks with valgrind, and shows everything live. A visualizer plays your sort, operation by operation.

## Install

Nothing to install: Python 3.10 or newer (the system one on the campus machines), `make` and `cc`.

```sh
git clone https://github.com/Blaeste/Pushterator.git pushterator
cd pushterator
./pushterator
```

Linux, WSL and macOS. valgrind and norminette are optional: without them, their checks are skipped.

## Use it

```sh
./pushterator                     # full screen: it finds your push_swap, or you type its folder
./pushterator ../push_swap        # full screen, this project at once
./pushterator ../push_swap --plain    # the report line by line (also when the output is a pipe)
```

In full screen, the first screen lists the push_swap projects found in your home folder (a folder whose
Makefile builds push_swap), the one tested last first. Type a path and the list follows it, with the
folders inside (★ for a project, `..` to go up): ↑↓ move, Enter opens a folder or tests a project, Tab
completes.

During the run, the checks and the failures show as they come, with a bar of the tests and the benchmarks
drawn run after run. Then the whole report. `r` runs again, `v` opens the visualizer, Esc chooses another
folder.

Your project is never touched: Pushterator copies it (without the `.o`, `.a` and programs), and builds and
tests the copy.

## What it checks

| Step | Checks |
|---|---|
| Project | `make` builds `push_swap`, `NAME = push_swap`, the rules `$(NAME) all clean fclean re`, `cc` with `-Wall -Wextra -Werror`, no relink, what `clean`, `fclean` and `re` do, `make bonus` builds `checker`, the norminette |
| Errors | `Error` and a newline on the standard error, nothing on the output: not a number, a duplicate, beyond an `int`; nothing at all with no argument |
| Already sorted | no operation for one number, a sorted list, `INT_MIN 0 INT_MAX` |
| Small lists | every permutation of 2, 3, 4 and 5 numbers: 1 operation at most for 2, 3 for 3, 12 for 5 |
| Random sizes | 6 to 50 numbers, sorted by the checker of Pushterator |
| Benchmarks | 100 and 500 numbers, `--runs` times: the best, the average, the worst, and the points of the worst |
| Checker (bonus) | `OK`, `KO` (b not empty too), `Error` for a wrong instruction or wrong numbers, nothing with no argument, and your checker on the operations of your push_swap |
| Leaks | a few cases under valgrind: `LEAK` for blocks definitely or indirectly lost, `MEMERR` for an invalid read, write or free, or an uninitialised value, with where it happens |
| Undefined cases | `+5`, `-0` with `0`, `""`, `"3 2 1"` in one string...: what your push_swap does, never counted |

Each run can also end in `CRASH` (a signal, like SIGSEGV) or `TIMEOUT`. The numbers come from a seed
(`--seed`): the same seed gives the same cases.

The points of the benchmarks, for the worst run:

| Numbers | 5 | 4 | 3 | 2 | 1 |
|---|---|---|---|---|---|
| 100 | under 700 | under 900 | under 1100 | under 1300 | under 1500 |
| 500 | under 5500 | under 7000 | under 8500 | under 10000 | under 11500 |

## The visualizer

`v` after a run plays the worst run of the benchmark of 100 with your push_swap. The stacks a and b are
drawn as bars, each number as high as its rank.

| Key | Effect |
|---|---|
| Space | play or pause |
| ← → | one operation back or forward |
| + - | faster or slower |
| s | another size: 5, 100 or 500 numbers |
| n | another list of the same size |
| Esc | back to the report |

## Options

| Option | Effect |
|---|---|
| `--plain` | the report line by line, instead of the full screen |
| `--runs N` | runs of each benchmark (10 by default) |
| `--seed N` | the seed of the random numbers (42 by default) |
| `--timeout S` | seconds a run may take (10 by default) |
| `--only STEPS` | only these steps, comma separated: `errors,sorted,small,random,bench,checker,leaks,info` |
| `--no-valgrind`, `--no-norm` | skip the leaks, the norm |
| `--lang en\|fr` | the language; by default the one of 42pal (`~/.42pal/settings.json`), else English |
| `--json FILE` | the results in JSON |
| `--stream` | each event on a line of JSON, as it comes |

The exit code is `0` when everything passes, `1` when something fails, `2` for a wrong use.

## For other tools

`--json` and `--stream` follow the contract of
[libfterator](https://github.com/Blaeste/Libfterator), so that 42pal can run Pushterator from its Testers
menu. The JSON has `"format": 1`, the checks of the project in `conformity`, each run in `tests` (with
`ops` and `points` when there are some), the benchmarks in `bench` and in `notes`, and `error` when the
tests could not run. `--stream` gives `start`, `step` (`subject`, then `tests`), `check`, `plan`, `phase`,
`test` and `error`.

## For contributors

```sh
python3 -m unittest
```

The tests use fake push_swap programs written in Python (naive sorts, never a real solution) and small C
projects. The interface uses textual and rich, copied into `vendor/` (see
[vendor/README.md](vendor/README.md)); the core (`pswap/` outside `cli/`) is standard library only. The
plan, in French, is in [docs/plans/pushterator.md](docs/plans/pushterator.md).
