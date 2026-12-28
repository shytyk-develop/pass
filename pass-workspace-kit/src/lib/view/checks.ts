/** The checks of the live site, for those that say nothing themselves: what is true when it has passed, and what it is about. */
const CHECK: Record<string, [passed: string, about: string]> = {
  reachable: ['The site opens', 'Opening the site'], search_bots: ['Search crawlers are let in', 'Search crawlers'],
  indexable: ['Pages may be shown and quoted', 'noindex and nosnippet'], text_in_html: ['The text is there without JavaScript', 'Text without JavaScript'],
  title: ['Every page has a title', 'Titles'], description: ['Every page has a description', 'Descriptions'], translated: ['Titles are translated', 'Titles in other languages'], sitemap: ['The sitemap is in order', 'Sitemap'],
  canonical: ['Canonical addresses are in order', 'Canonical addresses'], language: ['Pages say what language they are in', 'Language of the pages'], json_ld: ['No mistakes in structured data', 'Structured data'],
};
export const checkName = (check: string, passed = false) => CHECK[check]?.[passed ? 0 : 1] ?? check;
