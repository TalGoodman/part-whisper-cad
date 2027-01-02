// Starts the interface for development. Without PART_WHISPER_URL it also starts the made-up server.
// With the real server: PART_WHISPER_URL=http://127.0.0.1:8765 npm run dev
import { createServer } from 'vite'
import { mockServer } from '../mock/server.ts'

if (!process.env.PART_WHISPER_URL) mockServer().listen(8799, '127.0.0.1')
const server = await createServer()
await server.listen()
server.printUrls()
