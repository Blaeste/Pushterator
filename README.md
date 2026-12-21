# Pushterator

<p align="center">
  <img src="docs/images/home.png" alt="The first screen: the push_swap projects found on the computer" width="760">
</p>

A tester for **push_swap** (the subject of 2026, version 1.2). It builds your project on a copy, checks the
Makefile, the code, the README and the norm, runs push_swap (and your checker) on hundreds of cases, tries each
of your four strategies and measures their complexity, checks `--bench`, rates the benchmarks of 100 and 500
numbers, looks for leaks with valgrind, and shows everything live. A visualizer plays your sort, operation by
operation, strategy by strategy.

> A helper tool, not an oracle: it does not cover every test of the evaluation. Test your project yourself
> too.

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

<p align="center">
  <img src="docs/images/run.png" alt="A run: the tests by suite, the strategies, --bench, the benchmarks and their levels" width="760">
</p>

During the run, the checks and the failures show as they come. On the side, each suite fills up with a cell
a test, green or red, and the benchmarks are drawn run after run, a bar each in the color of its level.
Then the whole report. `r` runs again, `v` opens the visualizer, Esc chooses another
folder.

Your project is never touched: Pushterator copies it (without the `.o`, `.a` and programs), and builds and
tests the copy.

## What it checks

| Step | Checks |
|---|---|
| Project | `make` builds `push_swap`, `NAME = push_swap`, the rules `$(NAME) all clean fclean re`, `cc` with `-Wall -Wextra -Werror`, no relink, what `clean`, `fclean` and `re` do, `make bonus` builds `checker`, the norminette |
| Code | no global variable (read in the `.o` with `nm`), no function of the libc but `read`, `write`, `malloc`, `free` and `exit` (a warning only for what the compiler may put there: `memset` and the like, and `calloc` when make compiles with `-O`, read in the commands `make -n` shows and never in what the build printed, so an `echo cc -O2` does not count; what a plain `make` runs, such as `make -C libft`, `cd libft && make` or `make $(NAME)`, is read with `make -n` too, with the variables written before it (`CFLAGS=-O2 make -C libft`), in a throwaway copy) |
| README | its first line in italics with the logins of the 2 learners, the sections Description, Instructions and Resources (with the use of AI), the algorithms with their complexity, the thresholds of the adaptive strategy |
| Errors | `Error` and a newline on the standard error, nothing on the output: not a number, a duplicate, beyond an `int`, also after a selector; nothing at all with no argument |
| Already sorted | no operation for one number, a sorted list, `INT_MIN 0 INT_MAX` |
| Small lists | every permutation of 2, 3, 4 and 5 numbers (the subject sets no limit for them: the number of operations is shown) |
| Random sizes | 6 to 50 numbers, sorted by the checker of Pushterator |
| Strategies | `--simple`, `--medium`, `--complex` and `--adaptive`, each on a sorted list, 3 and 5 numbers, a reversed list, a low, a medium and a high disorder, 100 and 500 random numbers, 500 numbers of a high disorder |
| Complexity | how the operations of each strategy grow from 100 to 500 numbers, against its class: O(n²), O(n√n), O(n log n) (a warning when it grows faster); the adaptive strategy on a high disorder, against the class of the disorder measured |
| Benchmarks | 100 and 500 numbers, `--runs` times: the best, the average, the worst, and the level of the worst |
| `--bench` | the operations still sort, and the standard error gives the disorder in % with two decimals, the total (after `total`, like `total_ops: 7997` in the subject, else right after `ops` or `operations`) and the count of each operation, all checked against Pushterator, and a class like `O(n log n)`; the class of the adaptive strategy, with `--adaptive` for a low, a medium and a high disorder and with `--bench` alone (no selector: the default of the subject) for 100 random numbers and a sorted list, is the one of the regime of the disorder measured (low under 0.2, medium from 0.2 to under 0.5, high from 0.5), a warning otherwise; nothing on the standard error without `--bench` |
| Checker (bonus) | `OK`, `KO` (b not empty too), `Error` for a wrong instruction or wrong numbers (`""` too), nothing with no argument, and your checker on the operations of your push_swap |
| Leaks | a few cases under valgrind: `LEAK` for blocks definitely or indirectly lost, `MEMERR` for an invalid read, write or free, or an uninitialised value, with where it happens |
| Undefined cases | `+5`, `-0` with `0`, `""`, `"3 2 1"` in one string, an unknown or a second selector...: what your push_swap does, never counted |

Each run can also end in `CRASH` (a signal, like SIGSEGV) or `TIMEOUT`. The disorder is the one of the subject:
the share of the pairs of numbers in the wrong order. The numbers come from a seed (`--seed`): the same seed
gives the same cases.

The levels of the benchmarks, for the worst run:

| Numbers | excellent | good | pass (to validate) |
|---|---|---|---|
| 100 | under 700 | under 1500 | under 2000 |
| 500 | under 5500 | under 8000 | under 12000 |

## The visualizer

`v` after a run plays the worst run of the benchmark of 100 with your push_swap;
`./pushterator ../push_swap --visualize` opens it at once (42pal opens it this way). The stacks a and b are drawn
as columns of bars, two numbers a line, each as long as its rank; the numbers the last operation moved shine.
On the side: the operation now, the last ones, the count of each, and a recap: the time push_swap took and
its operations, the operations per number and their level, the strategy and class push_swap gives itself with
`--bench`, the time of the playback, the disorder at the start and now, and the most numbers b held.

<p align="center">
  <img src="docs/images/visualizer.png" alt="The visualizer: the stacks a and b as bars, the operation now, the counts and the recap" width="760">
</p>

| Key | Effect |
|---|---|
| Space | play or pause |
| ← → | one operation back or forward |
| Home | back to the start |
| + - | faster or slower |
| 1 2 3 4 | the same numbers sorted again with `--simple`, `--medium`, `--complex`, `--adaptive` |
| s | another size: 5, 10, 50, 100 or 500 numbers |
| d | another disorder: low, medium, random, reversed |
| n | another list |
| Esc | back to the report |

## Options

| Option | Effect |
|---|---|
| `--plain` | the report line by line, instead of the full screen |
| `--no-color` | no colors |
| `--runs N` | runs of each benchmark (10 by default) |
| `--seed N` | the seed of the random numbers (42 by default) |
| `--timeout S` | seconds a run may take (10 by default) |
| `--only STEPS` | only these steps, comma separated: `errors,sorted,small,random,strategies,complexity,bench,bench_mode,checker,leaks,info` |
| `--no-valgrind`, `--no-norm` | skip the leaks, the norm |
| `--lang en\|fr` | the language; by default the one of 42pal (`~/.42pal/settings.json`), else English |
| `--visualize` | build push_swap and open the visualizer at once (`--size N`: its numbers at first, 100 by default) |
| `--json FILE` | the results in JSON |
| `--stream` | each event on a line of JSON, as it comes |
| `--version` | the version |

The exit code is `0` when everything passes, `1` when something fails, `2` for a wrong use.

## For other tools

`--json` and `--stream` follow the contract of
[libfterator](https://github.com/Blaeste/Libfterator), so that 42pal can run Pushterator from its Testers
menu. The JSON has `"format": 1`, the checks of the project in `conformity`, each run in `tests` (with
`ops` and `level` when there are some), the benchmarks in `bench`, and `error` when the tests could not
run. `suites` gives each suite its name in the language chosen and its row in the panel; a row of
benchmarks has its levels too (`{"key": "bench_100", "name": "100 numbers", "group": "Benchmarks",
"levels": [{"key": "excellent", "name": "excellent", "under": 700}, …], "unit": "operations", "short":
"100"}`), so that 42pal shows the same names, the same panel and the same benchmarks. `--stream` gives
`start`, `step` (`subject`, then `tests`), `check`, `plan` (the number of runs and the suites), `phase`,
`test` and `error`.

## For contributors

```sh
python3 -m unittest
```

The tests use fake push_swap programs written in Python (a selection sort and a radix sort), which nobody can
hand in, and small C projects: never a working push_swap in C. The interface uses textual and rich, copied
into `vendor/` (see [vendor/README.md](vendor/README.md)); the core (`pswap/` outside `cli/`) is standard
library only. Many files are shared with Linerator and Printerator, the testers of get_next_line and
ft_printf: that kit is listed in `KIT.sha256`, and CONTRIBUTING.md says how to change it. The plan, in French,
is in [docs/plans/pushterator.md](docs/plans/pushterator.md).

Before a pull request, read [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Pushterator is under the MIT license: see [LICENSE](LICENSE). The libraries in `vendor/` keep their own
licenses, in [vendor/LICENSES/](vendor/LICENSES/).
