"""Read-only AST helpers; scanned code is parsed, never imported or executed."""
import ast

_UNSET = object()


def parse_file(path):
    return ast.parse(path.read_text(encoding='utf-8'), filename=str(path))


def literal(node):
    """Return the constant value of a literal node, or _UNSET."""
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return _UNSET


def module_consts(tree):
    """Map module-level Assign names to (literal value, line)."""
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = literal(node.value)
            if value is not _UNSET:
                consts[node.targets[0].id] = (value, node.lineno)
    return consts


def is_literal(node):
    return literal(node) is not _UNSET


def functions(tree):
    return {node.name: node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def dotted_name(node):
    """Return 'a.b.c' for Name/Attribute chains, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return '.'.join(reversed(parts))
    return None


def calls_of(node, *names):
    """Yield (call, dotted_name) for Call nodes matching any dotted name."""
    wanted = set(names)
    for item in ast.walk(node):
        if isinstance(item, ast.Call):
            name = dotted_name(item.func)
            if name in wanted:
                yield item, name


def str_consts(node):
    return [item.value for item in ast.walk(node)
            if isinstance(item, ast.Constant) and isinstance(item.value, str)]


def const_str(node, consts):
    """Resolve an argument node that is a literal string or a module-level constant name."""
    value = literal(node)
    if isinstance(value, str):
        return value, node.lineno
    if isinstance(node, ast.Name) and node.id in consts and isinstance(consts[node.id][0], str):
        return consts[node.id][0], consts[node.id][1]
    return None, getattr(node, 'lineno', 1)
