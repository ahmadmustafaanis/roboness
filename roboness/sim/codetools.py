"""Tools the agent writes at runtime: Python code built on the episode's base tools.

define() turns a name, typed parameters and a function body into a tool that later calls can run by name.
The code sees only its parameters, the episode's base tools as functions (each returns a dict), tools defined
earlier in the episode, the math module and a few builtins. Imports and names or attributes starting with "_"
(other than a bare _) are rejected, so the code cannot reach the simulator object (for example to move a block
directly) and success stays earned through the robot's actions. This guards the benchmark; it is not a sandbox for
hostile code.
"""

from __future__ import annotations

import ast
import builtins
import dis
import keyword
import math
import re
import sys
import textwrap
import traceback
from types import CodeType
from typing import Any, Callable

NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
TYPES: dict[str, Callable[[Any], Any]] = {"number": float, "string": str}
MAX_LINES = 100_000  # Python lines one tool call may run
MAX_BASE_CALLS = 200  # base tool calls one tool call may make
SAFE_BUILTINS = {
	n: getattr(builtins, n)
	for n in (
		"abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int", "isinstance", "len", "list", "map",
		"max", "min", "range", "reversed", "round", "sorted", "str", "sum", "tuple", "zip",
		"Exception", "RuntimeError", "ValueError",
	)
}
RESERVED = {"define_tool", "math", *SAFE_BUILTINS}


class BudgetExceeded(BaseException):
	"""Raised inside tool code that runs too long. A BaseException, so `except Exception` in the code cannot swallow it."""


def _check_name(name: str, what: str) -> None:
	if not NAME.match(name) or keyword.iskeyword(name):
		raise ValueError(f"bad {what} name {name!r}: use 1-40 lowercase letters, digits and _, starting with a letter")


def _globals_used(code: CodeType) -> set[str]:
	"""Names the code reads from module scope, in nested functions too."""
	names = {
		str(i.argval)
		for i in dis.get_instructions(code)
		if i.opname in ("LOAD_GLOBAL", "LOAD_NAME", "LOAD_FROM_DICT_OR_GLOBALS")
	}
	for const in code.co_consts:
		if isinstance(const, CodeType):
			names |= _globals_used(const)
	return names


class CodeTools:
	"""The tools defined during one episode."""

	def __init__(self, base: dict[str, Callable[..., Any]]) -> None:
		self.params: dict[str, dict[str, str]] = {}
		self.lines = 0
		self.base_calls = 0
		self.ns: dict[str, Any] = {"__builtins__": SAFE_BUILTINS, "math": math}
		for name, fn in base.items():
			self.ns[name] = self._counted(fn)

	def _counted(self, fn: Callable[..., Any]) -> Callable[..., Any]:
		def wrapper(*args: Any, **kwargs: Any) -> Any:
			self.base_calls += 1
			if self.base_calls > MAX_BASE_CALLS:
				raise BudgetExceeded(f"more than {MAX_BASE_CALLS} base tool calls")
			return fn(*args, **kwargs)

		return wrapper

	def has(self, name: str) -> bool:
		return name in self.params

	def define(self, name: str, params: dict[str, str], code: str) -> dict:
		_check_name(name, "tool")
		if name in RESERVED or (name in self.ns and name not in self.params):
			raise ValueError(f"{name!r} is already taken by a built-in tool or name")
		for p, t in params.items():
			_check_name(p, "parameter")
			if t not in TYPES:
				raise ValueError(f"parameter {p!r} has type {t!r}; use one of {sorted(TYPES)}")
		source = f"<tool {name}>"
		try:
			body = ast.parse(textwrap.dedent(code), filename=source).body
		except SyntaxError as e:
			raise ValueError(f"SyntaxError at line {e.lineno}: {e.msg}") from None
		for node in ast.walk(ast.Module(body=body, type_ignores=[])):
			if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)):
				raise ValueError(f"line {node.lineno}: imports, global and nonlocal are not allowed")
			attr = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
			if attr.startswith("_") and attr != "_":  # a bare _ (throwaway variable) reaches nothing
				raise ValueError(f"line {node.lineno}: names starting with _ are not allowed ({attr})")
		module = ast.parse(f"def {name}({', '.join(params)}):\n\tpass", filename=source)
		module.body[0].body = body or [ast.Pass()]
		ast.fix_missing_locations(module)
		compiled = compile(module, source, "exec")
		# Catch unknown names now, not on every call: models often assume the scene's values are variables.
		unknown = sorted(_globals_used(compiled) - set(self.ns) - set(SAFE_BUILTINS) - {name})
		if unknown:
			functions = ", ".join(n for n in self.ns if n not in ("__builtins__", "math"))
			raise ValueError(
				f"unknown names {unknown}. Tool code sees only its parameters, its own variables, math, basic builtins and "
				f"these functions: {functions}. Read positions from get_scene(), "
				'e.g. x, y, z = get_scene()["blocks"]["red_block"]'
			)
		exec(compiled, self.ns)
		self.params[name] = dict(params)
		return {"ok": True, "defined": name, "params": params}

	def call(self, name: str, args: dict) -> dict:
		fn = self.ns[name]
		kwargs = {p: TYPES[t](args[p]) for p, t in self.params[name].items()}
		self.lines = self.base_calls = 0

		def trace_lines(frame: Any, event: str, arg: Any) -> Any:
			if event == "line":
				self.lines += 1
				if self.lines > MAX_LINES:
					raise BudgetExceeded(f"more than {MAX_LINES} lines run")
			return trace_lines

		def trace_calls(frame: Any, event: str, arg: Any) -> Any:
			# Count lines only in tool code, so the sim's own Python is not slowed down.
			return trace_lines if frame.f_code.co_filename.startswith("<tool ") else None

		previous = sys.gettrace()
		sys.settrace(trace_calls)
		try:
			return {"result": fn(**kwargs)}
		except (Exception, BudgetExceeded) as e:
			frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename.startswith("<tool ")]
			where = f" in {frames[-1].filename[6:-1]} line {frames[-1].lineno}" if frames else ""
			raise ValueError(f"{type(e).__name__}{where}: {e}") from None
		finally:
			sys.settrace(previous)
