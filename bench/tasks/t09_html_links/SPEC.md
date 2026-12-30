# t09_html_links
Read an HTML document from `stdin`. Ignore `<!-- ... -->` comments.
Extract every `<a ... href="...">inner text</a>` anchor element (ignoring inner tags inside `<a>...</a>` and decoding `&amp;`, `&lt;`, `&gt;`, `&quot;`, `&#39;`), trimming outer ASCII whitespace on inner text.
Output one line per extracted link: `<href>\t<text>`.
