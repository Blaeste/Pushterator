"""Pushterator: a tester of push_swap, with the interface of 42pal.

The core (this package, outside cli/) uses the standard library only and
never prints: it runs the program of the student and says what it found.
pswap/cli/ shows it, in the terminal or full screen. Many of its files are
the same in Linerator and Printerator (the kit): what they need to know
about Pushterator is in tester.py.
"""

__version__ = "1.3.3"
# The command, the key in the JSON and in the settings of 42pal; the name in a sentence.
NAME = "pushterator"
TITLE = "Pushterator"
