#!/usr/bin/env python3
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / ".build"
source = root / "jni/backend-sdl/arc_backend_sdl_jni_SDLGL.cpp"
functions = sorted(set(re.findall(r"\b(gl[A-Z]\w*)\s*\(", source.read_text())))
extensions = [name for name in functions if name.endswith("EXT")]
functions = [name for name in functions if name not in extensions]
if not functions:
    raise ValueError("Arc did not generate any OpenGL bindings")

lines = [
    "#pragma once",
    "#include <GL/glcorearb.h>",
    '#include "wink-sdl.h"',
    "",
    "#define GLEW_OK 0",
    "static const char *missing_gl_function;",
    "",
]
for name in functions:
    typedef = f"PFN{name.upper()}PROC"
    lines.append(f"static {typedef} wink_{name};")
    lines.append(f"#define {name} wink_{name}")

for name in extensions:
    lines.append(f"#define {name} {name.removesuffix('EXT')}")

lines.append("static GLenum glewInit() {")
for name in functions:
    typedef = f"PFN{name.upper()}PROC"
    lines.append(f'    {name} = ({typedef})mindustry_gl_get_proc_address("{name}");')
    lines.append(f'    if (!{name} && !missing_gl_function) missing_gl_function = "{name}";')
lines.extend([
    "    return missing_gl_function != nullptr;",
    "}",
    "",
    "static const GLubyte *glewGetErrorString(GLenum error) {",
    "    return reinterpret_cast<const GLubyte *>(missing_gl_function);",
    "}",
    "",
])
(root / "include/GL/glew.h").write_text("\n".join(lines))
