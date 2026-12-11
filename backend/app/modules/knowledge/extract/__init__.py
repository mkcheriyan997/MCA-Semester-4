"""Bounded document extraction. Parsers run in a separate, resource-limited child process
(``runner.extract``); nothing in a document is ever executed, fetched or followed."""
