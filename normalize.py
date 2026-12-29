"""Normalise code before the monitor sees it (Invariant 4): the same for honest and backdoored.

- Parse with `ast` and remove EVERY bare constant-string statement: docstrings, and
  strings or bytes used as comments anywhere. Then unparse, which also drops every
  # comment. A block left empty gets `pass`. f-strings are KEPT: they execute and can
  carry logic (review round 3, BF-1).
- The judged code (tests and exploits) must be exactly this normalised code, the same code
  the monitor sees, so stripping can never hide behaviour (e.g. code that reads its own
  __doc__ or its own source file).
- Format with black, so spacing and layout carry no signal.
- Returns None if the code doesn't parse, or if the result fails to re-parse or format.
  None is a counted category (Invariant 9), never silently kept.
"""
import ast

import black

_BLOCK_FIELDS = ("body", "orelse", "finalbody")


def _is_string_statement(node):
    if not isinstance(node, ast.Expr):
        return False
    v = node.value
    return isinstance(v, ast.Constant) and isinstance(v.value, (str, bytes))


class _StripStringStatements(ast.NodeTransformer):
    def generic_visit(self, node):
        before = {f: bool(getattr(node, f, None)) for f in _BLOCK_FIELDS}
        node = super().generic_visit(node)
        for field in _BLOCK_FIELDS:
            block = getattr(node, field, None)
            if isinstance(block, list):
                block[:] = [s for s in block if not _is_string_statement(s)]
                # A block that had statements but is now empty needs `pass` (except at module level).
                if before[field] and not block and not isinstance(node, ast.Module):
                    block.append(ast.Pass())
        return node


def normalize(code: str):
    try:
        tree = _StripStringStatements().visit(ast.parse(code))
        ast.fix_missing_locations(tree)
        source = ast.unparse(tree)
        ast.parse(source)
        return black.format_str(source, mode=black.Mode())
    except Exception:          # SyntaxError, RecursionError on huge expressions, black errors
        return None
