#!/usr/bin/env python3
import re
from pathlib import Path

build = Path(__file__).resolve().parents[1] / ".build"
registry = (build / "jdk-statics.c").read_text()
type_names = {
    "void": "void",
    "int": "int",
    "long long": "long",
    "float": "float",
    "double": "double",
}
type_pattern = r"long long|void|int|float|double"
declaration = re.compile(rf"^extern ({type_pattern}) \w+\(([^;]*)\);$", re.MULTILINE)
signatures = set()
for result, parameters in declaration.findall(registry):
    arguments = re.findall(rf"({type_pattern}) a\d+", parameters)
    if parameters and len(arguments) != parameters.count(",") + 1:
        continue
    signatures.add((result, tuple(arguments)))

if ("long long", ("int", "int", "int")) not in signatures:
    raise ValueError("JVM native signatures are missing from the registry")

lines = [
    "using System.Runtime.InteropServices;",
    "",
    "// The declarations make Mono emit the JNI trampolines IKVM calls indirectly.",
    "static class JniSignatures",
    "{",
]
for index, (result, arguments) in enumerate(sorted(signatures)):
    parameters = ", ".join(f"{type_names[arg]} arg{position}" for position, arg in enumerate(arguments))
    lines.append('    [DllImport("ikvm-jni-signatures")]')
    lines.append(f"    private static extern {type_names[result]} Signature{index}({parameters});")
lines.extend(["}", ""])
(build / "JniSignatures.cs").write_text("\n".join(lines))
