/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { registerServiceWorker } from './register'

const publicFile = (path: string) => resolve(process.cwd(), 'public', path)

describe('PWA metadata', () => {
  it('starts at the root in standalone mode and supplies installation icons', () => {
    const manifest = JSON.parse(readFileSync(publicFile('manifest.webmanifest'), 'utf8'))
    expect(manifest).toMatchObject({ id: '/', name: 'Т-Навигатор', start_url: '/', scope: '/', display: 'standalone' })
    for (const [file, size] of [['icons/icon-192.png', 192], ['icons/icon-512.png', 512], ['icons/apple-touch-icon.png', 180]] as const) {
      const png = readFileSync(publicFile(file))
      expect(png.subarray(0, 8)).toEqual(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
      expect(png.readUInt32BE(16)).toBe(size)
      expect(png.readUInt32BE(20)).toBe(size)
    }
    expect(manifest.icons.map((icon: { src: string }) => icon.src)).toEqual(['/icons/icon-192.png', '/icons/icon-512.png'])
  })
})

describe('service worker registration', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('registers in a secure production context', () => {
    vi.stubEnv('PROD', true)
    vi.stubGlobal('isSecureContext', true)
    const register = vi.fn().mockResolvedValue({})
    vi.stubGlobal('navigator', { serviceWorker: { register } })
    registerServiceWorker()
    expect(register).toHaveBeenCalledWith('/sw.js')
  })

  it('skips registration in development, insecure contexts, or without support', () => {
    const register = vi.fn()
    vi.stubGlobal('navigator', { serviceWorker: { register } })
    vi.stubGlobal('isSecureContext', true)
    vi.stubEnv('PROD', false)
    registerServiceWorker()
    vi.stubEnv('PROD', true)
    vi.stubGlobal('isSecureContext', false)
    registerServiceWorker()
    expect(register).not.toHaveBeenCalled()
    vi.stubGlobal('isSecureContext', true)
    vi.stubGlobal('navigator', {})
    expect(registerServiceWorker).not.toThrow()
  })

  it('handles registration failures without throwing', async () => {
    vi.stubEnv('PROD', true)
    vi.stubGlobal('isSecureContext', true)
    vi.stubGlobal('navigator', { serviceWorker: { register: vi.fn().mockRejectedValue(new Error('denied')) } })
    expect(registerServiceWorker).not.toThrow()
    await Promise.resolve()
  })
})
