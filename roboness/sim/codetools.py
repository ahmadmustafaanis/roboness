"""Python the agent writes at runtime, run at once against the episode's base tools.

run() executes a program. The base tools are functions in it, and the functions and variables it defines stay for
later programs of the episode. The harness also offers each function as a tool of its own. The reply says what the robot did,
what was printed and where the code failed.

The code gets math, a few builtins and nothing else. Names and attributes that lead to interpreter internals are
rejected, so code acts on the scene only through the robot's actions. This keeps the benchmark honest against a model's
mistakes and shortcuts; it is not a sandbox for hostile code.
"""

from __future__ import annotations

import ast
import builtins
import dis
import math
import textwrap
import traceback
from types import CodeType
from typing import Any, Callable

SOURCE = "<agent code>"
MAX_TICKS = 100_000  # loop iterations and function calls one program may make
MAX_ACTIONS = 100  # base tool calls one program may make
SHOWN_ACTIONS = 12  # most recent base tool calls listed in the reply
MAX_PRINTED = 1500  # characters of printed output in the reply
INTERNALS = ("_", "gi_", "cr_", "ag_", "f_", "tb_", "co_")  # attributes that lead to frames and globals
SAFE_BUILTINS = {
	n: getattr(builtins, n)
	for n in (
		"abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int", "isinstance", "len", "list", "map",
		"max", "min", "range", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip",
		"Exception", "KeyError", "RuntimeError", "ValueError",
	)
}


class BudgetExceeded(BaseException):
	"""Raised inside code that runs too long. A BaseException, so `except Exception` in the code cannot swallow it."""


class _AddTicks(ast.NodeTransformer):
	"""Calls _tick() on every loop iteration and function call, so no program can run forever."""

	def _tick(self) -> ast.Call:
		return ast.Call(func=ast.Name(id="_tick", ctx=ast.Load()), args=[], keywords=[])

	def _in_body(self, node: Any) -> Any:
		self.generic_visit(node)
		node.body.insert(0, ast.copy_location(ast.Expr(self._tick()), node))
		return node

	visit_For = visit_While = visit_FunctionDef = _in_body

	def visit_comprehension(self, node: ast.comprehension) -> ast.comprehension:
		self.generic_visit(node)
		node.ifs.insert(0, self._tick())
		return node

	def visit_Lambda(self, node: ast.Lambda) -> ast.Lambda:
		self.generic_visit(node)
		node.body = ast.copy_location(ast.IfExp(test=self._tick(), body=node.body, orelse=ast.Constant(None)), node)
		return node


def _check(tree: ast.Module) -> None:
	for node in ast.walk(tree):
		line = getattr(node, "lineno", "?")
		if isinstance(node, (ast.Import, ast.ImportFrom)):
			modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
			if modules != ["math"]:
				raise ValueError(f"line {line}: only math can be imported")
		if isinstance(node, (ast.AsyncFunctionDef, ast.ClassDef, ast.Match)):
			raise ValueError(f"line {line}: async, class and match are not supported")
		if isinstance(node, ast.Attribute) and node.attr.startswith(INTERNALS):
			raise ValueError(f"line {line}: attribute {node.attr} is not allowed")
		if isinstance(node, ast.Attribute) and node.attr in ("format", "format_map"):  # its fields can read internals
			raise ValueError(f"line {line}: use an f-string instead of {node.attr}")
		for field in ("id", "arg", "name", "asname"):  # variables, parameters, functions and exceptions, imports
			name = getattr(node, field, None)
			if isinstance(name, str) and name.startswith("_") and name != "_":
				raise ValueError(f"line {line}: name {name} is not allowed")


def _names(code: CodeType, ops: tuple[str, ...]) -> set[str]:
	"""Module-level names the code uses with the given kinds of instruction, in nested functions too."""
	names = {str(i.argval) for i in dis.get_instructions(code) if i.opname in ops}
	for const in code.co_consts:
		if isinstance(const, CodeType):
			names |= _names(const, ops)
	return names


def _describe(node: ast.FunctionDef) -> dict:
	args = node.args.posonlyargs + node.args.args
	required = args[: len(args) - len(node.args.defaults)]
	required += [a for a, default in zip(node.args.kwonlyargs, node.args.kw_defaults) if default is None]
	return {
		"source": ast.unparse(node),
		"params": [a.arg for a in args + node.args.kwonlyargs],
		"required": [a.arg for a in required],
	}


def _import(name: str, *_: Any) -> Any:
	return {"math": math}[name]


class CodeTools:
	"""The agent's Python session for one episode."""

	def __init__(self, base: dict[str, Callable[..., Any]]) -> None:
		self.functions: dict[str, dict] = {}  # functions the agent defined: name -> source, params, required params
		self.ticks = 0
		self.actions: list[str] = []
		self.printed: list[str] = []
		self.builtins = {**SAFE_BUILTINS, "print": self._print, "__import__": _import}
		self.reserved = {*base, *self.builtins, "math", "run_python"}
		self.ns: dict[str, Any] = {"__builtins__": self.builtins, "math": math, "_tick": self._tick}
		for name, fn in base.items():
			self.ns[name] = self._recorded(name, fn) if name != "get_scene" else fn

	def _tick(self) -> bool:
		self.ticks += 1
		if self.ticks > MAX_TICKS:
			raise BudgetExceeded(f"stopped after {MAX_TICKS} loop iterations and function calls")
		return True

	def _print(self, *args: Any, sep: str = " ", end: str = "\n") -> None:
		self.printed.append(sep.join(str(a) for a in args) + end)

	def _recorded(self, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
		def wrapper(*args: Any, **kwargs: Any) -> Any:
			if len(self.actions) >= MAX_ACTIONS:
				raise BudgetExceeded(f"stopped after {MAX_ACTIONS} robot actions")
			result = fn(*args, **kwargs)
			shown = [_short(a) for a in args] + [f"{k}={_short(v)}" for k, v in kwargs.items()]
			self.actions.append(f"{name}({', '.join(shown)}) -> {result}")
			return result

		return wrapper

	def call(self, name: str, args: dict) -> dict:
		"""Call a function the agent defined, as a one-line program."""
		return self.run(f"print({name}(**{args!r}))")

	def run(self, code: str) -> dict:
		self.ticks, self.actions, self.printed = 0, [], []
		error = self._execute(textwrap.dedent(code))
		reply: dict[str, Any] = {"ok": error is None}
		if error is not None:
			reply["error"] = error
		if not self.actions:
			reply["note"] = "No robot action ran, so nothing moved."
		else:
			hidden = len(self.actions) - SHOWN_ACTIONS
			reply["robot_actions"] = ([f"({hidden} earlier)"] if hidden > 0 else []) + self.actions[-SHOWN_ACTIONS:]
		if self.printed:
			reply["printed"] = "".join(self.printed)[-MAX_PRINTED:]
		return reply

	def _execute(self, code: str) -> str | None:
		"""Run the code in the session. Returns the error, or None."""
		try:
			tree = ast.parse(code, filename=SOURCE)
			_check(tree)
			defined = {n.name: _describe(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
			compiled = compile(ast.fix_missing_locations(_AddTicks().visit(tree)), SOURCE, "exec")
		except SyntaxError as e:
			return f"SyntaxError at line {e.lineno}: {e.msg}. Nothing was run."
		except ValueError as e:
			return f"{e}. Nothing was run."
		stored = _names(compiled, ("STORE_NAME", "STORE_GLOBAL", "DELETE_NAME", "DELETE_GLOBAL"))
		taken = sorted((stored & self.reserved) - {"math"})
		if taken:
			return f"these names are built in, pick others: {', '.join(taken)}. Nothing was run."
		# Unknown names are caught before the robot moves: models often assume the scene's values are variables.
		unknown = sorted(_names(compiled, ("LOAD_NAME", "LOAD_GLOBAL")) - stored - set(self.ns) - set(self.builtins))
		if unknown:
			known = [n for n in self.ns if n not in ("__builtins__", "_tick")]
			return f"unknown names: {', '.join(unknown)}. You can use: {', '.join(known)}. Nothing was run."
		try:
			exec(compiled, self.ns)
		except (Exception, BudgetExceeded) as e:
			lines = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == SOURCE]
			return f"{type(e).__name__} at line {lines[-1] if lines else '?'}: {e}"
		finally:
			self.functions.update({n: d for n, d in defined.items() if n in self.ns})
		return None


def _short(value: Any) -> str:
	return str(round(value, 3)) if isinstance(value, float) else repr(value)
