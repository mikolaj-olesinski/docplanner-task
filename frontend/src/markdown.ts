// The enrichment worker only adds paragraphs, "- " bullets and **bold**; "1." lines count as bullets. Rendering those three
// as Vue nodes (never as HTML) keeps this tiny and free of injection risk.
export interface Inline {
  text: string;
  bold: boolean;
}
export interface Block {
  list: boolean;
  items: Inline[][];
}

export function inline(text: string): Inline[] {
  return text
    .split("**")
    .map((part, i) => ({ text: part, bold: i % 2 === 1 }))
    .filter((part) => part.text);
}

export function parseMarkdown(markdown: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ list: false, items: [inline(paragraph.join(" "))] });
    paragraph = [];
  };
  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    const bullet = /^(?:[-*]|\d+[.)])\s+(.*)$/.exec(line);
    if (bullet) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.list) last.items.push(inline(bullet[1]));
      else blocks.push({ list: true, items: [inline(bullet[1])] });
    } else if (line) {
      paragraph.push(line);
    } else {
      flush();
    }
  }
  flush();
  return blocks;
}
