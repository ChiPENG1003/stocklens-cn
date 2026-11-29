import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'

const project = new URL('../', import.meta.url)
const allowed = /^\/(?:src\/[\w.-]+\.(?:js|css)|data\/snapshot\.json|index\.html)$/
const mime = {
  html: 'text/html; charset=utf-8',
  js: 'text/javascript; charset=utf-8',
  css: 'text/css; charset=utf-8',
  json: 'application/json; charset=utf-8'
}
const port = Number(process.env.PORT || 4173)
const server = createServer(async (request, response) => {
  const pathname = new URL(request.url, 'http://localhost').pathname
  const file = pathname === '/' ? '/index.html' : pathname
  if (!['GET', 'HEAD'].includes(request.method) || !allowed.test(file)) {
    response.writeHead(404).end('Not found')
    return
  }
  try {
    const content = await readFile(new URL(file.slice(1), project))
    response.writeHead(200, {
      'Content-Type': mime[file.split('.').at(-1)],
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff'
    })
    response.end(request.method === 'HEAD' ? undefined : content)
  } catch (error) {
    response.writeHead(error.code === 'ENOENT' ? 404 : 500).end('Resource unavailable')
  }
})
server.listen(port, '127.0.0.1', () => {
  console.log(`Local: http://127.0.0.1:${server.address().port}/`)
})
