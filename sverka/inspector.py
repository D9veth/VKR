"""Source structure service. Parse text, never import or execute a submission."""

import ast
import inspect
from hashlib import sha256

from .rules import RULES

MAX_BYTES = 64000


def qualified_names(tree):
    """Keep A.run and B.run separate, including nested functions and redefinitions."""
    names = {}
    seen = {}

    def visit(node, prefix):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            path = prefix + node.name
            seen[path] = seen.get(path, 0) + 1
            name = path if seen[path] == 1 else f"{path}#{seen[path]}"
            names[node] = name
            prefix = name + "."
        for child in ast.iter_child_nodes(node):
            visit(child, prefix)

    visit(tree, "")
    return names


def source_for(family):
    if type(family) is not int or not 1 <= family <= len(RULES):
        raise ValueError("Нет такого семейства")
    func = RULES[family - 1]
    return inspect.getsource(func), inspect.getsourcelines(func)[1]


class Complexity(ast.NodeVisitor):
    def __init__(self):
        self.decisions = 0
        self.names = set()
        self.arguments = set()
        self.fields = set()
        self.calls = 0
        self.returns = []

    def generic_visit(self, node):
        if isinstance(
            node, (ast.If, ast.IfExp, ast.For, ast.While, ast.AsyncFor, ast.ExceptHandler, ast.comprehension)
        ):
            self.decisions += 1
        elif isinstance(node, ast.BoolOp):
            self.decisions += len(node.values) - 1
        elif isinstance(node, ast.Match):
            self.decisions += max(0, len(node.cases) - 1)
        elif isinstance(node, ast.Compare):
            self.decisions += max(0, len(node.ops) - 1)
        elif isinstance(node, ast.Attribute):
            self.fields.add(node.attr)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            self.names.add(node.id)
        elif isinstance(node, ast.Return):
            self.returns.append(node.lineno)
        elif isinstance(node, ast.Call):
            self.calls += 1
        super().generic_visit(node)

    def visit_FunctionDef(self, node):
        pass

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef


def analyze(text):
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > MAX_BYTES or "\x00" in text:
        raise ValueError("Введите исходный текст на Python размером до 64 000 байт")
    try:
        tree = ast.parse(text)
        if sum(1 for _ in ast.walk(tree)) > 17000:
            raise ValueError("Слишком много узлов синтаксического дерева")
        symbols = []
        issues = []
        seen = {}
        names = qualified_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if len(symbols) >= 160:
                raise ValueError("Ограничение на фрагмент составляет 160 функций")
            v = Complexity()
            for item in node.body:
                v.visit(item)
            args = (
                node.args.posonlyargs
                + node.args.args
                + ([node.args.vararg] if node.args.vararg else [])
                + node.args.kwonlyargs
                + ([node.args.kwarg] if node.args.kwarg else [])
            )
            unused = [
                a.arg
                for a in args
                if a.arg not in v.names and not a.arg.startswith("_") and a.arg not in ("self", "cls")
            ]
            fields = sorted(v.fields)
            parts = [
                n
                for n in node.body
                if not (
                    isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                )
            ]
            signature = sha256("\n".join(ast.dump(n) for n in parts).encode()).hexdigest()
            header = [
                type(node).__name__,
                ast.dump(node.args),
                ast.dump(node.returns) if node.returns else "",
            ]
            header.extend(ast.dump(d) for d in node.decorator_list)
            header.extend(ast.dump(p) for p in getattr(node, "type_params", []))
            complexity = v.decisions + 1
            if signature in seen and parts:
                issues.append(
                    dict(
                        line=node.lineno,
                        kind="Повтор",
                        message=f"Тело совпадает с функцией {seen[signature]}.",
                    )
                )
            seen[signature] = names[node]
            if unused:
                issues.append(
                    dict(
                        line=node.lineno,
                        kind="Параметры",
                        message="Нет прямых чтений в теле функции: " + ", ".join(unused),
                    )
                )
            if complexity > 8:
                issues.append(
                    dict(
                        line=node.lineno,
                        kind="Ветвление",
                        message=f"Оценка сложности {complexity} превышает выбранный порог 8.",
                    )
                )
            symbols.append(
                dict(
                    name=names[node],
                    line=node.lineno,
                    end=node.end_lineno,
                    paths=complexity,
                    fields=fields,
                    calls=v.calls,
                    returns=v.returns,
                    params=[a.arg for a in args],
                    signature=signature,
                    header=sha256("\n".join(header).encode()).hexdigest(),
                )
            )
        return dict(
            symbols=sorted(symbols, key=lambda s: s["line"]),
            issues=issues,
            lines=len(text.splitlines()),
            sha256=sha256(text.encode()).hexdigest(),
            classes=sum(isinstance(n, ast.ClassDef) for n in ast.walk(tree)),
        )
    except SyntaxError as exc:
        raise ValueError(f"Ошибка синтаксиса в строке {exc.lineno}, позиция {exc.offset}.") from exc
    except (RecursionError, OverflowError) as exc:
        raise ValueError("Слишком глубокая вложенность кода") from exc


def inspect_request(data):
    item = {}
    if "family" in data:
        code, offset = source_for(data["family"])
        item.update(source=code, offset=offset, family=data["family"])
    else:
        code = data.get("source")
    result = analyze(code)
    if "before" in data:
        old = analyze(data["before"])
        a, b = ({s["name"]: s for s in x["symbols"]} for x in (old, result))
        result["difference"] = dict(
            added=sorted(b.keys() - a.keys()),
            removed=sorted(a.keys() - b.keys()),
            modified=sorted(s for s in a.keys() & b.keys() if a[s]["signature"] != b[s]["signature"]),
            interface=sorted(s for s in a.keys() & b.keys() if a[s]["header"] != b[s]["header"]),
        )
    return dict(**item, **result)
