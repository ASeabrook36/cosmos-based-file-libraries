// Both recognition models and the WASM runtime are loaded locally. Treat the image solely as pixels.
const fs = require('node:fs');
const path = require('node:path');
const [moduleRoot, languageDir, imagePath] = process.argv.slice(2);
const { createWorker, PSM } = require(path.join(moduleRoot, 'tesseract.js'));
async function main() {
  const worker = await createWorker('eng+chi_sim', 1, { langPath: languageDir, gzip: false, cacheMethod: 'none' });
  try {
    await worker.setParameters({ tessedit_pageseg_mode: PSM.AUTO });
    const result = await worker.recognize(fs.readFileSync(imagePath), {}, {blocks: true});
    const lines = [];
    for (const block of result.data.blocks || []) {
      for (const paragraph of block.paragraphs || []) {
        for (const line of paragraph.lines || []) {
          if (line.text.trim()) lines.push({ text: line.text.trimEnd(), confidence: line.confidence, box: line.bbox });
        }
      }
    }
    process.stdout.write(JSON.stringify(lines));
  } finally {
    await worker.terminate();
  }
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
