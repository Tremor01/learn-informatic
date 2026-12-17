from functools import lru_cache
from html import escape
import re

import mistune
import nh3

cleaner = nh3.Cleaner(tags={
    'article', 'section', 'div', 'span', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'br', 'hr', 'strong',
    'em', 'b', 'i', 'sub', 'sup', 'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'table', 'caption',
    'thead', 'tbody', 'tr', 'th', 'td', 'details', 'summary', 'del',
}, clean_content_tags={'title', 'script', 'style', 'form', 'iframe', 'object', 'template', 'button', 'input'},
    attributes={})

markdown = mistune.create_markdown(escape=False, hard_wrap=True, plugins=['table', 'strikethrough'])

# Existing banks are plain text. Don't pair multiplication or SQL wildcards as emphasis.
markup_hint = re.compile(r'`|\*\*|__|~~|</?[a-zA-Z][^>]*>|(?:^|\s)[*_]\w[^\n]*?[*_](?!\w)|'
                         r'^\s*(?:#{1,6}|[-+*>]|\d+\.)\s|^\s*\|?\s*:?-{3,}.*\||\]\(', re.MULTILINE)


@lru_cache(maxsize=512)
def practice_html(text: str) -> str:
    # Only teacher-authored material goes through this renderer, never student answers.
    if not markup_hint.search(text):
        return escape(text).replace('\n', '<br>')
    return cleaner.clean(markdown(text))
