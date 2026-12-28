import { readFile } from 'node:fs/promises';

// The three TSEI examples are separate from the frozen v0.1 and v0.2 corpora.
const root = new URL('../', import.meta.url);
const groups = ['vectors/', 'vectors/v0.2/', 'examples/tsei/'];
export async function controlIndex() {
  const catalogs = await Promise.all(groups.map(async dir =>
    JSON.parse(await readFile(new URL(dir + 'index.json', root), 'utf8'))));
  const vectors = catalogs.flatMap(catalog => catalog.vectors);
  return { ...catalogs[0], count: vectors.length, vectors };
}

export function controlURL(path) {
  const match = /^\/api\/vectors\/([VGI]\d{2}|T0[123])$/.exec(path);
  if (!match) return null;
  const id = match[1];
  const group = id[0] === 'V' ? 0 : id[0] === 'T' ? 2 : 1;
  return new URL(groups[group] + id + '.json', root);
}
