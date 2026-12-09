# Contributing to Pushterator

Thanks for your help. Pushterator, a tester for the push_swap project of 42, is a personal project: fixes and
ideas are welcome as issues or pull requests, and the maintainer decides what goes in. Issues and pull requests
may be written in English or French.

## Before you start

- For anything bigger than a small fix (a new check, a change in what passes or fails, a new option), open an
  issue first, so we agree on it before you write code.
- A wrong verdict: open an issue with the command you ran, what Pushterator said, what you expected and what
  `./pushterator --version` prints.
- A security problem: never in a public issue. See [SECURITY.md](SECURITY.md).

## Set up

```sh
git clone https://github.com/Blaeste/Pushterator.git pushterator
cd pushterator
./pushterator --help
```

- You need Python 3.10 or newer, `make` and `cc`. It runs on Linux, WSL and macOS. With valgrind and
  norminette installed, their checks run too (they are skipped without them).
- Nothing to install: the core (`pswap/` outside `pswap/cli/`) uses the standard library only, and the display
  libraries are bundled in `vendor/`. `vendor/` is updated by the maintainer only, as
  [vendor/README.md](vendor/README.md) describes: if something there needs a change, open an issue.

## Check your change

Run the tests from the root of the repository, on Python 3.10 and on a recent Python 3:

```sh
python3 -W error::ResourceWarning -m unittest
```

To run one module only:

```sh
python3 -W error::ResourceWarning -m unittest tests.test_project
```

If you changed a text Pushterator prints, check that it has its translation:

```sh
python3 -m unittest tests.test_locales
```

There is no CI in this repository: the tests are run by hand, so say in the pull request what you ran.

## Rules of the code base

- **English output.** Everything Pushterator prints is written in English in the code, through `t()`
  (`pswap/i18n.py`), and translated in `pswap/locales/fr.json`. A new or changed text needs its French
  translation: `tests/test_locales.py` fails until every text has one.
- **No working push_swap.** Never commit one: the tests use fake push_swap programs written in Python, with
  naive sorts (`tests/fakes.py`), and small C projects that do nothing useful.
- **No subject PDF.** Never commit the subject of 42.
- **42pal reads the output.** `--json` and `--stream` are read by [42pal](https://github.com/Blaeste/42pal)
  (`"format": 1`, the contract of [libfterator](https://github.com/Blaeste/Libfterator)): a change there needs
  a matching change in 42pal.
- **The panel of the suites is shared.** `suites_panel` in `pswap/cli/display.py` is drawn the same way by
  42pal (`tester_panel` in `pal42/cli/display.py`), Linerator and Printerator: change all of them together.
- **Small, focused commits** in the [Conventional Commits](https://www.conventionalcommits.org/) format
  (`feat`, `fix`, `docs`, `test`...), in English, whose subject is a full sentence that says the behavior. For
  example: `fix: the class expected of the adaptive strategy comes from the disorder measured, not from the name of its case`.
- **One topic per pull request.**

## Code of conduct and license

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

By sending a pull request, you agree that your contribution is released under the MIT license of this
repository, in [LICENSE](LICENSE).
