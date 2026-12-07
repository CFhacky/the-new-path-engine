"""Run from the checkout root after staging new modules."""

import ast, subprocess
from pathlib import Path

paths = subprocess.check_output(["git", "ls-files", "*.py"], text=True).splitlines()
print(
    "# Python dependency inventory\n\nStatic imports only. Dynamic loading and runtime file reads require separate review.\n"
)
for path in paths:
    tree = ast.parse(Path(path).read_bytes())
    deps = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            deps.update(x.name for x in n.names)
        elif isinstance(n, ast.ImportFrom):
            deps.add("." * n.level + (n.module or ",".join(x.name for x in n.names)))
    print("### ", path, "\n", sep="")
    print((ast.get_docstring(tree) or "See implementation.").splitlines()[0], "\n", sep="")
    print("Imports ", ", ".join(sorted(deps)) or "none", "\n", sep="")
