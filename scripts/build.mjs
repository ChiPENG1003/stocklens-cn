import { cp, mkdir, rm } from 'node:fs/promises'

const project = new URL('../', import.meta.url)
const output = new URL('dist/', project)
await rm(output, { recursive: true, force: true })
await mkdir(new URL('data/', output), { recursive: true })

for (const file of ['index.html', 'src', 'data/snapshot.json']) {
  await cp(new URL(file, project), new URL(file, output), { recursive: true })
}
console.log('Static output ready in dist/')
