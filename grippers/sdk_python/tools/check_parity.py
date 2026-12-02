#!/usr/bin/env python3
"""Fail if a public function of the C++ SDK has neither a Python binding nor a reason.

Lists the public functions of every header under Robotiq/ except detail/, plus the
detail headers named in BOUND_DETAIL_HEADERS, which the bindings bind for the control
functions, and checks each one against the binding sources in src/. A function is
identified by its class and its name: `Class::name`, `Class::Class` for a constructor,
the bare name for a free function.

* bound: its snake_case name (a class name stays as it is) is the name of a
  `.def`, `.def_rw`, `.def_ro`, `.def_prop_rw`, `.def_prop_ro` or `.def_static` in
  the `nb::class_<Class>`, `nb::enum_<Class>` or `nb::exception<Class>` statement of a
  src/*.cpp file, or, for a free function, of an `m.def` or of a call
  `helper(m, "name", ...)` of a helper listed in BINDING_HELPERS; a constructor is bound by
  `.def(nb::init...)`, by a `.def("__init__"...)` or by `nb::exception<Class>` (comments
  and argument names do not count). A `.def` chained onto none of these and not called on
  `m` is reported, because the check cannot tell what it binds;
* or listed in not_exposed.txt: one C++ function per line (`Class::name`, or the
  bare name of a free function), `#` starts a comment.

An entry of not_exposed.txt that names no public function, or names one that is bound,
is also a failure, so an entry cannot outlive the reason it was written. Names are
compared, signatures are not: an overload that is not bound is not seen.

The enumerators of every C++ enum that has a binding must also be the members of
the bound enum (`None` becomes `None_`; `ReservedN` members stand for codes the
header does not name), and each member must be bound to the enumerator of its own
name.

    python3 tools/check_parity.py
"""
import argparse
import keyword
import pathlib
import re
import sys
from typing import NamedTuple, Optional

KEYWORDS = {
    "if", "for", "while", "switch", "return", "static_assert", "sizeof", "alignas", "noexcept",
    "decltype", "deprecated", "nodiscard", "operator", "defined", "throw", "requires",
}
BOUND_DEF = re.compile(r'\.def(?:_rw|_ro|_static|_prop_rw|_prop_ro)?\(\s*(?:"(\w+)"|(nb::init\b))')
OWNER = re.compile(r"\s*(?:auto\s+\w+\s*=\s*)?(?:nb|nanobind)::(class_|enum_|exception)\s*<\s*([\w:]+)")
RECEIVER = re.compile(r"\s*(\w+)\s*\.\s*def")
CLASS_HEAD = re.compile(r"(?:template\s*<.*>\s*)?(class|struct)\b\s*(?:\[\[[^\]]*\]\]\s*)*(\w+)?", re.S)
BOUND_DETAIL_HEADERS = ("detail/control.hpp", "detail/motion_outcome.hpp")

DIRECTIVE = re.compile(r"^[ \t]*#(?:\\\n|[^\n])*", re.M)
CONDITIONAL = re.compile(r"#\s*(?:if|ifdef|ifndef|elif|else|endif)\b")
TOKEN = re.compile(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\\n])*\"|'(?:\\[^\n]|[^'\\\n])'", re.S)
ENUM = re.compile(r"\benum\s+(?:class|struct)\s+(\w+)\s*(?::[^{;]*)?\{([^}]*)\}")
BOUND_MEMBER = re.compile(r'\.value\(\s*"(\w+)"')
BOUND_VALUE = re.compile(r'\.value\(\s*"(\w+)"\s*,\s*(?:::)?(\w+(?:::\w+)*)\s*[,)]')
RESERVED = re.compile(r"Reserved\d+")
BINDING_HELPERS = ("defMotion",)
HELPER_CALL = re.compile(r'\s*(?:' + "|".join(BINDING_HELPERS) + r')\(\s*m\s*,\s*"(\w+)"')


def blank_tokens(text, keep_strings):
    def replace(match):
        token = match.group(0)
        if token.startswith("/"):
            return " "
        if keep_strings and token[0] == '"':
            return re.sub(r"[;{}()]", " ", token)
        return token[0] * 2

    return TOKEN.sub(replace, text)


def without_directives(text):
    return DIRECTIVE.sub(" ", text)


def without_comments(text):
    return without_directives(blank_tokens(text, keep_strings=True))


def strip(text):
    return without_directives(blank_tokens(text, keep_strings=False))


def first_conditional(text):
    directives = DIRECTIVE.findall(blank_tokens(text, keep_strings=True))
    return next((line.strip() for line in directives if CONDITIONAL.match(line.strip())), None)


def python_name(enumerator):
    return enumerator + "_" if keyword.iskeyword(enumerator) else enumerator


def enumerators(text):
    found = {}
    for name, body in ENUM.findall(strip(text)):
        names = [re.match(r"\s*(\w+)", piece).group(1) for piece in body.split(",") if piece.strip()]
        found[name] = {python_name(member) for member in names}
    return found


def bound_type(statement, kind):
    owner = OWNER.match(statement)
    return owner.group(2).split("::")[-1] if owner and owner.group(1) == kind else None


def enum_chains(text):
    for statement in statements(without_comments(text)):
        name = bound_type(statement, "enum_")
        if name:
            yield name, statement


def unplaced_enum_values(text):
    return [
        statement
        for statement in statements(without_comments(text))
        if BOUND_MEMBER.search(statement) and not bound_type(statement, "enum_")
    ]


def bound_enumerators(text):
    return {name: set(BOUND_MEMBER.findall(chain)) for name, chain in enum_chains(text)}


def bound_pairs(text):
    return {name: BOUND_VALUE.findall(chain) for name, chain in enum_chains(text)}


def statements(text):
    found = []
    start = depth = 0
    for i, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char in ";{}" and depth == 0:
            found.append(text[start:i])
            start = i + 1
    found.append(text[start:])
    return found


def bound_functions(text):
    """The functions the sources bind (`Class::name`, `Class::Class` or a bare name) and the defs it cannot place."""
    bound = set()
    unread = []
    for statement in statements(without_comments(text)):
        owner = OWNER.match(statement)
        cls = owner.group(2).split("::")[-1] if owner else None
        receiver = RECEIVER.match(statement)
        helper = HELPER_CALL.match(statement)
        if helper:
            bound.add(helper.group(1))
        if owner and owner.group(1) == "exception":
            bound.add(f"{cls}::{cls}")
        for name, init in BOUND_DEF.findall(statement):
            if cls and (init or name == "__init__"):
                bound.add(f"{cls}::{cls}")
            elif cls:
                bound.add(f"{cls}::{name}")
            elif receiver and receiver.group(1) == "m":
                bound.add(name)
            else:
                on = receiver.group(1) if receiver else "an expression"
                unread.append(
                    f'.def("{name or "__init__"}") on {on}: the check cannot tell what it binds; call it on m, '
                    "chain it onto nb::class_<T>(...) or teach check_parity.py"
                )
    return bound, unread


def skip_parens(text, i):
    depth = 0
    while i < len(text):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
        if depth == 0:
            return i
    return i


def declared_name(statement):
    """The function a declaration statement declares, or None."""
    statement = re.sub(r"\[\[[^\]]*\]\]", " ", statement)
    i = 0
    while i < len(statement):
        match = re.compile(r"(~?\w+)\s*\(").search(statement, i)
        if not match:
            return None
        name = match.group(1)
        before = statement[: match.start()]
        if name in KEYWORDS or "operator" in before.split()[-1:] or before.rstrip().endswith("::"):
            i = skip_parens(statement, match.end() - 1)
            continue
        if name.startswith("~") or "=" in before.replace("==", "") and "<" not in before.split("=")[0]:
            return None
        if re.search(r"=\s*delete", statement):
            return None
        return name
    return None


class Scope(NamedTuple):
    kind: str
    name: Optional[str] = None
    public: bool = False


def public_functions(text):
    text = strip(text)
    names = set()
    stack = []
    statement = ""
    i = 0
    while i < len(text):
        char = text[i]
        in_public = all(scope.public for scope in stack if scope.kind == "class") and not any(
            scope.kind == "other" for scope in stack
        )
        in_detail = any(scope.kind == "hidden" for scope in stack)
        owner = next((scope.name for scope in reversed(stack) if scope.kind == "class"), None)
        if char == "(":
            j = skip_parens(text, i)
            statement += text[i:j]
            i = j
            continue
        if char in ";{":
            words = statement.split()
            head = words[0] if words else ""
            if char == "{":
                class_head = CLASS_HEAD.match(statement.strip())
                if head == "extern" and words[-1] == '""':
                    stack.append(Scope("namespace"))
                elif head == "namespace" or words[:2] == ["inline", "namespace"]:
                    hidden = words[-1] in ("namespace", "detail")
                    stack.append(Scope("hidden" if hidden else "namespace"))
                elif class_head:
                    stack.append(Scope("class", class_head.group(2), class_head.group(1) == "struct"))
                elif re.match(r"\s*(enum|union)\b", statement) or "=" in statement and "(" not in statement:
                    stack.append(Scope("other"))
                else:
                    name = declared_name(statement) if in_public and not in_detail else None
                    if name:
                        names.add(f"{owner}::{name}" if owner else name)
                    stack.append(Scope("other"))
            else:
                name = declared_name(statement) if in_public and not in_detail and head not in (
                    "using", "typedef", "friend", "namespace", "static_assert") else None
                if name:
                    names.add(f"{owner}::{name}" if owner else name)
            statement = ""
        elif char == "}":
            if stack:
                stack.pop()
            statement = ""
        elif char == ":" and stack and stack[-1].kind == "class" and re.fullmatch(r"\s*(public|private|protected)\s*", statement):
            stack[-1] = stack[-1]._replace(public=statement.strip() == "public")
            statement = ""
        else:
            statement += char
        i += 1
    if stack or statement.strip():
        raise ValueError("its braces or parentheses do not balance, so the functions after the mismatch were not read")
    return names


def snake(name):
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name).lower() if name[:1].islower() else name


def binding_spelling(function):
    owner, _, name = function.rpartition("::")
    return f"{owner}::{snake(name)}" if owner else snake(name)


def expected_binding(function):
    owner, _, name = function.rpartition("::")
    if not owner:
        return f'm.def("{snake(name)}")'
    if owner == name:
        return f'a constructor of {owner}: .def(nb::init...), .def("__init__"...) or nb::exception<{owner}>'
    return f'.def("{snake(name)}") in nb::class_<{owner}>'


def read_not_exposed(path):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            entries[entry] = line
    return entries


def check(headers, src_dir, not_exposed_file):
    sources = {p.name: p.read_text(encoding="utf-8") for p in sorted(pathlib.Path(src_dir).glob("*.cpp"))}
    binding_text = " ".join(sources.values())
    bound, problems = bound_functions(binding_text)
    for name, text in sources.items():
        conditional = first_conditional(text)
        if conditional:
            problems.append(
                f"{name}: {conditional}: a preprocessor conditional in a binding source: the check cannot tell which "
                "branch is compiled, so it cannot tell what is bound; keep conditionals out of src/*.cpp or teach "
                "check_parity.py"
            )
    not_exposed = read_not_exposed(pathlib.Path(not_exposed_file))
    public = set()
    header_enums = {}
    for header in headers:
        text = pathlib.Path(header).read_text(encoding="utf-8")
        try:
            public |= public_functions(text)
        except ValueError as error:
            problems.append(f"{header}: {error}")
        header_enums.update(enumerators(text))
    for function in sorted(public):
        if binding_spelling(function) not in bound and function not in not_exposed:
            problems.append(
                f"{function}: no binding (expected {expected_binding(function)} in src/*.cpp) "
                "and not listed in not_exposed.txt"
            )
    for entry in sorted(not_exposed):
        if entry not in public:
            problems.append(f"{entry}: listed in not_exposed.txt but names no public function")
        elif binding_spelling(entry) in bound:
            problems.append(f"{entry}: listed in not_exposed.txt but bound: remove the entry")
    bound_members = bound_enumerators(binding_text)
    for name, members in sorted(bound_members.items()):
        if name not in header_enums:
            problems.append(f"enum {name}: bound, but no enum class or enum struct of that name is in the headers")
            continue
        named = {member for member in members if not RESERVED.fullmatch(member)}
        for member in sorted(header_enums[name] - named):
            problems.append(f"enum {name}: the header names {member} but the binding has no such member")
        for member in sorted(named - header_enums[name]):
            problems.append(f"enum {name}: the binding has {member} but the header does not name it")
    for name, pairs in sorted(bound_pairs(binding_text).items()):
        for member, enumerator in pairs:
            if member != python_name(enumerator.split("::")[-1]):
                problems.append(f"enum {name}: the member {member} is bound to {enumerator}")
        plain = {member for member, _ in pairs}
        for member in sorted(bound_members[name] - plain):
            if not RESERVED.fullmatch(member):
                problems.append(
                    f"enum {name}: the member {member} is not bound to {name}::{member} itself "
                    "(a cast or an expression hides which enumerator it carries)"
                )
    for statement in unplaced_enum_values(binding_text):
        member = BOUND_MEMBER.search(statement).group(1)
        problems.append(
            f'.value("{member}") outside an nb::enum_ statement: the check cannot tell which enum it binds; '
            "chain it onto nb::enum_<T>(...) or teach check_parity.py"
        )
    return problems


def public_headers(include):
    outside_detail = sorted(path for path in include.rglob("*.hpp") if "detail" not in path.relative_to(include).parts)
    return [*outside_detail, *(include / name for name in BOUND_DETAIL_HEADERS)]


def main():
    here = pathlib.Path(__file__).resolve().parent
    root = here.parent
    include = root.parent / "sdk_cpp" / "include" / "Robotiq"
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--src", default=root / "src", type=pathlib.Path)
    parser.add_argument("--not-exposed", default=here / "not_exposed.txt", type=pathlib.Path)
    args = parser.parse_args()
    problems = check(public_headers(include), args.src, args.not_exposed)
    for problem in problems:
        print(f"parity: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
