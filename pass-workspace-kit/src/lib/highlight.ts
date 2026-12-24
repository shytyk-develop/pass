// Colors for code, by the language of the file. The grammars are those of VS Code; each one is loaded when the first
// file of its kind is shown.
import { useEffect, useState } from 'react';
import type { HighlighterCore, LanguageInput } from 'shiki/core';

export type Token = { text: string; color?: string };

const LANGS: Record<string, () => Promise<{ default: LanguageInput }>> = {
  astro: () => import('shiki/langs/astro.mjs'), blade: () => import('shiki/langs/blade.mjs'), css: () => import('shiki/langs/css.mjs'),
  docker: () => import('shiki/langs/docker.mjs'), erb: () => import('shiki/langs/erb.mjs'), go: () => import('shiki/langs/go.mjs'),
  graphql: () => import('shiki/langs/graphql.mjs'), handlebars: () => import('shiki/langs/handlebars.mjs'), html: () => import('shiki/langs/html.mjs'),
  json: () => import('shiki/langs/json.mjs'), jsx: () => import('shiki/langs/jsx.mjs'), less: () => import('shiki/langs/less.mjs'),
  liquid: () => import('shiki/langs/liquid.mjs'), markdown: () => import('shiki/langs/markdown.mjs'), mdx: () => import('shiki/langs/mdx.mjs'),
  php: () => import('shiki/langs/php.mjs'), prisma: () => import('shiki/langs/prisma.mjs'), pug: () => import('shiki/langs/pug.mjs'),
  python: () => import('shiki/langs/python.mjs'), ruby: () => import('shiki/langs/ruby.mjs'), rust: () => import('shiki/langs/rust.mjs'),
  scss: () => import('shiki/langs/scss.mjs'), shellscript: () => import('shiki/langs/shellscript.mjs'), sql: () => import('shiki/langs/sql.mjs'),
  svelte: () => import('shiki/langs/svelte.mjs'), toml: () => import('shiki/langs/toml.mjs'), tsx: () => import('shiki/langs/tsx.mjs'),
  twig: () => import('shiki/langs/twig.mjs'), typescript: () => import('shiki/langs/typescript.mjs'), vue: () => import('shiki/langs/vue.mjs'),
  xml: () => import('shiki/langs/xml.mjs'), yaml: () => import('shiki/langs/yaml.mjs'),
};
/** Endings that differ from the name of their language. Scripts may hold markup, so they are read as such. */
const ENDS: Record<string, string> = {
  js: 'jsx', mjs: 'jsx', cjs: 'jsx', ts: 'typescript', mts: 'typescript', cts: 'typescript', htm: 'html', ejs: 'html', njk: 'twig', hbs: 'handlebars',
  jsonc: 'json', webmanifest: 'json', md: 'markdown', yml: 'yaml', py: 'python', rb: 'ruby', rs: 'rust', sh: 'shellscript', bash: 'shellscript', zsh: 'shellscript',
  svg: 'xml', gql: 'graphql', sass: 'scss', pcss: 'css', dockerfile: 'docker',
};
function langOf(path: string): string | undefined {
  const end = (/\.blade\.php$/.test(path) ? 'blade' : path.split(/[./]/).pop() as string).toLowerCase();
  const lang = ENDS[end] ?? end;
  return lang in LANGS ? lang : undefined;
}

let made: Promise<HighlighterCore> | undefined;
const highlighter = () => (made ??= Promise.all([import('shiki/core'), import('shiki/engine/javascript'), import('shiki/themes/monokai.mjs')])
  .then(([core, engine, theme]) => core.createHighlighterCore({ themes: [theme.default], langs: [], engine: engine.createJavaScriptRegexEngine({ forgiving: true }) }))
  .catch((err) => { made = undefined; throw err; }));

/** Lines longer than this are left without colors. */
const LONG = 600;

/**
 * A diff begins in the middle of a file. This is what has to come before it, so that a closing tag is not taken for a
 * comparison, or a style for a selector.
 */
function before(lang: string, code: string): string | undefined {
  if (['css', 'scss', 'less'].includes(lang)) {
    const brace = /[{}]/.exec(code)?.[0];
    return brace === '}' || (!brace && /^\s*[\w-]+\s*:/.test(code)) ? 'a{' : undefined;
  }
  if (lang === 'json') return /^\s*[{[]/.test(code) ? undefined : '{';
  if (lang !== 'tsx' && lang !== 'jsx') return undefined;
  let open = 0, missing = 0;
  for (const [, close, , self] of code.replace(/=>/g, '').matchAll(/<(\/?)([A-Za-z][\w.]*|(?=>))(?:"[^"]*"|'[^']*'|\{[^{}]*\}|[^<>"'{}])*?(\/?)>/g)) {
    if (close) { if (open) open--; else missing++; } else if (!self) open++;
  }
  return missing ? 'x=' + '<a>'.repeat(Math.min(missing, 20)) : undefined;
}

/** One list of tokens for each line. Undefined when the language is not known. */
async function colored(path: string, code: string): Promise<Token[][] | undefined> {
  const lang = langOf(path);
  if (!lang) return undefined;
  const [h, grammar] = await Promise.all([highlighter(), LANGS[lang]()]);
  await h.loadLanguage(grammar.default);
  const lines = h.codeToTokensBase(code, { lang, theme: 'monokai', tokenizeMaxLineLength: LONG, grammarContextCode: before(lang, code) });
  return lines.map((line) => line.map((t) => ({ text: t.content, color: t.color })));
}

const known = new Map<string, Token[][]>();
const KEPT = 200;

/** The colors of several pieces of a file. Until they are there, the code is shown without them. */
export function useColors(path: string, pieces: string[]): (Token[][] | undefined)[] {
  const [, setReady] = useState(0);
  const keys = pieces.map((code) => path + '\n' + code);
  const all = keys.join('\0');
  useEffect(() => {
    let off = false;
    const missing = [...new Set(all.split('\0'))].filter((key) => !known.has(key));
    if (!missing.length) return;
    void Promise.all(missing.map(async (key) => {
      const got = await colored(path, key.slice(path.length + 1));
      if (got) known.set(key, got);
    })).then(() => {
      while (known.size > KEPT) known.delete(known.keys().next().value as string);
      if (!off) setReady((n) => n + 1);
    }, () => { /* the code stays readable without colors */ });
    return () => { off = true; };
  }, [path, all]);
  return keys.map((key) => known.get(key));
}
