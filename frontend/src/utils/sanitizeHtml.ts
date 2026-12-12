const BLOCKED_TAGS = new Set([
  'script',
  'style',
  'iframe',
  'object',
  'embed',
  'form',
  'input',
  'button',
  'textarea',
  'select',
  'option',
  'link',
  'meta',
  'base',
  'svg',
  'math',
  'noscript',
  'template',
]);

const URL_ATTRS = new Set(['href', 'src', 'xlink:href', 'action', 'formaction']);

function isSafeUrl(raw: string): boolean {
  const cleaned = raw.replace(/[\u0000-\u0020]+/g, '').toLowerCase();
  if (!cleaned) return true;
  if (cleaned.startsWith('/') || cleaned.startsWith('#')) return true;
  if (
    cleaned.startsWith('http://') ||
    cleaned.startsWith('https://') ||
    cleaned.startsWith('mailto:')
  ) {
    return true;
  }
  return /^data:image\/(png|jpeg|jpg|webp|gif);base64,/.test(cleaned);
}

/**
 * Sanitize untrusted or converted HTML via browser DOMParser before injecting into the DOM.
 */
export function sanitizeHtml(dirtyHtml: string): string {
  if (!dirtyHtml) return '';
  if (typeof DOMParser === 'undefined') {
    return dirtyHtml.replace(/[&<>"]/g, (ch) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch] ?? ch),
    );
  }

  const doc = new DOMParser().parseFromString(dirtyHtml, 'text/html');
  const walk = (root: ParentNode) => {
    const children = Array.from(root.childNodes);
    for (const node of children) {
      if (node.nodeType === Node.COMMENT_NODE) {
        node.parentNode?.removeChild(node);
        continue;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      const el = node as Element;
      const tag = el.tagName.toLowerCase();
      if (BLOCKED_TAGS.has(tag)) {
        el.parentNode?.removeChild(el);
        continue;
      }

      for (const attr of Array.from(el.attributes)) {
        const name = attr.name.toLowerCase();
        if (name.startsWith('on') || name === 'srcdoc' || name === 'style') {
          el.removeAttribute(attr.name);
          continue;
        }
        if (URL_ATTRS.has(name) && !isSafeUrl(attr.value)) {
          el.removeAttribute(attr.name);
        }
      }

      if (tag === 'a' && el.hasAttribute('target')) {
        el.setAttribute('rel', 'noopener noreferrer');
      }

      walk(el);
    }
  };

  walk(doc.body);
  return doc.body.innerHTML;
}
