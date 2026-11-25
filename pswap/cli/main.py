"""./pushterator [folder] [options]: the command line."""

import argparse

from pswap import __version__

def parse_args(argv):
	parser = argparse.ArgumentParser(prog="pushterator", description="A tester of push_swap, with the interface of 42pal.")
	parser.add_argument("--version", action="version", version=f"pushterator {__version__}")
	return parser.parse_args(argv)

def main(argv=None):
	parse_args(argv)
	return 0
