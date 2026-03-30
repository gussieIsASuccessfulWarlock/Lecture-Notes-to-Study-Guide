const fs = require('fs');
const path = require('path');
const markdownIt = require('markdown-it');
const puppeteer = require('puppeteer');

const OUTPUTS_DIR = path.join(__dirname, 'outputs');
const OUTPUT_PDF = path.join(__dirname, 'notes.pdf');

const FILE_ORDER = [
  'table of contents.md',
  '2.md', '3.md', '4.md', '5.md', '6.md', '7.md',
  '8.md', '9.md', '10.md', '11.md', '13.md', '14.md',
  '15.md', '16.md', '17.md',
];

// Render markdown without any math plugin — we'll handle math in the browser.
// Disable typographer so it doesn't mangle $ signs.
const md = markdownIt({ html: true, linkify: true, typographer: false });

// Protect $$...$$ blocks from markdown processing by replacing them with
// placeholders, then restoring after render.
function renderWithMathProtection(content) {
  const placeholders = [];
  let idx = 0;

  // Protect $$...$$ (both block and inline) — greedy on $$ first
  let protected_ = content.replace(/\$\$([\s\S]*?)\$\$/g, (match) => {
    const key = `%%MATH_${idx++}%%`;
    placeholders.push({ key, value: match });
    return key;
  });

  // Protect single $...$ inline math (must contain a backslash or ^/_ to avoid
  // matching dollar amounts like "$5")
  protected_ = protected_.replace(/\$([^$\n]+?[\\^_][^$\n]*?)\$/g, (match) => {
    const key = `%%MATH_${idx++}%%`;
    placeholders.push({ key, value: match });
    return key;
  });

  // Protect bare LaTeX environments (e.g. \begin{aligned}...\end{aligned} without $$)
  protected_ = protected_.replace(/\\begin\{(\w+)\}[\s\S]*?\\end\{\1\}/g, (match) => {
    const key = `%%MATH_${idx++}%%`;
    // Wrap in $$ so KaTeX auto-render picks it up as display math
    placeholders.push({ key, value: `$$${match}$$` });
    return key;
  });

  let html = md.render(protected_);

  // Restore math expressions
  for (const { key, value } of placeholders) {
    // The placeholder might have been wrapped in <p> tags — that's fine
    html = html.replace(key, value);
  }

  return html;
}

// Read PNG dimensions from the file header (no external deps)
function pngDimensions(buf) {
  if (buf[0] === 0x89 && buf.toString('ascii', 1, 4) === 'PNG') {
    return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
  }
  return null;
}

// Embed images as base64 data URIs inside a wrapper div with size class
function embedImages(content) {
  return content.replace(
    /!\[([^\]]*)\]\(([^)]+)\)/g,
    (match, alt, src) => {
      if (!src.startsWith('http')) {
        const absPath = path.resolve(OUTPUTS_DIR, src);
        if (fs.existsSync(absPath)) {
          const ext = path.extname(absPath).slice(1);
          const mime = ext === 'png' ? 'image/png' : ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : `image/${ext}`;
          const buf = fs.readFileSync(absPath);
          const b64 = buf.toString('base64');
          const dataUri = `data:${mime};base64,${b64}`;

          // Determine size class from aspect ratio
          const dims = pngDimensions(buf);
          let sizeClass = 'img-medium'; // default
          if (dims) {
            const ratio = dims.width / dims.height;
            if (ratio < 1.1) sizeClass = 'img-narrow';       // tall/square
            else if (ratio > 2.0) sizeClass = 'img-wide';    // panoramic
            else sizeClass = 'img-medium';                    // normal landscape
          }

          // Return raw HTML so markdown-it passes it through
          return `<div class="img-wrap ${sizeClass}"><img src="${dataUri}" alt="${alt}"><div class="img-caption">${alt}</div></div>`;
        }
        console.warn(`  Image not found: ${absPath}`);
      }
      return match;
    }
  );
}

async function main() {
  let htmlSections = [];
  for (const file of FILE_ORDER) {
    const filePath = path.join(OUTPUTS_DIR, file);
    if (!fs.existsSync(filePath)) {
      console.warn(`Skipping missing file: ${file}`);
      continue;
    }
    console.log(`Processing ${file}...`);
    let content = fs.readFileSync(filePath, 'utf-8');

    // For the TOC, rewrite .md links to #anchor links
    if (file === 'table of contents.md') {
      content = content.replace(
        /\[([^\]]+)\]\((\d+)\.md\)/g,
        (match, text, num) => `[${text}](#day-${num})`
      );
    }

    content = embedImages(content);
    let rendered = renderWithMathProtection(content);

    // Add an id anchor to the first h1 of each day file
    const dayMatch = file.match(/^(\d+)\.md$/);
    if (dayMatch) {
      rendered = rendered.replace('<h1>', `<h1 id="day-${dayMatch[1]}">`);
    }

    htmlSections.push(rendered);
  }

  let katexCSS = fs.readFileSync(require.resolve('katex/dist/katex.min.css'), 'utf-8');
  const katexJS = fs.readFileSync(require.resolve('katex/dist/katex.min.js'), 'utf-8');
  const autoRenderJS = fs.readFileSync(require.resolve('katex/dist/contrib/auto-render.min.js'), 'utf-8');

  // Inline KaTeX font files as base64 data URIs so they load in puppeteer
  const fontsDir = path.join(path.dirname(require.resolve('katex/dist/katex.min.css')), 'fonts');
  katexCSS = katexCSS.replace(/url\(fonts\/([^)]+)\)\s*format\(["']([^"']+)["']\)/g, (match, fontFile, format) => {
    const fontPath = path.join(fontsDir, fontFile);
    if (fs.existsSync(fontPath)) {
      const b64 = fs.readFileSync(fontPath).toString('base64');
      const mime = format === 'woff2' ? 'font/woff2' : format === 'woff' ? 'font/woff' : 'font/ttf';
      return `url(data:${mime};base64,${b64}) format("${format}")`;
    }
    return match;
  });

  const fullHtml = `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>${katexCSS}</style>
  <style>
    /* ── Reset & Base ── */
    @page {
      margin: 0.9in 1in;
      size: letter;
    }
    *, *::before, *::after {
      box-sizing: border-box;
    }
    body {
      font-family: -apple-system, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
      font-size: 11pt;
      line-height: 1.7;
      color: #23272f;
      max-width: 100%;
      -webkit-font-smoothing: antialiased;
    }
    p {
      margin: 0 0 0.85em 0;
    }

    /* ── Headings ── */
    h1 {
      font-size: 24pt;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: #111;
      border-bottom: none;
      margin: 0 0 0.5em 0;
      padding: 0.6em 0 0.15em 0;
      page-break-before: always;
    }
    h1::after {
      content: '';
      display: block;
      width: 48px;
      height: 3px;
      background: #6366f1;
      border-radius: 2px;
      margin-top: 0.35em;
    }
    .section:first-child h1:first-child {
      page-break-before: avoid;
    }
    h2 {
      font-size: 15pt;
      font-weight: 600;
      color: #1e293b;
      margin: 1.8em 0 0.6em 0;
      padding-bottom: 0.2em;
      border-bottom: 1px solid #e2e8f0;
      page-break-after: avoid;
    }
    h3 {
      font-size: 12.5pt;
      font-weight: 600;
      color: #334155;
      margin: 1.5em 0 0.5em 0;
      page-break-after: avoid;
    }
    h4, h5, h6 {
      font-weight: 600;
      color: #475569;
      margin: 1.2em 0 0.4em 0;
      page-break-after: avoid;
    }

    /* ── Images ── */
    .img-wrap {
      page-break-inside: avoid;
      margin: 1.5em 0;
      text-align: center;
      background: #ffffff;
      border: 1px solid #e8ecf1;
      border-radius: 8px;
      padding: 16px 12px 10px;
    }
    .img-wrap img {
      height: auto;
      display: block;
      margin: 0 auto;
      object-fit: contain;
      border-radius: 4px;
    }
    .img-caption {
      font-size: 8.5pt;
      color: #94a3b8;
      margin-top: 8px;
      font-style: normal;
      letter-spacing: 0.01em;
    }
    .img-narrow img {
      max-width: 50%;
      max-height: 340px;
    }
    .img-medium img {
      max-width: 72%;
      max-height: 370px;
    }
    .img-wide img {
      max-width: 92%;
      max-height: 310px;
    }

    /* ── Code ── */
    code {
      font-family: 'SF Mono', 'Fira Code', 'Consolas', monospace;
      background: #f1f5f9;
      padding: 0.15em 0.4em;
      border-radius: 4px;
      font-size: 0.9em;
      color: #e11d48;
    }
    pre {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      padding: 14px 18px;
      border-radius: 8px;
      overflow-x: auto;
      font-size: 9.5pt;
      line-height: 1.6;
      page-break-inside: avoid;
    }
    pre code {
      background: none;
      padding: 0;
      color: #23272f;
    }

    /* ── Blockquotes ── */
    blockquote {
      border-left: 3px solid #6366f1;
      margin: 1.2em 0;
      padding: 0.6em 1em;
      background: #f8fafc;
      border-radius: 0 6px 6px 0;
      color: #475569;
      page-break-inside: avoid;
    }
    blockquote p:last-child {
      margin-bottom: 0;
    }

    /* ── Tables ── */
    table {
      border-collapse: separate;
      border-spacing: 0;
      width: 100%;
      margin: 1.2em 0;
      border-radius: 8px;
      overflow: hidden;
      border: 1px solid #e2e8f0;
      page-break-inside: auto;
      font-size: 10pt;
    }
    tr {
      page-break-inside: avoid;
    }
    th {
      background: #f1f5f9;
      font-weight: 600;
      color: #334155;
      text-align: left;
      padding: 10px 14px;
      border-bottom: 2px solid #e2e8f0;
    }
    td {
      padding: 9px 14px;
      border-bottom: 1px solid #f1f5f9;
      color: #475569;
    }
    tr:last-child td {
      border-bottom: none;
    }
    tbody tr:hover {
      background: #fafbfc;
    }

    /* ── Math ── */
    .katex-display {
      margin: 1.2em 0;
      overflow-x: auto;
      page-break-inside: avoid;
    }

    /* ── Lists ── */
    ul, ol {
      margin: 0.6em 0;
      padding-left: 1.6em;
    }
    li {
      margin: 0.3em 0;
    }
    li > p {
      margin-bottom: 0.3em;
    }

    /* ── Sections ── */
    .section + .section {
      margin-top: 0;
    }

    /* ── Links ── */
    a {
      color: #6366f1;
      text-decoration: none;
    }
    a:hover {
      text-decoration: underline;
    }

    /* ── Horizontal rules ── */
    hr {
      border: none;
      height: 1px;
      background: #e2e8f0;
      margin: 2em 0;
    }

    /* ── Strong/Bold ── */
    strong {
      font-weight: 650;
      color: #1e293b;
    }

    /* ── TOC styling ── */
    .section:first-child ul {
      list-style: none;
      padding-left: 0;
    }
    .section:first-child li {
      padding: 0.35em 0;
      border-bottom: 1px solid #f1f5f9;
    }
    .section:first-child li:last-child {
      border-bottom: none;
    }
    .section:first-child a {
      font-weight: 500;
    }
  </style>
</head>
<body>
${htmlSections.map(s => `<div class="section">${s}</div>`).join('\n')}
<script>${katexJS}</script>
<script>${autoRenderJS}</script>
<script>
  renderMathInElement(document.body, {
    delimiters: [
      {left: "$$", right: "$$", display: true},
      {left: "$", right: "$", display: false},
    ],
    throwOnError: false,
  });
</script>
</body>
</html>`;

  const htmlPath = path.join(__dirname, 'notes.html');
  fs.writeFileSync(htmlPath, fullHtml);
  console.log(`HTML written to ${htmlPath}`);

  const browser = await puppeteer.launch({
    headless: true,
    args: ['--no-sandbox', '--allow-file-access-from-files'],
  });
  const page = await browser.newPage();
  await page.goto(`file://${htmlPath}`, { waitUntil: 'networkidle0', timeout: 60000 });

  // Wait for KaTeX to finish rendering
  await page.waitForSelector('.katex', { timeout: 10000 }).catch(() => {
    console.warn('Warning: no .katex elements found — math may not have rendered');
  });

  await page.pdf({
    path: OUTPUT_PDF,
    format: 'Letter',
    printBackground: true,
    margin: { top: '0.75in', bottom: '0.75in', left: '0.75in', right: '0.75in' },
  });

  await browser.close();
  console.log(`PDF written to ${OUTPUT_PDF}`);
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
