"""Files that decide how a site is built: what gets installed, and which commands run for that.

A draft that changes one is worth a closer look, because the hosting runs these with the site's own
settings. It is only a note: nobody is kept from approving.
"""
from __future__ import annotations

import re

NAMES = re.compile(
    r"""
    package\.json | package-lock\.json | npm-shrinkwrap\.json | yarn\.lock | bun\.lockb?
    | pnpm-lock\.yaml | pnpm-workspace\.yaml | \.pnpmfile\.c?js | deno\.(jsonc?|lock)
    | \.npmrc | \.yarnrc(\.yml)? | \.nvmrc | \.node-version | \.tool-versions
    | [\w.-]+\.config\.([cm]?[jt]s|json) | tsconfig([\w.-]*)\.json | jsconfig\.json
    | \.babelrc([\w.-]*) | \.swcrc | \.postcssrc([\w.-]*) | gulpfile\.[\w.]+ | gruntfile\.[\w.]+
    | angular\.json | nx\.json | turbo\.json | lerna\.json
    | vercel\.json | netlify\.toml | wrangler\.(toml|jsonc?) | firebase\.json | render\.yaml
    | dockerfile([\w.-]*) | (docker-)?compose([\w.-]*)\.ya?ml | makefile | procfile
    | requirements([\w.-]*)\.txt | pyproject\.toml | poetry\.lock | uv\.lock | pipfile(\.lock)?
    | gemfile(\.lock)? | composer\.(json|lock) | go\.(mod|sum) | cargo\.(toml|lock)
    | _config([\w.-]*)\.ya?ml | hugo\.(toml|ya?ml|json) | eleventy\.[\w.]+ | \.eleventy\.[cm]?js
    """,
    re.X | re.I,
)
# Scripts that run on their own, wherever they stand.
FOLDERS = re.compile(r"(^|/)(\.github|\.husky|\.yarn|patches)/", re.I)


def is_build_file(path: str | None) -> bool:
    if not path:
        return False
    return bool(NAMES.fullmatch(path.rsplit("/", 1)[-1]) or FOLDERS.search(path))
